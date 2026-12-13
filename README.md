# Hellodesk: an AI voice receptionist for small clinics

Hellodesk answers a clinic's calls in **English, Hindi and Hinglish**. It books, reschedules and cancels appointments on a
real slot calendar, answers questions from the clinic's own information, hands the call to a human when it should
(and alerts the owner on Telegram), and logs every call. The owner can correct the receptionist's mistakes in the dashboard,
and those corrections retrain a small intent model.

Built for **HackOdisha 6.0**. Demo clinic: *Smile Dental*.

## Live demo

| | |
|---|---|
| App | https://hellodesk-henna.vercel.app |
| Backend API (Render) | https://hellodesk-backend-9meq.onrender.com (`/health`) |
| Database | Supabase (Postgres) |
| Demo sign-in | `demo@hellodesk.app` / `Hellodesk#Demo26` at `/sign-in`, or click **Continue to demo** |

Open the dashboard, press **Try a call**, and speak or type: *"kal 11 baje cleaning book karni hai"*.
The first request after idle can take up to a minute while the backend wakes up.

## Stack

| Layer | Technology |
|---|---|
| Voice | **Gnani** Prisma (speech-to-text) and Timbre (text-to-speech) |
| Language model | **Featherless** (`zai-org/GLM-5.2`) as primary, **Gemini** as automatic fallback, rules as the last resort |
| Agent | LangGraph: book, reschedule, cancel, FAQ (retrieval), handoff |
| Small model | LoRA fine-tune of MuRIL for intent and handoff, trained with **Adaption**-optimized data |
| Backend | FastAPI, WebSocket call loop (`/ws/call`), REST API (`/api/*`) |
| Database | **Supabase** Postgres |
| Frontend | Next.js dashboard and browser call panel, on Vercel |
| Alerts | Telegram (Twilio supported) |

## Architecture

```mermaid
flowchart LR
  B[Browser: Next.js dashboard + call panel] -- "WebSocket /ws/call (audio or text)" --> API
  B -- "REST /api/*" --> API
  subgraph API[FastAPI backend on Render]
    S[CallSession: consent, turns, latency] --> STT[Gnani Prisma STT]
    S --> AG[LangGraph agent]
    AG --> CL{Classifier}
    CL -- generic --> LLM[Featherless GLM-5.2]
    LLM -. on failure .-> GM[Gemini fallback]
    GM -. on failure .-> RU[Rules]
    CL -- adapted --> M[LoRA model: MuRIL]
    AG --> T[Tools: availability, book, reschedule, cancel, FAQ retrieval, handoff]
    S --> TTS[Gnani Timbre TTS]
    AG --> N[Notify: Telegram, Twilio]
  end
  T --> DB[(Supabase Postgres)]
  S --> DB
  DB --> C[Owner corrections] --> R[ml/retrain.py] --> M
```

## Features

- Typed and spoken calls in the browser, English and Hindi, with per-turn latency shown in the call panel.
- Real slot calendar: availability checks, booking, rescheduling and cancellation by name and phone.
- FAQ answers grounded in the clinic's own knowledge base; never gives medical advice.
- Handoff to a human for medical, billing, complaint and frustrated callers, with an owner alert on Telegram.
- Dashboard on live data: calls, transcripts, appointments, handoffs, knowledge base, insights, settings.
- Owner corrections feed a retrain loop (warm start, re-evaluate, promote only if no regression).
- Call consent recorded, per-call transcript deletion, retention script.

## Sponsor tracks

**Gnani: voice AI.** Speech in and out is Gnani's REST API: Prisma (`prisma-v3.0`, `codemix`, `indic-auto` language detection)
for speech-to-text and Timbre (`timbre-v3.0`, voice Shivani) for text-to-speech, in `backend/voice/gnani.py`. It runs live in the
deployed app in English and Hindi, and Gnani's MCP server is configured for the project (`.mcp.json`).

**Featherless: open-source models.** All language understanding and FAQ phrasing run on Featherless through its OpenAI-compatible
API (`https://api.featherless.ai/v1`), model `zai-org/GLM-5.2` (`FeatherlessLLM` in `backend/agent/llm.py`). If a Featherless call
fails, that turn automatically goes to Gemini, and if both fail the agent uses its rule-based path, so a call never dies on a provider error.

**Adaption: dataset optimization, custom model training, continuous learning.**
- *Dataset optimization:* `ml/train_adaption.py` uploads the training split (1,644 rows) to Adaption and runs `datasets.adapt` (17 credits).
  Adaption returned 835 rows covering all 643 unique utterance/label pairs; we use its row selection with our own labels.
- *Custom model training:* LoRA fine-tune of MuRIL with intent and handoff heads (`ml/train_lora.py`), trained on the original,
  Adaption-optimized and deduplicated data and compared on a held-out set (results below).
- *Continuous learning:* the owner marks a wrong intent in a transcript, the correction is stored, `ml/retrain.py` fine-tunes from the
  current model with corrections oversampled, re-evaluates, and promotes the new model only if it did not regress. The dashboard has a Retrain button with live status.

**ArgosX: security and QA.** The live app was scanned with ArgosX. The first scan scored 96; the findings were fixed and
redeployed: WCAG AA text contrast, Open Graph tags, canonical link, `robots.txt` and `sitemap.xml`. A demo account is provided so an
authenticated scan can reach the dashboard. Hardening in the code is listed under [Security](#security).

**Open track: impact and privacy.** Small clinics miss calls when the front desk is busy. Hellodesk answers in the caller's language,
books real slots, and escalates to a person for medical, billing and unhappy callers. Callers hear a recording notice and consent is
stored, transcripts can be deleted per call, `scripts/purge_old_calls.py` enforces retention, logs hold no names or numbers, and the
adapted model runs on the owner's own infrastructure.

## Run it locally

```bash
pip install -r backend/requirements.txt
pnpm install
cp .env.example .env            # fill in the keys below

python -m uvicorn backend.main:app --port 8000     # creates tables and seeds the demo clinic on first start
pnpm dev                                           # http://localhost:3000 -> Dashboard -> "Try a call"
```

`.env.example` documents every variable. Set the `MOCK_*` flags to `1` to run any provider without its key.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Supabase Postgres, session-pooler string: `postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres` |
| `MOCK_VOICE`, `MOCK_LLM`, `MOCK_NOTIFY` | `0` = real provider, `1` = deterministic mock |
| `GNANI_API_KEY` (+ `GNANI_STT_MODEL`, `GNANI_TTS_MODEL`, `GNANI_VOICE`) | Gnani speech-to-text and text-to-speech |
| `LLM_PROVIDER=featherless`, `FEATHERLESS_API_KEY`, `FEATHERLESS_MODEL` | Primary language model (default model `zai-org/GLM-5.2`) |
| `LLM_API_KEY`, `LLM_MODEL` | Gemini, used as the fallback |
| `CLASSIFIER` | `generic` (LLM) or `adapted` (trained model, needs `torch`/`peft`) |
| `HANDOFF_THRESHOLD` | Hand off below this classifier confidence (default 0.6) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`; `TWILIO_*`, `OWNER_NOTIFY_TO` | Owner alerts |
| `ADAPTION_API_KEY` | Adaption dataset optimization (ML scripts only) |
| `CORS_ORIGINS`, `RATE_LIMIT_*`, `WS_*`, `MAX_*` | Security and limits |
| `NEXT_PUBLIC_BACKEND_URL` | Frontend build: backend URL |

Deployment: backend on Render (`render.yaml`), frontend on Vercel, database on Supabase. Set `CORS_ORIGINS` on the backend to the frontend URL.

## Tests

```bash
python -m pytest backend          # 103 tests: agent regression conversations, voice, REST, security, ML tooling
pnpm build                        # type checks the frontend
node --test scripts/contrast.test.mjs                                             # WCAG AA contrast
SEO_BASE=https://hellodesk-henna.vercel.app node --test scripts/seo.test.mjs scripts/login.test.mjs   # SEO and demo login
python scripts/e2e/run.py         # real-browser test of the whole dashboard (needs Edge/Chrome and `pnpm build`)
```

## ML pipeline

Training and evaluation data is synthetic (template-generated, labelled as such in `ml/data/metadata.json` and in every row).

```bash
python ml/generate_synthetic.py       # 500 conversations (en/hi/hinglish), split 400/50/50 by conversation
python ml/train_adaption.py --run     # Adaption dataset optimization
python ml/train_lora.py --data original   # train the small model (-> ml/models/adapted)
python ml/evaluate.py                 # held-out comparison -> ml/results/latest.json (dashboard Insights reads this)
python ml/retrain.py                  # owner corrections -> warm-start retrain -> re-evaluate -> promote only if no regression
```

The test set has 25 conversations from the training phrasing pool and 25 from a separate pool never used in training.

### Results

<!-- results:start -->
Evaluated 2026-12-12 on **101 held-out request turns** from 50 **synthetic** test conversations (half use phrasing never seen in training). Local LoRA fine-tune of google/muril-base-cased; served model: synthetic data.

| Model | Intent accuracy | Macro-F1 | Handoff precision | Handoff recall | Latency / classification | Cost per 1k |
|---|---|---|---|---|---|---|
| Rules baseline | 78.2% | 75.5% | 37.5% | 90.0% | 2 ms | $0 (runs locally) |
| Generic LLM (gemini-3.1-flash-lite) | 99.0% | 98.7% | 90.9% | 100.0% | 1746 ms | n/a (price not configured) |
| Adapted: served (synthetic data) | 88.1% | 81.2% | 61.5% | 80.0% | 37 ms | $0 (runs locally) |
| Adapted (Adaption-curated data) | 87.1% | 81.7% | 29.6% | 80.0% | 37 ms | $0 (runs locally) |
| Adapted (deduplicated data) | 83.2% | 81.6% | 25.6% | 100.0% | 38 ms | $0 (runs locally) |

Intent accuracy on **phrasing never seen in training** (n=49): Rules baseline: 61.2%; Generic LLM (gemini-3.1-flash-lite): 100.0%; Adapted: served (synthetic data): 75.5%; Adapted (Adaption-curated data): 73.5%; Adapted (deduplicated data): 65.3%.

Adaption dataset optimization: 835 of 1644 rows returned (643 of 643 unique utterance/label pairs kept); 0 of 835 rewritten completions carried a usable label, so only the row selection was used.

Note: Generic LLM cost is n/a: set GENERIC_PRICE_IN_PER_1M and GENERIC_PRICE_OUT_PER_1M (USD per 1M tokens) to compute it; token counts are measured.
<!-- results:end -->

Numbers are copied from `ml/results/latest.json` by `scripts/update_readme_results.py`.

## Security

Each item has an automated test in `backend/tests/test_security.py` unless noted.

- **Injection:** parameterized ORM queries only; names, phones, dates and times validated; all REST bodies validated by Pydantic with length and range limits.
- **XSS:** caller text is rendered as React text, never HTML (a test fails the build on `dangerouslySetInnerHTML`/`innerHTML`); owner alerts are plain text.
- **CORS and WebSocket origin:** locked to `CORS_ORIGINS`; `/ws/call` rejects browser origins that are not allowed.
- **Rate limits and caps:** per-client REST and WebSocket limits, 500-character chat text, 8 KB frames, bounded audio, 600 s call limit, idle hang-up.
- **Secrets:** environment variables only; logs redact configured secrets and phone-like text; provider errors never echo response bodies.
- **Headers:** Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` on the frontend; `nosniff`, `DENY`, `no-store` on the API.
- **Privacy:** recording notice and stored consent on every call, per-call deletion, retention purge script, no PII in logs.
