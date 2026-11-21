# DairyAI V3.14 — Gemini structured image extraction → Checking

**Apply after V3.13.** This patch is incremental. No new Alembic migration is needed.

## Configure Gemini (backend/.env or your deployment environment)

```dotenv
AI_PROVIDER=gemini
GEMINI_API_KEY=YOUR_REAL_GOOGLE_AI_STUDIO_API_KEY
GEMINI_MODEL=gemini-2.5-flash
AI_EXTRACTION_TIMEOUT=90
AI_EXTRACTION_MAX_ATTEMPTS=3
```

Use a supported Gemini model that can read images and supports `generateContent`; model names may vary by account and date. Never put the API key into frontend files, commit it into Git, or paste it into logs. Set the key in the **server** environment; restart your FastAPI service after edits. You can change the timeout if needed. Avoid classic OCR fallbacks by keeping `AI_PROVIDER=gemini` (unless you deliberately configure another AI fallback).

Check the setup using your browser (no secret returned):

`GET http://localhost:8000/api/ai/health`

A working configuration returns an object with `provider: "gemini"`, `configured: true`, `connected: true`, and the configured model. Connection validation uses a **read-only model-metadata GET**. On the server, the Gemini provider repeats this check before submitting private images, with a 60-second cache per provider instance. It cannot guarantee model quota or per-image generation success; the first real generation may still fail. The frontend will show an error and retain the selected image in memory for retry while that page remains open; after a page reload, select the photo again. Actual credentials are not included with this patch and cannot be verified without your own deployment settings.

## Owner's workflow (simple)

1. Go to **दूध नोंद (Milk)** → **फोटो स्कॅन**. Choose an actual register image.
2. Confirm the **date** and **morning/evening shift** shown in the owner UI, then tick **योग्य नोंदी तपासणीत जोडा** if you want verified entries sent directly to Checking. This option is **off by default** to prevent wrong-day imports.
3. Tap **Gemini ने वाचा आणि तपासा**. The UI checks Gemini connectivity **before uploading the image**. The backend separately verifies it **before sending the image to Gemini**.
4. The application shows **Extracted / Matched rolls / Unmatched / In Check** counts. Every extracted row remains in the scan archive with its original values and warnings.
5. High-confidence rows with a **unique exact registered dairy roll**, no contradictory farmer name (if visible), positive plausible quantity, confirmed date and compatible shift, and no duplicate/uncertainty warnings are queued to V3 Checking. Click **तपासणी** to inspect FAT/SNF and approve as usual. **No final earning or bank payment is posted by extraction or queueing.**
6. Unmatched, ambiguous, low-confidence or duplicate rows stay in **Scan Review** for manual matching/correction. Use **तपासणी यादीत पाठवा** after human review and correction.

For register photos that do not print a date on each line, the owner's explicitly confirmed scan date may fill an absent row date. This provenance is marked `source: owner_selected`; the model does **not** invent a date. A conflicting explicit date in the photo prevents automatic queueing.

The configured response uses `generationConfig.responseMimeType=application/json` **and** `responseJsonSchema`. Extraction rows include raw/transcribed source values, explicit confidence/uncertainty fields and structured farmer/quantity/quality data. All schema output and confidence values are validated by the backend; a structured JSON response alone is **not proof of correctness**.

## Supported API additions

- `POST /api/scans?kind=milk&auto_queue_to_check=true&collection_date=YYYY-MM-DD&shift=morning` — multipart `file`. Only OWNER/MANAGER can auto-queue. The endpoint returns `summary` and `auto_queue` counts; partial conflicts stay in review.
- `GET /api/scans/{batch_id}` — includes `summary.extracted_rows`, `summary.matched_rows`, `summary.unmatched_rows`, `summary.queued_to_check`.
- `GET /api/ai/health` — checks live Gemini model connectivity; no API key echoed.

## Test

From `backend/`:

```powershell
$env:PYTHONPATH = "."
python -m pytest -q tests/test_gemini_structured_check_v314.py tests/test_llm_scan_mode.py
```

The tests **mock Gemini calls** and exercise error paths, schema inclusion, roll matching (including Marathi digits and leading zeros), and API Checking routing. For production readiness, run a real-image pilot against your own valid Gemini key, confirm a selection of handwritten rows manually, and verify the V3 Checking ledger never contains wrong farmer/day/shift assignments. Monitor quota and image retention policies for personal data. Do not let model output write directly to approved bills.

Reference: https://ai.google.dev/gemini-api/docs/structured-output ; https://ai.google.dev/api/generate-content
