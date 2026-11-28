"""Compact, single-call Gemini contracts for RATE_CHART and CATTLE_FEED_PURCHASE.

All model data is untrusted. Numeric/date/customer/product validation stays in
ExtractionService and in human approval. These helpers NEVER write to the DB.
"""
from __future__ import annotations

import os
from typing import Any

from .gemini_scan_v318 import build_payload as build_milk_payload, DIGITS

PROMPTS = {
    "RATE_CHART": (
        "Read this milk FAT×SNF rate chart. Return every visible row. "
        "fats = FAT row labels top to bottom; snfs = SNF column labels left to right; "
        "rates = 2D rows aligned to fats and snfs (rates[i][j]). "
        "All values are strings; use null for unclear/missing values. "
        "Read headings to identify cow or buffalo; if absent return null. "
        "Copy numbers exactly, convert Marathi numerals, retain zeros. "
        "No estimation, interpolation or fabricated cells. JSON only."
    ),
    "CATTLE_FEED_PURCHASE": (
        "Extract ALL cattle feed sales rows. Each row: roll (farmer roll number, "
        "keep leading zeroes), product (feed name), product_code, qty, unit, "
        "date (YYYY-MM-DD only when explicit), amount (only if printed). "
        "Copy each item separately, even several products for the same farmer. "
        "Marathi digits to ASCII. Use null if unreadable. Never infer roll "
        "from name or calculate prices. Ignore totals and header. JSON only."
    ),
}

S = {"type": ["string", "null"]}
CHART_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "milk_type": S,
        "fats": {"type": "array", "items": S},
        "snfs": {"type": "array", "items": S},
        "rates": {"type": "array", "items": {"type": "array", "items": S}},
    },
    "required": ["milk_type", "fats", "snfs", "rates"],
}
FEED_FIELDS = ("roll", "product", "product_code", "qty", "unit", "date", "amount")
FEED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"rows": {"type": "array", "items": {
        "type": "object", "properties": {field: S for field in FEED_FIELDS},
        "required": list(FEED_FIELDS),
    }}},
    "required": ["rows"],
}


def build_payload(image_bytes: bytes, model: str, kind: str) -> tuple[dict, int]:
    """Use existing resize/exif/size limits, no duplicate network/preflight call."""
    if kind not in PROMPTS:
        raise ValueError(f"Unsupported compact Gemini document kind {kind}")
    payload, n = build_milk_payload(image_bytes, model)
    payload["contents"][0]["parts"][0]["text"] = PROMPTS[kind]
    config = payload["generationConfig"]
    config["responseJsonSchema"] = CHART_SCHEMA if kind == "RATE_CHART" else FEED_SCHEMA
    # Larger real-world charts can have hundreds of cells; leave configurable.
    max_tokens = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "16384"))
    config["maxOutputTokens"] = max_tokens
    return payload, n


def _string(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Extracted fields must be strings or null")
    val = value.strip().translate(DIGITS)
    return val or None


def _field(value: Any) -> dict:
    raw = _string(value)
    return {"value": raw, "raw_text": raw, "confidence": None,
            "bounding_box": None, "uncertainty_reason": None}


def normalize_result(payload: Any, kind: str) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Gemini result is not a JSON object")
    if kind == "RATE_CHART":
        fats, snfs, rates = payload.get("fats"), payload.get("snfs"), payload.get("rates")
        if not all(isinstance(x, list) for x in (fats, snfs, rates)):
            raise ValueError("Gemini chart missing axes or matrix")
        if not fats or not snfs or len(fats) > 100 or len(snfs) > 100 or len(fats)*len(snfs) > 5000:
            raise ValueError("Gemini chart has no usable axes or too many cells")
        if len(rates) != len(fats):
            raise ValueError("Gemini chart row count does not match FAT labels")
        if any(not isinstance(row, list) or len(row) != len(snfs) for row in rates):
            raise ValueError("Gemini chart column count does not match SNF labels")
        fats = [_string(x) for x in fats]
        snfs = [_string(x) for x in snfs]
        if any(not x for x in fats + snfs):
            raise ValueError("Gemini chart has ambiguous FAT/SNF axis labels")
        matrix = [{"fat_value": _field(f), "snf_value": _field(s), "rate": _field(rates[i][j])}
                  for i, f in enumerate(fats) for j, s in enumerate(snfs)]
        text = f"FAT: {', '.join(fats)}; SNF: {', '.join(snfs)}; {len(matrix)} cells"
        return {"register_type": kind, "raw_text": text,
                "milk_type": _field(payload.get("milk_type")),
                "chart_type": _field("FAT_SNF_MATRIX"), "currency_unit": _field(None),
                "effective_date": _field(None), "printed_instructions": _field(None),
                "fat_values": [_field(x) for x in fats], "snf_values": [_field(x) for x in snfs],
                "matrix_cells": matrix,
                "warnings": ["Verify every AI-transcribed rate against the original photograph"],
                "extraction_errors": []}
    if kind == "CATTLE_FEED_PURCHASE":
        rows = payload.get("rows")
        if not isinstance(rows, list) or len(rows) > 500:
            raise ValueError("Gemini feed result missing rows or exceeds 500 rows")
        mapping = {"customer_code": "roll", "customer_name": None,
                   "product_code": "product_code", "product_name": "product",
                   "quantity": "qty", "unit": "unit", "date": "date", "amount": "amount"}
        extracted = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            normalized = {field: _field(item.get(origin)) if origin else _field(None)
                          for field, origin in mapping.items()}
            if all(v["value"] is None for v in normalized.values()):
                continue
            normalized.update({"row_confidence": None, "field_confidence": {},
                               "warnings": ["Review farmer roll and feed type before posting"]})
            extracted.append(normalized)
        if not extracted:
            raise ValueError("Gemini found no legible cattle feed rows")
        text = '\n'.join(' | '.join(str(r[k]["value"] or "") for k in
                     ("customer_code", "product_name", "quantity")) for r in extracted)
        return {"register_type": kind, "raw_text": text, "extracted_rows": extracted,
                "warnings": ["Review AI-extracted feed sales before approval"],
                "extraction_errors": []}
    raise ValueError(f"Unsupported compact Gemini document kind: {kind}")
