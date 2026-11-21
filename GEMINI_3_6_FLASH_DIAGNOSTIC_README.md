# DairyAI: Gemini 3.6 Flash direct-response diagnostic

This is an **additive diagnostic patch** for V3.14+; it doesn't modify extraction, payments,
FastAPI routes, database schema or farmer records. It uses the same v1beta `generateContent`
REST endpoint as `backend/app/services/ocr.py`, but performs a **single request with no retries**.

## 1. Configure the key in `backend/.env`

```dotenv
AI_PROVIDER=gemini
GEMINI_API_KEY=YOUR_REAL_API_KEY
GEMINI_MODEL=gemini-3.6-flash
```

Do not post your key in chat or commit `.env`. Note that a consumer Gemini subscription is
not proof that your *Gemini API* key/project has access or available API quota.

Install dependencies using the existing project requirements if necessary:

```powershell
cd backend
python -m pip install -r requirements.txt
cd ..
```

## 2. Run a minimal text-generation test

In PowerShell, from the project root:

```powershell
python backend/scripts/gemini_probe.py --model gemini-3.6-flash
```

This makes a model metadata request followed by **one** `generateContent` request that asks
Gemini to reply `DAIRYAI_GEMINI_OK`. It prints the HTTP status, elapsed seconds, **raw JSON**,
and generated model text. `200` with a non-empty candidate proves your key/model can generate
text from your computer. It does not guarantee that a complex image will finish in time.

To see the models available to your key:

```powershell
python backend/scripts/gemini_probe.py --list-models
```

## 3. Test an actual milk-register image

```powershell
python backend/scripts/gemini_probe.py --model gemini-3.6-flash --image "C:\\photos\\milk-register.jpg" --read-timeout 60
```

To also check schema-constrained JSON extraction (roll numbers, litres, FAT, SNF and row count):

```powershell
python backend/scripts/gemini_probe.py --model gemini-3.6-flash --image "C:\\photos\\milk-register.jpg" --structured --output gemini_test_response.json
```

The image must be a JPEG, PNG, WEBP, HEIC, or HEIF smaller than 8 MiB.
The optional JSON output may contain farmer information. Keep it private and don't commit it.
**This script does not match farmer IDs or save extracted entries**; it only diagnoses Gemini.

## 4. What results mean

| Output | Likely next step |
| --- | --- |
| HTTP 200 + generated text | Basic Gemini API access is working |
| HTTP 400 | Inspect model request/response schema in raw error |
| HTTP 401/403 | Check API key, API enablement, project permissions |
| HTTP 404 | Confirm model ID or call `--list-models` |
| HTTP 429 | API quota or rate limits; review the key's API project |
| HTTP 503/504 | Provider-side temporary failure or request deadline |
| `ConnectTimeout` | DNS, proxy, firewall, network connectivity |
| `ReadTimeout` | Request sent but result was not received within read timeout |

To bypass the optional model metadata lookup and test only generation:

```powershell
python backend/scripts/gemini_probe.py --skip-model-check --read-timeout 30
```

The script **never prints the key**. It shows the raw response because that is the purpose
of the diagnostic. Please redact names and phone numbers if you share image-test output.
