"""No live Google API calls: unit tests for the standalone Gemini probe."""
import argparse
import base64
from pathlib import Path
from unittest.mock import patch

from scripts import gemini_probe as probe


def test_text_payload_is_minimal():
    args = argparse.Namespace(image=None, structured=False, prompt=None)
    payload = probe.build_payload(args)
    assert "generationConfig" not in payload
    assert payload["contents"][0]["parts"] == [{"text": "Reply with exactly this text: DAIRYAI_GEMINI_OK"}]


def test_image_payload_embeds_real_file_and_schema(tmp_path):
    path = tmp_path / "example.jpg"
    path.write_bytes(b"testimage")
    args = argparse.Namespace(image=path, structured=True, prompt=None)
    payload = probe.build_payload(args)
    parts = payload["contents"][0]["parts"]
    assert parts[1]["inline_data"]["mime_type"] == "image/jpeg"
    assert base64.b64decode(parts[1]["inline_data"]["data"]) == b"testimage"
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    assert "row_count" in payload["generationConfig"]["responseSchema"]["properties"]


def test_failure_prints_http_status_and_actual_body(capsys):
    from requests import Response
    response = Response()
    response.status_code = 429
    response._content = b'{"error":{"message":"Quota exceeded","code":429}}'
    result = probe.display_response(response, "secret", None)
    assert result["error"]["code"] == 429
    output = capsys.readouterr().out
    assert "HTTP status: 429" in output
    assert "Quota exceeded" in output


def test_key_redacted_even_if_provider_echos_it():
    assert probe.visible_response('bad key abc123', 'abc123') == 'bad key [REDACTED_API_KEY]'


def test_probe_uses_configured_model_and_returns_response(monkeypatch, capsys):
    from requests import Response
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-secret")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.6-flash")
    r = Response()
    r.status_code = 200
    r._content = b'{"candidates":[{"content":{"parts":[{"text":"DAIRYAI_GEMINI_OK"}]}}]}'
    with patch.object(probe, "run_request", return_value=r) as send:
        assert probe.main(["--skip-model-check"]) == 0
        assert "gemini-3.6-flash:generateContent" in send.call_args.args[1]
    out = capsys.readouterr().out
    assert "DAIRYAI_GEMINI_OK" in out
    assert "unit-test-secret" not in out
