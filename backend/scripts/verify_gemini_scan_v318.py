"""Direct app-path Gemini smoke test; never writes scan rows to a database.

Run from the repository root:
    python backend/scripts/verify_gemini_scan_v318.py --image path/to/register.jpg
"""
import argparse
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / '.env', override=False)

from app.services.ocr import OCRProviderFactory, OCRProviderError, OCRService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description='Verify the actual DairyAI milk-register OCR provider')
    parser.add_argument('--image', type=Path, help='Local JPG/PNG file; no database writes')
    parser.add_argument('--output', type=Path, help='Save complete private extracted JSON locally')
    parser.add_argument('--debug', action='store_true', help='Show metadata-only GEMINI_DIAG logs')
    args = parser.parse_args()
    if args.debug:
        import logging
        os.environ['GEMINI_DIAGNOSTICS'] = '1'
        logging.basicConfig(level=logging.WARNING)
    selected, fallback, warnings = OCRProviderFactory.selected_names()
    print(f'Effective OCR provider: {selected}')
    print(f'Fallbacks: {", ".join(fallback) or "none"}')
    print(f'Gemini model: {os.getenv("GEMINI_MODEL", "(missing)")}')
    print(f'Gemini key configured: {bool(os.getenv("GEMINI_API_KEY", "").strip())}')
    print(f'Gemini register mode: {os.getenv("GEMINI_REGISTER_MODE", "compact")}')
    for message in warnings:
        print('CONFIGURATION WARNING:', message)
    if selected != 'gemini':
        print('ERROR: /api/scans is not configured to use Gemini. Set OCR_PROVIDER=gemini.')
        return 2
    if not args.image:
        print('Configuration inspected. Add --image to test the full Gemini scan call.')
        return 0
    try:
        if not args.image.is_file():
            parser.error(f'File not found: {args.image}')
        photo = args.image.read_bytes()
        if len(photo) > 12 * 1024 * 1024:
            parser.error('Image exceeds application upload limit of 12 MB')
        result = OCRService().recognize(photo, [], register_type='MILK_REGISTER')
    except (OCRProviderError, ValueError, OSError) as exc:
        print('SCAN FAILED:', str(exc))
        return 1
    structured = result.get('structured_extraction') or {}
    rows = structured.get('extracted_rows', [])
    print(f'OCR provider: {result["provider"]}')
    print(f'Extracted milk rows: {len(rows)}')
    print('These rows have not been saved to the dairy database.')
    print('All extracted numbers remain subject to human checking.')
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(structured, ensure_ascii=False, indent=2), encoding='utf-8')
        print('Private extracted JSON:', args.output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
