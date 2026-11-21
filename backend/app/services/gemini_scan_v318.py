"""Compact, bounded Gemini milk-register contract (no database writes).

The model's JSON is untrusted. ExtractionService matches registered farmer roll
numbers and keeps uncertain values in the existing human review workflow.
"""
from __future__ import annotations

import base64
import io
import os
from typing import Any

from PIL import Image, ImageOps

FIELDS = ("roll_number", "farmer_name", "date", "shift", "milk_type", "litres", "fat", "snf")
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"rows": {"type": "array", "items": {
        "type": "object",
        "properties": {key: {"type": ["string", "null"]} for key in FIELDS},
        "required": list(FIELDS),
    }}},
    "required": ["rows"],
}

PROMPT = (
    "Extract ALL visible data rows from this handwritten dairy milk register photo, "
    "top to bottom. Respond with JSON containing rows. Each row must have these eight "
    "keys: roll_number, farmer_name, date, shift, milk_type, litres, fat, snf. "
    "Transcribe roll_number EXACTLY as written including leading zeroes; never "
    "guess a roll number from the farmer name. Values must be strings, or null "
    "for absent, illegible, or ambiguous values. Transcribe Marathi digits into "
    "ASCII digits; preserve decimals. date is YYYY-MM-DD only if the original "
    "document makes the date unambiguous. shift is morning/evening and milk_type "
    "is cow/buffalo only when explicitly stated. Ignore header and total rows. "
    "Do not infer missing numbers, calculate money, add imaginary rows, "
    "or merge two different farmers. Return JSON, no Markdown."
)

DIGITS = str.maketrans(
    "०१२३४५६७८९૦૧૨૩૪૫૬૭૮૯", "01234567890123456789"
)


def build_payload(image_bytes: bytes, model: str) -> tuple[dict[str, Any], int]:
    """Resize large photographs before base64 encoding; never change stored original."""
    try:
        max_edge = int(os.getenv("GEMINI_MAX_IMAGE_EDGE", "2400"))
        if not 1200 <= max_edge <= 4000:
            raise ValueError("GEMINI_MAX_IMAGE_EDGE must be 1200-4000")
        max_tokens = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "16384"))
        if not 1024 <= max_tokens <= 32768:
            raise ValueError("GEMINI_MAX_OUTPUT_TOKENS must be 1024-32768")
        with Image.open(io.BytesIO(image_bytes)) as source:
            if source.width * source.height > 60_000_000:
                raise ValueError("Image exceeds safe processing dimensions")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            stream = io.BytesIO()
            image.save(stream, "JPEG", quality=88, optimize=True)
            reduced = stream.getvalue()
    except (OSError, OverflowError) as exc:
        raise ValueError("Invalid or unsupported register photograph") from exc

    config: dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseJsonSchema": SCHEMA,
        "temperature": 0,
        "maxOutputTokens": max_tokens,
    }
    # Opt in only: model generations differ in thinking support. A working
    # basic generateContent call must not fail because of an optional setting.
    level = os.getenv("GEMINI_THINKING_LEVEL", "").strip().upper()
    if level:
        if level not in {"LOW", "MEDIUM", "HIGH"}:
            raise ValueError("GEMINI_THINKING_LEVEL must be LOW, MEDIUM, HIGH, or blank")
        if not model.lower().startswith("gemini-3"):
            raise ValueError("Thinking level is only configured here for Gemini 3 models")
        config["thinkingConfig"] = {"thinkingLevel": level}
    return {
        "contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(reduced).decode("ascii")}},
        ]}],
        "generationConfig": config,
    }, len(reduced)


def normalize_result(value: Any) -> dict[str, Any]:
    """Convert the compact response to the exact legacy ExtractionService shape.

    No fabricated high confidence: numerical data must be human reviewed.
    """
    if not isinstance(value, dict) or not isinstance(value.get("rows"), list):
        raise ValueError("Gemini JSON did not contain a rows array")
    if len(value["rows"]) > 500:
        raise ValueError("Gemini returned more than 500 rows in one photograph")
    mapping = {
        "customer_code": "roll_number", "customer_name": "farmer_name",
        "date": "date", "session": "shift", "milk_type": "milk_type",
        "quantity_litres": "litres", "fat_percent": "fat", "snf_percent": "snf",
    }
    results = []
    for item in value["rows"]:
        if not isinstance(item, dict):
            continue
        row: dict[str, Any] = {}
        for target, origin in mapping.items():
            original = item.get(origin)
            text = original.strip() if isinstance(original, str) else None
            if text:
                text = text.translate(DIGITS)
            else:
                text = None
            row[target] = {
                "value": text,
                "raw_text": original if isinstance(original, str) else None,
                "confidence": None, "bounding_box": None,
                "uncertainty_reason": None,
            }
        if not any(entry["value"] is not None for entry in row.values()):
            continue
        row["row_confidence"] = None
        row["field_confidence"] = {}
        row["warnings"] = ["AI transcription: verify against the uploaded photograph"]
        results.append(row)
    if not results:
        raise ValueError("Gemini found no readable milk rows")

    transcription = "\n".join(
        " | ".join(row[name]["value"] or "" for name in
                   ("customer_code", "customer_name", "quantity_litres", "fat_percent", "snf_percent"))
        for row in results
    )
    return {
        "register_type": "MILK_REGISTER",
        "raw_text": transcription,
        "extracted_rows": results,
        "warnings": ["Review AI-transcribed values before approval"],
        "extraction_errors": [],
    }
