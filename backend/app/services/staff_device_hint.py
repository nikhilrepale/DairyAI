"""Signed, PIN-less account hints for returning owner/collector devices.

These cookies identify which account to show on the login screen. They never
authorize a request, issue a JWT, or bypass PIN validation and rate limiting.
"""
import base64
import hashlib
import hmac
import json
import os
import time

from fastapi import Response

from ..security import _jwt_secret

_TTL = 180 * 24 * 60 * 60
_COOKIE_NAMES = {'owner': 'dairyai_owner_device_v1', 'collector': 'dairyai_collector_device_v1', 'farmer': 'dairyai_farmer_device_v1'}


def _sign(payload: str) -> str:
    key = hashlib.sha256((_jwt_secret() + ':device-hint-v1').encode()).digest()
    return hmac.new(key, payload.encode('ascii'), hashlib.sha256).hexdigest()


def _password_version(user) -> str:
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:24]


def set_device_hint(response: Response, role: str, user, dairy) -> None:
    """Call after a verified PIN login or one-time invitation activation."""
    name = _COOKIE_NAMES.get(role.lower())
    if not name:
        return
    payload = {
        'role': role.lower(), 'user_id': user.id, 'dairy_id': dairy.id,
        'password_version': _password_version(user), 'exp': int(time.time()) + _TTL,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode().rstrip('=')
    signed = raw + '.' + _sign(raw)
    is_secure = (os.getenv('DAIRYAI_ENV', '').lower() == 'production'
                 or os.getenv('PUBLIC_APP_BASE_URL', '').startswith('https://'))
    response.set_cookie(name, signed, max_age=_TTL, path='/', secure=is_secure,
                        httponly=True, samesite='lax')


def read_device_hint(role: str, cookie: str | None) -> dict | None:
    if role not in _COOKIE_NAMES or not cookie or len(cookie) > 1024:
        return None
    try:
        raw, signature = cookie.split('.', 1)
        if not hmac.compare_digest(_sign(raw), signature):
            return None
        data = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
        if (data.get('role') != role or int(data.get('exp', 0)) <= int(time.time())
                or not isinstance(data.get('user_id'), int)
                or not isinstance(data.get('dairy_id'), int)):
            return None
        return data
    except (ValueError, TypeError, UnicodeError):
        return None


def valid_for_user(data: dict, user) -> bool:
    return hmac.compare_digest(str(data.get('password_version', '')), _password_version(user))


def cookie_name(role: str) -> str | None:
    return _COOKIE_NAMES.get(role)
