# DairyAI V3.16 — diagnose Gemini success in probe but failure in the live app

This patch changes **no dairy data, billing, migrations, frontend, or core extraction rules**. It adds opt-in, metadata-only tracing to the **existing** `GeminiVisionOCRProvider`, and a CLI that executes that same provider, prompt, JSON schema, image encoding, preflight GET, HTTP call, and structured-result validator. Run against the **same image** used in DairyAI.

## 1. Installation (apply after V3.14; compatible with V3.15)

Run from the repository root (folder containing `backend/` and `frontend/`):

```powershell
# Place the downloaded .patch in this folder first
 git apply --check .\DairyAI_V3_16_Gemini_App_Extraction_Diagnostics.patch
 git apply .\DairyAI_V3_16_Gemini_App_Extraction_Diagnostics.patch
 cd backend
 python -m pip install -r requirements.txt
```

No `alembic upgrade` is needed for this diagnostic patch.

## 2. Confirm which model the *running app* uses

In `backend/.env`:

```dotenv
AI_PROVIDER=gemini
GEMINI_MODEL=gemini-3.8-flash
GEMINI_API_KEY=YOUR_REAL_KEY
```

`GEMINI_MODEL` must be the *exact model ID which your working standalone probe used*. If the model name differs, use that known working model ID instead. The diagnostic does not assume all accounts can call the same models.

Restart your FastAPI backend after changing `.env`. A shell or IDE run configuration can override `.env`; use the effective settings reported by the diagnostic. Do not paste your key into logs, Git, or chat.

With FastAPI running, inspect these read-only URLs:

- `http://localhost:8000/api/health`
- `http://localhost:8000/api/ai/health` — look for `configured`, `connected`, and the **effective** model.
- `http://localhost:8000/api/ocr/health` — look at the **selected provider**. If it is not `gemini`, the web application's OCR chain isn't the one tested in your standalone probe.

These health checks do **not** prove the full image payload will succeed.

## 3. Reproduce the exact DairyAI OCR request (one attempt, no DB writes)

Run from your repository root. Use the SAME image that failed in the web UI:

```powershell
python backend/scripts/diagnose_gemini_app.py --image "C:\photos\register.jpg" --timeout 45
```

The tool prints metadata-only `GEMINI_DIAG stage=...` events including:

- `recognition_start`, `preflight_start`, `preflight_result`, `image_ready`
- `payload_ready`: prompt characters, input image bytes, schema bytes, and total JSON payload bytes
- `request_started`: attempt 1 and timeout value
- `http_response`: HTTP code, elapsed milliseconds, response length
- `timeout`: `ReadTimeout` or `ConnectTimeout` if applicable
- `response_envelope`: number of candidates and finish reason (not the farmer text)
- `structured_validated`: number of extracted rows after the application's parser

**It never prints your Gemini key, request prompt, image data, or farmer names by default.** It does not contact PostgreSQL and does not create entries in Checking.

### See the actual raw Gemini response

Explicitly opt in to writing the **private** response to a local file:

```powershell
python backend/scripts/diagnose_gemini_app.py --image "C:\photos\register.jpg" --timeout 90 --save-response "C:\temp\gemini_response_private.json"
```

This captures the **actual full DairyAI request response**, including HTTP error JSON (e.g. unsupported `responseJsonSchema`) or the model's generated content, even when DairyAI's validation rejects it. It does not show the API key. It will refuse to overwrite an existing file—use a fresh name for the next attempt. The output can contain farmer names and milk quantities, so never upload or commit it without removing those details.

For an intentional local-only data inspection:

```powershell
python backend/scripts/diagnose_gemini_app.py --image "C:\photos\register.jpg" --show-rows
```

### Isolate the likely failure

1. Working simple probe (small schema), **same register image and model**:

   ```powershell
   python backend/scripts/gemini_probe.py --model gemini-3.8-flash --image "C:\photos\register.jpg" --structured --read-timeout 45
   ```

2. Exact app request:

   ```powershell
   python backend/scripts/diagnose_gemini_app.py --image "C:\photos\register.jpg" --timeout 45
   ```

3. If app fails with HTTP 400, test whether the **detailed JSON schema** is responsible:

   ```powershell
   python backend/scripts/diagnose_gemini_app.py --image "C:\photos\register.jpg" --timeout 45 --without-schema
   ```

4. If the exact request never reaches `request_started`, test whether **metadata preflight** is the blocker:

   ```powershell
   python backend/scripts/diagnose_gemini_app.py --image "C:\photos\register.jpg" --timeout 45 --skip-preflight
   ```

5. If the full request returns `ReadTimeout`, try `--timeout 120` once. It is **not** proof that increasing the timeout permanently solves the issue; the detailed schema/image may require redesign or resizing. A timeout has **no HTTP body** to save.

`--without-schema` and `--skip-preflight` are deliberately diagnostic-only differences; they do not change the normal web app. They help isolate which stage fails.

## 4. Inspect the live FastAPI upload path

For an actual click from the DairyAI UI, add to `backend/.env`:

```dotenv
GEMINI_DIAGNOSTICS=1
AI_EXTRACTION_MAX_ATTEMPTS=1
AI_EXTRACTION_TIMEOUT=45
```

Restart FastAPI; reproduce ONE image upload; inspect its console for `GEMINI_DIAG` messages. This turns on metadata-only timing logs for the normal app as well. The retry count of 1 is **temporary for debugging**. When finished, remove the `GEMINI_DIAGNOSTICS` line and restore normal retry/timeout settings.

## 5. How to interpret results

| Last stage / result | Likely issue | Next action |
| --- | --- | --- |
| `preflight_result connected=false` | Backend runtime model configuration, GET restrictions or connectivity | Compare `GEMINI_MODEL` and key scope with your working CLI; retry with `--skip-preflight` |
| `image_ready`, but not `request_started` | Prompt/schema construction error | Inspect Python exception, register type, and image format |
| `request_started` → `timeout` (`ConnectTimeout`) | Network/proxy/DNS/TLS path | Test network and proxy settings for the same Python interpreter |
| `request_started` → `timeout` (`ReadTimeout`) | Large image/schema or slow generation | Compare payload size, test `--without-schema`, optionally longer timeout |
| `http_response status=400` | Payload/model parameters or JSON schema rejected | Use `--save-response` and inspect Gemini's precise error message |
| `http_response status=429` | Quota / request rate | Check Gemini API quota and billing for the API project |
| `http_response status=200` then no candidates | Safety/block/empty response | Inspect `finishReason`, `promptFeedback` in private response |
| `http_response status=200` then validation fails | API worked; app's parser/expected structure rejected output | Inspect `body.candidates[0].content.parts` in private response; fix mapping after confirming structure |
| `structured_validated` but no rows in Checking | OCR succeeded; later farmer roll matching, confidence, date, or owner approval rules block posting | Inspect scan response `summary`, `auto_queue`, and review tab. Do **not** approve automatically |
| Exact CLI works, web upload fails | Difference upstream/downstream of OCR | Compare effective API runtime env, upload bytes, `kind`, auth, and FastAPI logs |

## 6. Verification

```powershell
cd backend
$env:PYTHONPATH='.'
python -m pytest -q tests/test_gemini_app_diagnostics_v316.py tests/test_gemini_probe_v315.py
```

**Privacy**: do not send your actual `.env`, API key, raw register photo with personal details, or unredacted raw Gemini response in a bug report. For help, share only the `GEMINI_DIAG` metadata lines, the HTTP status, finish reason and exception type.
