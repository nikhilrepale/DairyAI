"""Run DairyAI's *actual* Gemini OCR pipeline, without writing to its database.

This tool intentionally calls GeminiVisionOCRProvider.recognize_register so that the
prompt, JSON schema, image encoding and response parsing match the FastAPI route.
Secrets, image bytes and farmer data are never printed by default.
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import requests
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Diagnose the exact DairyAI Gemini extraction request")
    parser.add_argument("--image", required=True, type=Path, help="Existing JPG or PNG register photo")
    parser.add_argument("--register-type", default="MILK_REGISTER", choices=(
        "MILK_REGISTER", "RATE_CHART", "ADVANCE_REGISTER", "CATTLE_FEED_PURCHASE"))
    parser.add_argument("--timeout", type=int, default=45, help="Read timeout; one attempt (default 45s)")
    parser.add_argument("--model", help="Optional model override, e.g. gemini-3.8-flash")
    parser.add_argument("--skip-preflight", action="store_true", help="Skip model metadata GET only to isolate preflight issues")
    parser.add_argument("--without-schema", action="store_true", help="Test without responseJsonSchema to isolate schema rejection")
    parser.add_argument("--save-response", type=Path, help="Explicit opt-in: save private raw Gemini JSON to this file")
    parser.add_argument("--show-rows", action="store_true", help="Explicit opt-in: print extracted rows (may contain farmer personal data)")
    return parser.parse_args(argv)


def write_private_response(path: Path, response: requests.Response, api_key: str) -> None:
    """Never overwrite previous evidence; owner-only permissions where supported."""
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclude accidental key echo from malformed upstream messages.
    body = response.text.replace(api_key, "[REDACTED]") if api_key else response.text
    data = json.dumps({"http_status": response.status_code, "body": body}, ensure_ascii=False, indent=2)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd = os.open(str(path), flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(data + "\n")
    print(f"Raw Gemini response saved privately: {path}")
    print("Warning: it may contain farmer data. Do not upload or commit it without redaction.")


def main(argv=None) -> int:
    args = parse_args(argv)
    if not 1 <= args.timeout <= 600:
        print("ERROR: --timeout must be between 1 and 600 seconds")
        return 2
    photo = args.image.expanduser().resolve()
    if not photo.is_file() or photo.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        print("ERROR: select an existing JPG or PNG image")
        return 2
    if not (0 < photo.stat().st_size <= 12 * 1024 * 1024):
        print("ERROR: image must be 1 byte to 12 MiB, like the application's scan endpoint")
        return 2

    dotenv = BACKEND / ".env"
    load_dotenv(dotenv, override=False)
    if args.model:
        os.environ["GEMINI_MODEL"] = args.model.strip()
    # Changes apply to this diagnostic process only; the normal app keeps its settings.
    os.environ["GEMINI_DIAGNOSTICS"] = "1"
    os.environ["AI_EXTRACTION_MAX_ATTEMPTS"] = "1"
    os.environ["AI_EXTRACTION_TIMEOUT"] = str(args.timeout)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s | %(message)s")

    from app.services.ocr import GeminiVisionOCRProvider, OCRProviderError

    key = os.getenv("GEMINI_API_KEY", "")
    model = os.getenv("GEMINI_MODEL", "").strip()
    print("=== DairyAI actual Gemini extraction diagnostic ===", flush=True)
    print(f"Backend env file: {dotenv} ({'exists' if dotenv.is_file() else 'not found'})")
    print(f"AI_PROVIDER={os.getenv('AI_PROVIDER', '<unset>')!r} | GEMINI_MODEL={model!r}")
    print(f"GEMINI_API_KEY={'SET' if key else 'MISSING'} (value hidden)")
    print(f"Image: {photo.name}; bytes={photo.stat().st_size}; type={args.register_type}")
    print(f"timeout={args.timeout}s; retries=1; raw response capture={'yes' if args.save_response else 'no'}")
    if os.getenv("AI_PROVIDER", "gemini").lower() != "gemini":
        print("WARNING: your running application may select a different OCR provider")
    if args.without_schema:
        print("ISOLATION MODE: removing responseJsonSchema (this differs from normal extraction)")
    if args.skip_preflight:
        print("ISOLATION MODE: skipping model metadata GET (this differs from normal extraction)")
    if not key or not model:
        print("ERROR: configure GEMINI_API_KEY and GEMINI_MODEL in backend/.env")
        return 2

    provider = GeminiVisionOCRProvider()
    if args.skip_preflight:
        provider._ready_until = time.monotonic() + 3600

    original_post = requests.post
    seen = {"http_status": None, "requests": 0}

    def inspected_post(*post_args, **post_kwargs):
        seen["requests"] += 1
        if args.without_schema:
            payload = copy.deepcopy(post_kwargs["json"])
            payload.get("generationConfig", {}).pop("responseJsonSchema", None)
            post_kwargs["json"] = payload
        response = original_post(*post_args, **post_kwargs)
        seen["http_status"] = response.status_code
        if args.save_response:
            write_private_response(args.save_response, response, key)
        return response

    start = time.monotonic()
    try:
        with patch("app.services.ocr.requests.post", side_effect=inspected_post):
            document = provider.recognize_register(photo.read_bytes(), args.register_type)
        structured = document.metadata.get("structured_extraction") or {}
        rows = structured.get("extracted_rows") or []
        print(f"\nRESULT=SUCCESS | HTTP={seen['http_status']} | rows={len(rows)} | "
              f"seconds={time.monotonic()-start:.2f}")
        if args.show_rows:
            print(json.dumps(structured, ensure_ascii=False, indent=2))
        return 0
    except OCRProviderError as exc:
        print(f"\nRESULT=FAILED | HTTP={seen['http_status']} | "
              f"seconds={time.monotonic()-start:.2f} | error={type(exc).__name__}")
        print("Details:", str(exc))
        if seen["requests"] == 0:
            print("Diagnosis: failure occurred before generateContent (check preflight or image decoding).")
        elif seen["http_status"] is None:
            print("Diagnosis: generateContent did not return an HTTP response (timeout, network/proxy).")
        elif seen["http_status"] != 200:
            print("Diagnosis: Gemini returned an HTTP error; inspect the private response file if enabled.")
        else:
            print("Diagnosis: Gemini returned HTTP 200 but the app rejected its content/schema.")
        return 1
    except (OSError, ValueError) as exc:
        print(f"LOCAL ERROR: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
