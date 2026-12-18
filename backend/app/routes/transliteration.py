"""Authenticated Marathi typing helper. Keys never leave the backend."""
import os
import re

import httpx
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from ..security import TenantDep

router = APIRouter(prefix='/api/v3', tags=['Marathi typing'])
_LATIN_WORD = re.compile(r'[A-Za-z]{2,40}\Z')
_DEVANAGARI = re.compile(r'[\u0900-\u097f\s]{1,80}\Z')


class MarathiWord(BaseModel):
    text: str = Field(min_length=2, max_length=40)


@router.get('/transliteration/status')
def marathi_transliteration_status(response: Response, _ctx: TenantDep):
    """Non-secret readiness hint. A configured key is not proof Azure accepts it."""
    response.headers['Cache-Control'] = 'no-store'
    configured = bool(os.getenv('AZURE_TRANSLATOR_KEY', '').strip())
    return {'configured': configured, 'provider': 'azure' if configured else 'offline',
            'reason': 'ready_to_test' if configured else 'missing_azure_translator_key'}


@router.post('/transliteration/mr')
async def marathi_transliteration(body: MarathiWord, _ctx: TenantDep):
    """Azure transliteration, with no stored names or credentials in request logs."""
    word = body.text.strip().lower()
    if not _LATIN_WORD.fullmatch(word):
        raise HTTPException(422, 'Only one Latin-script name or village word is allowed')
    secret = os.getenv('AZURE_TRANSLATOR_KEY', '').strip()
    if not secret:
        raise HTTPException(503, 'Azure Translator is not configured on this server. Set AZURE_TRANSLATOR_KEY in Render Environment; offline Marathi typing remains available.')
    headers = {'Ocp-Apim-Subscription-Key': secret, 'Content-Type': 'application/json'}
    region = os.getenv('AZURE_TRANSLATOR_REGION', '').strip()
    if region:
        headers['Ocp-Apim-Subscription-Region'] = region
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(3.0)) as client:
            result = await client.post(
                'https://api.cognitive.microsofttranslator.com/transliterate',
                params={'api-version': '3.0', 'language': 'mr', 'fromScript': 'Latn',
                        'toScript': 'Deva'}, headers=headers, json=[{'text': word}])
            result.raise_for_status()
            translated = result.json()
            candidate = translated[0]['text'] if isinstance(translated, list) and translated else ''
    except httpx.HTTPStatusError as error:
        # Help diagnose Azure setup without exposing provider response bodies
        # (which might contain sensitive request details).
        if error.response.status_code in (401, 403):
            raise HTTPException(503, 'Azure Translator rejected the configured key or region') from None
        if error.response.status_code == 429:
            raise HTTPException(503, 'Azure Translator rate limit reached; offline typing remains available') from None
        raise HTTPException(503, 'Azure Translator request failed; check resource region and subscription') from None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        # Do not leak Azure responses, key information or personal names.
        raise HTTPException(503, 'Online Marathi suggestions unavailable; use offline typing') from None
    if not isinstance(candidate, str) or not _DEVANAGARI.fullmatch(candidate):
        raise HTTPException(503, 'Online transliteration returned no usable Marathi word')
    return {'latin': word.lower(), 'marathi': candidate, 'source': 'azure'}
