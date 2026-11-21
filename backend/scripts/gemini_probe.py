"""Standalone Gemini diagnostic for DairyAI (no database or app writes).

Run from repository root:
    python backend/scripts/gemini_probe.py --model gemini-3.6-flash
    python backend/scripts/gemini_probe.py --model gemini-3.6-flash --image register.jpg

This intentionally uses the application's v1beta generateContent REST API and
prints the entire raw JSON result. Only a single generation call is made.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "gemini-3.6-flash"
MAX_IMAGE_BYTES = 8 * 1024 * 1024  # inline image diagnostic, not a bulk upload
IMAGE_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
}


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe Gemini directly and show its real HTTP response")
    parser.add_argument("--model", help="Model ID; overrides GEMINI_MODEL (e.g. gemini-3.6-flash)")
    parser.add_argument("--image", type=Path, help="Optional JPEG/PNG/WEBP/HEIC image to send to Gemini")
    parser.add_argument("--structured", action="store_true", help="Request JSON-format extraction for --image")
    parser.add_argument("--prompt", help="Override the default text/image prompt")
    parser.add_argument("--read-timeout", type=int, default=45, help="Read timeout in seconds (default 45)")
    parser.add_argument("--output", type=Path, help="Optionally save full raw response JSON locally")
    parser.add_argument("--list-models", action="store_true", help="List generateContent models visible to this key")
    parser.add_argument("--skip-model-check", action="store_true", help="Skip GET model metadata, call generateContent directly")
    return parser.parse_args(argv)


def structured_schema() -> dict[str, Any]:
    # Simple on purpose: tests structured output independent of DairyAI's complex schema.
    return {
        "type": "OBJECT",
        "properties": {
            "rows": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
                "roll_number": {"type": "STRING"},
                "litres": {"type": "STRING"},
                "fat": {"type": "STRING"},
                "snf": {"type": "STRING"},
                "raw_text": {"type": "STRING"},
            }, "required": ["roll_number", "litres", "fat", "snf", "raw_text"]}},
            "row_count": {"type": "INTEGER"},
        },
        "required": ["rows", "row_count"],
    }


def build_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.structured and not args.image:
        raise ValueError("--structured requires --image")
    if not args.image:
        prompt = args.prompt or "Reply with exactly this text: DAIRYAI_GEMINI_OK"
        return {"contents": [{"parts": [{"text": prompt}]}]}

    file_path = args.image.expanduser().resolve()
    if not file_path.is_file():
        raise ValueError(f"Image not found: {file_path}")
    mime = IMAGE_MIME.get(file_path.suffix.lower())
    if mime is None:
        raise ValueError("Use a JPEG, PNG, WEBP, HEIC, or HEIF image")
    size = file_path.stat().st_size
    if size == 0 or size > MAX_IMAGE_BYTES:
        raise ValueError(f"Image must be between 1 byte and 8 MiB (got {size} bytes)")
    image_data = base64.b64encode(file_path.read_bytes()).decode("ascii")
    prompt = args.prompt or (
        "Transcribe the visible milk collection register. Include every visible "
        "farmer roll number and litres, FAT, SNF if present. Preserve leading "
        "zeros and never invent missing values. Return a JSON object with "
        "rows (list of roll_number, litres, fat, snf, raw_text) and row_count. "
        "Use empty strings for unreadable cells."
    )
    payload: dict[str, Any] = {"contents": [{"parts": [
        {"text": prompt},
        {"inline_data": {"mime_type": mime, "data": image_data}},
    ]}]}
    if args.structured:
        payload["generationConfig"] = {
            "responseMimeType": "application/json",
            "responseSchema": structured_schema(),
        }
    return payload


def visible_response(raw: str, key: str) -> str:
    """Defensively mask an accidental API-key echo in provider error text."""
    return raw.replace(key, "[REDACTED_API_KEY]") if key else raw


def display_response(response: requests.Response, key: str, output: Path | None) -> dict[str, Any] | None:
    print(f"HTTP status: {response.status_code}")
    try:
        data = response.json()
        body = json.dumps(data, indent=2, ensure_ascii=False)
    except ValueError:
        data = None
        body = response.text
    body = visible_response(body, key)
    print("\n===== RAW GEMINI HTTP RESPONSE =====")
    print(body)
    print("===== END RESPONSE =====\n")
    if output is not None:
        output = output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(body + "\n", encoding="utf-8")
        print(f"Full response saved locally: {output}")
        print("Do not commit this output if it includes farmer personal data.")
    return data


def run_request(method: str, url: str, key: str, read_timeout: int, *, payload: dict | None = None) -> requests.Response | None:
    started = time.monotonic()
    try:
        # x-goog-api-key header, not query-string: don't print or log credentials.
        response = requests.request(
            method, url,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json=payload, timeout=(10, read_timeout),
        )
        print(f"Elapsed: {time.monotonic()-started:.2f}s")
        return response
    except requests.exceptions.RequestException as exc:
        print(f"NETWORK ERROR: {type(exc).__name__}")
        print(visible_response(str(exc), key))
        print(f"Elapsed: {time.monotonic()-started:.2f}s")
        if isinstance(exc, requests.exceptions.ConnectTimeout):
            print("Diagnosis: connection timeout (check DNS, firewall, proxy, VPN).")
        elif isinstance(exc, requests.exceptions.ReadTimeout):
            print("Diagnosis: read timeout; the model did not respond before the deadline.")
        elif isinstance(exc, requests.exceptions.ProxyError):
            print("Diagnosis: proxy connection failed; check HTTPS_PROXY / proxy settings.")
        return None


def print_model_list(key: str, timeout: int, selected: str) -> int:
    print("\n[1] Listing models accessible through this API key...")
    response = run_request("GET", f"{API_BASE}/models?pageSize=1000", key, timeout)
    if response is None:
        return 2
    if not response.ok:
        display_response(response, key, None)
        return 1
    try:
        models = response.json().get("models", [])
    except (ValueError, AttributeError):
        display_response(response, key, None)
        return 1
    names = [m.get("name", "") for m in models if "generateContent" in m.get("supportedGenerationMethods", [])]
    print(f"Found {len(names)} models supporting generateContent:")
    for name in names:
        print("  " + name)
    print(f"Configured model accessible: {'YES' if 'models/' + selected in names else 'NOT IN THIS PAGE'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = arguments(argv)
    if args.read_timeout < 1:
        print("ERROR: --read-timeout must be positive")
        return 2
    load_dotenv(BACKEND_DIR / ".env", override=False)
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = (args.model or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL).strip()
    if model.startswith("models/"):
        model = model[len("models/"):]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", model):
        print("ERROR: Invalid Gemini model ID")
        return 2
    if not key:
        print(f"ERROR: GEMINI_API_KEY is missing. Set it in {BACKEND_DIR / '.env'} or your environment.")
        return 2
    print(f"Gemini diagnostic | model={model} | key=SET (hidden)")
    print(f"Backend .env: {BACKEND_DIR / '.env'} | AI_PROVIDER={os.getenv('AI_PROVIDER', '(unset)')}")
    if os.getenv("AI_PROVIDER", "gemini").lower() != "gemini":
        print("NOTE: your main DairyAI app may not select Gemini unless AI_PROVIDER=gemini")

    if args.list_models:
        return print_model_list(key, args.read_timeout, model)

    try:
        payload = build_payload(args)
    except (ValueError, OSError) as exc:
        print(f"INPUT ERROR: {exc}")
        return 2

    if not args.skip_model_check:
        print("\n[1] Checking model metadata (GET)...")
        metadata = run_request("GET", f"{API_BASE}/models/{model}", key, min(args.read_timeout, 20))
        if metadata is None:
            print("Metadata request failed; proceeding to generation to distinguish endpoint issues.")
        elif not metadata.ok:
            display_response(metadata, key, None)
            print("Metadata rejected; proceeding to generation for its exact response.")
        else:
            print(f"HTTP status: {metadata.status_code} | model metadata accessible")

    print("\n[2] Calling generateContent (exactly one attempt, no automatic retries)...")
    response = run_request("POST", f"{API_BASE}/models/{model}:generateContent", key, args.read_timeout, payload=payload)
    if response is None:
        return 2
    result = display_response(response, key, args.output)
    if not response.ok:
        print("RESULT: FAILED - inspect the HTTP response above.")
        return 1
    candidates = result.get("candidates", []) if isinstance(result, dict) else []
    texts = [p.get("text", "") for c in candidates for p in c.get("content", {}).get("parts", []) if isinstance(p, dict)]
    text = "\n".join(filter(None, texts)).strip()
    if text:
        print("RESULT: SUCCESS - Gemini returned generated text.")
        print("\n===== MODEL TEXT =====\n" + text + "\n===== END MODEL TEXT =====")
        return 0
    print("RESULT: HTTP 200, but no generated text. Inspect finishReason / promptFeedback above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
