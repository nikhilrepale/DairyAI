"""Network-free tests for the Gemini production-path diagnostic instrumentation."""
from __future__ import annotations

import io
import json
import logging
import os
import time

import pytest
import requests
from PIL import Image

from app.services.ocr import GeminiVisionOCRProvider, OCRProviderError


def sample_image():
    buf = io.BytesIO()
    Image.new("RGB", (70, 55), "white").save(buf, "PNG")
    return buf.getvalue()


def response(status: int, body: dict):
    res = requests.Response()
    res.status_code = status
    res._content = json.dumps(body).encode()
    res.url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
    return res


def provider(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-do-not-log")
    monkeypatch.setenv("GEMINI_DIAGNOSTICS", "1")
    monkeypatch.setenv("AI_EXTRACTION_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("AI_EXTRACTION_TIMEOUT", "2")
    p = GeminiVisionOCRProvider()
    p._ready_until = time.monotonic() + 1000
    return p


def test_exact_app_payload_logs_safe_metadata(monkeypatch, caplog):
    p = provider(monkeypatch)
    seen = {}
    result = {"register_type": "MILK_REGISTER", "raw_text": "D001 7.2",
              "extracted_rows": [], "warnings": [], "extraction_errors": []}

    def fake_post(url, **kwargs):
        seen["url"] = url
        seen["payload"] = kwargs["json"]
        return response(200, {"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(result)}]}}]})

    monkeypatch.setattr("app.services.ocr.requests.post", fake_post)
    with caplog.at_level(logging.WARNING):
        document = p.recognize_register(sample_image(), "MILK_REGISTER")
    assert document.metadata["structured_extraction"]["extracted_rows"] == []
    assert "gemini-3.8-flash" in seen["url"]
    assert seen["payload"]["generationConfig"]["responseJsonSchema"]
    assert "inline_data" in str(seen["payload"]["contents"][0]["parts"][1])
    assert "GEMINI_DIAG stage=structured_validated" in caplog.text
    assert "secret-do-not-log" not in caplog.text
    assert "D001 7.2" not in caplog.text


def test_one_timeout_logs_type_not_token(monkeypatch, caplog):
    p = provider(monkeypatch)
    calls = []

    def fake_post(*a, **kw):
        calls.append(True)
        raise requests.ReadTimeout("private response delay")

    monkeypatch.setattr("app.services.ocr.requests.post", fake_post)
    with caplog.at_level(logging.WARNING):
        with pytest.raises(OCRProviderError, match="ReadTimeout"):
            p.recognize_register(sample_image(), "MILK_REGISTER")
    assert len(calls) == 1
    assert '"error_type": "ReadTimeout"' in caplog.text
    assert "secret-do-not-log" not in caplog.text
    assert "private response delay" not in caplog.text


def test_http_error_status_visible_without_credentials(monkeypatch, caplog):
    p = provider(monkeypatch)
    monkeypatch.setattr("app.services.ocr.requests.post", lambda *a, **k: response(
        400, {"error": {"message": "schema rejected"}}))
    with caplog.at_level(logging.WARNING):
        with pytest.raises(OCRProviderError, match="schema rejected"):
            p.recognize_register(sample_image(), "MILK_REGISTER")
    assert '"status": 400' in caplog.text
    assert "secret-do-not-log" not in caplog.text


def test_diagnostics_opt_in_only(monkeypatch, caplog):
    p = provider(monkeypatch)
    monkeypatch.delenv("GEMINI_DIAGNOSTICS")
    monkeypatch.setattr("app.services.ocr.requests.post", lambda *a, **k: response(200, {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps({
            "register_type": "MILK_REGISTER", "raw_text": "one row", "extracted_rows": [],
            "warnings": [], "extraction_errors": []})}]}}]}))
    with caplog.at_level(logging.WARNING):
        p.recognize_register(sample_image(), "MILK_REGISTER")
    assert "GEMINI_DIAG" not in caplog.text


def test_private_response_capture_redacts_key_and_refuses_overwrite(tmp_path):
    import importlib.util
    from pathlib import Path

    file = Path(__file__).resolve().parents[1] / "scripts" / "diagnose_gemini_app.py"
    spec = importlib.util.spec_from_file_location("diagnose_gemini_app_v316", file)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    destination = tmp_path / "capture.json"
    upstream = response(400, {"error": {"message": "bad payload secret-do-not-log"}})
    module.write_private_response(destination, upstream, "secret-do-not-log")
    output = destination.read_text()
    assert "secret-do-not-log" not in output
    assert "[REDACTED]" in output
    assert '"http_status": 400' in output
    with pytest.raises(FileExistsError):
        module.write_private_response(destination, upstream, "secret-do-not-log")
