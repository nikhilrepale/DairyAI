# DairyAI V3.18 — Gemini scan fix built from uploaded backend files

**Scope:** Backend-only source-aligned Git patch. It modifies the exact uploaded revisions of `backend/app/main.py`, `backend/app/services/ocr.py`, `backend/app/services/extraction.py`, and `backend/app/services/document_classifier.py`. It adds a compact Gemini module, a smoke-test script and regression tests. **No database migration; no frontend replacement.**

## What caused the old failure

* With `AI_PROVIDER=ollama` set (e.g. in an IDE Run Configuration), the uploaded `OCRProviderFactory` ignored `OCR_PROVIDER=gemini` and used Ollama. Its malformed JSON led to HTTP 503 from `/api/scans`.
* The uploaded Gemini provider sent a large, deeply nested field schema and blocked scanning on a separate model metadata GET request, even when a direct Gemini `generateContent` probe worked.
* The frontend AI health widget selected `AI_PROVIDER` separately, so it could report Ollama while the scanner was intended to use Gemini.

## Apply

From your repository root (the folder containing `backend`):

```powershell
git status --short
git apply --check .\DairyAI_V3_18_Gemini_Exact_Uploaded_Backend.patch
git apply .\DairyAI_V3_18_Gemini_Exact_Uploaded_Backend.patch
```

**This patch is based on the backend uploaded in the conversation, not the V3.16/V3.17 patch baseline.** Do not replay V3.17 first. If `git apply --check` fails, run:

```powershell
git apply --check --verbose .\DairyAI_V3_18_Gemini_Exact_Uploaded_Backend.patch
```

Do not use `--reject`, `--3way`, or `--force` to silently merge a different version. First compare the named file with the uploaded source. Back up your branch/commit before applying.

## Configure `backend/.env`

```dotenv
AI_PROVIDER=gemini
OCR_PROVIDER=gemini
AI_FALLBACK_PROVIDERS=
OCR_FALLBACK_PROVIDERS=
GEMINI_MODEL=gemini-3.8-flash
GEMINI_API_KEY=YOUR_KEY_HERE
GEMINI_REGISTER_MODE=compact
GEMINI_MAX_IMAGE_EDGE=2400
GEMINI_MAX_OUTPUT_TOKENS=16384
GEMINI_THINKING_LEVEL=
AI_EXTRACTION_TIMEOUT=90
AI_EXTRACTION_MAX_ATTEMPTS=1
```

> Keep the API key **private** and never commit `.env`. `GEMINI_THINKING_LEVEL` is intentionally blank; only set `LOW` if your model supports it. An IDE/PowerShell environment variable can override a value in `.env` because `load_dotenv(..., override=False)` is used. Restart the Python process after editing.

## Test WITHOUT writing farmer records to PostgreSQL

From the repository root:

```powershell
python backend/scripts/verify_gemini_scan_v318.py
python backend/scripts/verify_gemini_scan_v318.py --image "C:\photos\milk-register.jpg" --debug --output "C:\temp\gemini-rows-private.json"
```

Expected: `Effective OCR provider: gemini`, `OCR provider: gemini`, `Extracted milk rows: N`. The JSON output is **private** because it can contain names and roll numbers. This script does not create scan batches or collect payments.

## Test the real API

```powershell
cd backend
$env:PYTHONPATH="."
python -m pytest -q tests/test_exact_source_gemini_v318.py
python -m uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000/api/ocr/health`; verify `selected_provider` is `gemini`. Also check `http://localhost:8000/api/ai/health`. The latter performs a small **real** text `generateContent` call to check access, not a model metadata GET. Then upload a real register photo in **AI Scan**, choose **Milk** (to avoid an unnecessary document-classification request), and inspect `summary.extracted_rows`, `summary.matched_rows`, and `summary.unmatched_rows` in the response.

**Checking safeguard:** The compact model does not invent confidence scores. Rows remain unapproved in scan review. They are not automatically considered high-confidence for transfer to Checking; correct/verify them in the scan screen before using the existing Check workflow. This patch fixes extraction routing and parsing, not automatic payment approval.

## Understanding errors

| Symptom | What to check |
| --- | --- |
| Effective provider `ollama` | Set `OCR_PROVIDER=gemini`; check IDE run environment variables and restart |
| HTTP 400 | Look at returned Gemini error; try blank `GEMINI_THINKING_LEVEL` and standard `GEMINI_REGISTER_MODE=compact` |
| HTTP 401 / 403 | API key permissions, restrictions, and project/model access |
| HTTP 429 | Quota / rate limit |
| `ReadTimeout` | Network/response latency. Check image dimensions, reduce rows/photo size, increase timeout cautiously |
| `MAX_TOKENS` | Reduce photo row count or increase `GEMINI_MAX_OUTPUT_TOKENS` (max 32768 in this adapter) |
| Extracted rows but 0 matched | Check exact farmer roll numbers, including leading zeroes, against that dairy's customer codes |
| Extracted but not in Checking | AI rows are intentionally low-confidence until verified; use existing scan review and Check action |

## Limitations

* Tests mock external Gemini responses. They cannot verify your private API key or real model responses from this environment.
* A long register might need two photos. The adapter does not guarantee every illegible row is extracted.
* Only the milk-register flow gets the smaller schema. Feed, rate-chart and advance OCR use the existing legacy request path to avoid introducing unrelated regressions.
* The existing backend finance/settlement rules are unchanged.
