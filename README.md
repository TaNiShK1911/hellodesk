# Hellodesk: an AI voice receptionist for small clinics

Hellodesk answers a clinic's calls in **English, Hindi and Hinglish**. It books, reschedules and cancels appointments on a
real slot calendar, answers questions from the clinic's own information, hands the call to a human when it should
(and alerts the owner), and logs every call. The owner can correct the receptionist's mistakes in the dashboard, and those
corrections retrain a small intent model.

Built for HackOdisha 6.0. **Demo clinic: "Smile Dental" (fictional). Browser calling only: there is no phone number yet.**

- Live demo: https://hellodesk-henna.vercel.app (backend on Render, database on Supabase; see [DEPLOY.md](DEPLOY.md))
- The demo has **no login** and calls real providers. Treat the URL as private. See [SECURITY.md](SECURITY.md).

## What is real and what is not

| Real, tested | Not done / limits |
|---|---|
| Typed and spoken (Gnani STT + TTS) calls in the browser, English and Hindi | No phone number / telephony (researched, skipped: [TODO_VERIFY.md](TODO_VERIFY.md)) |
| LangGraph agent: book, reschedule, cancel, FAQ (RAG), handoff; 24 scripted regression conversations | Push-to-talk, not hands-free; barge-in only stops playback in the browser |
| Dashboard on live data: calls, transcripts, appointments, handoffs, knowledge base, insights, settings | No authentication (demo mode) |
| Owner alerts via Telegram (verified live), Twilio implemented but never run | Twilio WhatsApp/SMS untested; no credentials |
| Small adapted intent/handoff model (LoRA on MuRIL), evaluated against a generic LLM, retrained from owner corrections | **All training and test data is synthetic.** Real call quality is unmeasured |
| Security hardening (rate limits, origin checks, size/time caps, CSP) with tests | Deployed backend runs the generic classifier: the adapted model needs PyTorch (local only) |

## Architecture

```mermaid
flowchart LR
  B[Browser: Next.js dashboard + call panel] -- "WebSocket /ws/call (audio or text)" --> API
  B -- "REST /api/*" --> API
  subgraph API[FastAPI backend]
    S[CallSession: consent, turns, latency] --> STT[STT: Gnani or mock]
    S --> AG[LangGraph agent]
    AG --> CL{Classifier}
    CL -- generic --> LLM[Gemini or rules]
    CL -- adapted --> M[LoRA model: MuRIL]
    AG --> T[Tools: availability, book, reschedule, cancel, FAQ retrieval, handoff]
    S --> TTS[TTS: Gnani or mock]
    AG --> N[Notify: Twilio, Telegram, log]
  end
  T --> DB[(Postgres: Supabase, or SQLite locally)]
  S --> DB
  DB --> C[Owner corrections] --> R[ml/retrain.py] --> M
```

Everything runs end to end **with zero API keys** (`MOCK_VOICE=1 MOCK_LLM=1 MOCK_NOTIFY=1`, SQLite). Real providers are switched on with env vars.

## Run it locally (mock mode, no keys)

```bash
pip install -r backend/requirements.txt
pnpm install
cp .env.example .env            # all MOCK_* flags default to 1

python scripts/seed_db.py       # tables + demo clinic (also done automatically on backend start)
python -m uvicorn backend.main:app --port 8000
pnpm dev                        # http://localhost:3000 -> Dashboard -> "Try a call"
```

Typed calls work immediately. In mock mode there is no real voice: the browser reads replies aloud with its own speech synthesis,
and microphone audio cannot be transcribed (the panel says so). `python scripts/demo_reset.py` restores the clean demo state.

### Real mode

Set `MOCK_VOICE=0` + `GNANI_API_KEY`, `MOCK_LLM=0` + `LLM_PROVIDER=featherless` `FEATHERLESS_API_KEY` (Gemini `LLM_API_KEY` + `LLM_MODEL` stay configured as the automatic backup), `MOCK_NOTIFY=0` + Telegram or Twilio variables.
Postgres: `DATABASE_URL=postgresql+psycopg://...` (tables are created on start).

| Variable | Purpose |
|---|---|
| `MOCK_VOICE`, `MOCK_LLM`, `MOCK_NOTIFY` | 1 = mock (default), 0 = real provider |
| `GNANI_API_KEY` (+ `GNANI_BASE_URL`, `GNANI_STT_MODEL`, `GNANI_TTS_MODEL`, `GNANI_VOICE`) | Gnani speech-to-text and text-to-speech |
| `LLM_PROVIDER`, `FEATHERLESS_API_KEY`, `FEATHERLESS_MODEL` | Language model. `featherless` (default model `zai-org/GLM-5.2`) is primary |
| `LLM_API_KEY`, `LLM_MODEL` | Gemini: backup when Featherless fails (or the only LLM if `LLM_PROVIDER=gemini`). If both fail, the agent falls back to rules |
| `DATABASE_URL` | Empty = local SQLite. Supabase: use the session-pooler string |
| `CLASSIFIER` | `generic` (LLM) or `adapted` (trained model, needs `torch`/`peft`) |
| `HANDOFF_THRESHOLD` | Hand off below this classifier confidence (default 0.6) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`; `TWILIO_*`, `OWNER_NOTIFY_TO` | Owner alerts |
| `ADAPTION_API_KEY` | Adaption dataset optimization (ML scripts only) |
| `CORS_ORIGINS`, `RATE_LIMIT_*`, `WS_*`, `MAX_*` | Security and limits (see `.env.example`) |
| `NEXT_PUBLIC_BACKEND_URL` | Frontend build: backend URL |

`.env.example` documents every variable.

## Tests

```bash
python -m pytest backend          # ~100 tests: agent regression conversations, voice, REST, security, ML tooling (no network, no keys)
pnpm build                        # type checks the frontend
python scripts/e2e/run.py         # real-browser test of the whole dashboard (needs Edge/Chrome and `pnpm build`)
```

## ML pipeline

All data is **synthetic** (template-generated, labelled as such in `ml/data/metadata.json`, in every row, and in the UI).

```bash
python ml/generate_synthetic.py       # 500 conversations (en/hi/hinglish), split 400/50/50 by conversation
python ml/export_review.py            # 40 samples as CSV for hand-checking labels
python ml/train_adaption.py           # upload TRAIN split to Adaption + credit estimate (spends nothing)
python ml/train_adaption.py --run     # real Adaption dataset optimization (spends credits), then label-checks every row
python ml/train_lora.py --data original   # train the small model (-> ml/models/adapted)
python ml/evaluate.py                 # held-out comparison -> ml/results/latest.json (dashboard Insights reads this)
python ml/retrain.py                  # owner corrections -> warm-start retrain -> re-evaluate -> promote only if no regression
```

The test set has 25 conversations from the training phrasing pool and 25 from a separate pool never used in training, so it
measures wording generalisation and not template memorisation.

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

Numbers are copied from `ml/results/latest.json` by `scripts/update_readme_results.py`. They come from a small synthetic test set:
treat differences of a few points as noise, and do not read them as real-world accuracy.

## How this maps to the sponsor tracks

**Gnani (voice AI).** Speech in and out is Gnani's REST API: Prisma (`prisma-v3.0`, `codemix`, `indic-auto` language detection) for speech-to-text and Timbre
(`timbre-v3.0`, voice Shivani) for text-to-speech, in `backend/voice/gnani.py`, verified live in English and Hindi. Streaming endpoints were
not used (their message formats were not verified). Latency per turn is measured and shown in the call panel.

**Adaption (dataset optimization, custom model training, continuous learning).**
- *Dataset optimization:* `ml/train_adaption.py` uploaded the synthetic training split (1,644 rows) to Adaption and ran `datasets.adapt` (17 credits). **What it actually did here:** it returned 835 rows (all 643 unique utterance/label pairs, about half the duplicate rows dropped), left our labels untouched, and replaced the completions with long chat-assistant style replies that do not carry a label (0 of 835), so those rewrites were not usable for a classifier. We trained on our own utterance and label for the rows Adaption kept. A plain-deduplication control was trained too. **Result: no improvement** over training on the full original data (see the table); it did beat plain deduplication. Adaption's step is built for instruction-tuning data, which is a poor fit for short labelled utterances.
- *Custom model training:* a LoRA fine-tune of MuRIL with intent and handoff heads (`ml/train_lora.py`), trained on the original and on the Adaption-optimized data, compared on the held-out set. Adaption's AutoScientist was **not** used: its docs recommend 20,000+ rows (we have about 1,600) and do not say how to serve the downloaded checkpoint.
- *Continuous learning:* the owner marks a wrong intent in a transcript, the correction is stored, `ml/retrain.py` fine-tunes from the current model with the corrections oversampled, re-evaluates on the held-out set, and promotes the new model only if it did not regress. The dashboard has a Retrain button with live status.

**Open (impact and privacy).** Small clinics miss calls when the front desk is busy; this answers in the caller's language, books real slots, and escalates to a person for medical, billing and unhappy callers
(it never gives medical advice). Privacy: callers hear a recording notice and consent is stored, transcripts can be deleted per call, `scripts/purge_old_calls.py` enforces retention,
logs hold no names or numbers, and the adapted model runs locally. Honest caveat: the demo has no login and real provider calls send audio/text to Gnani and Gemini.

**ArgosX (security).** [SECURITY.md](SECURITY.md) lists what was done and what was not, with tests for each item.

## Limitations (please read)

- Synthetic data only; real-call accuracy is unknown. The adapted model is less accurate than the generic LLM on the held-out set, and Adaption's dataset step did not improve it. The adapted model's confidence is under-calibrated, so some correct predictions fall under the 0.6 handoff threshold.
- Each turn takes about 2-4 s with Gemini plus about 1 s of speech synthesis: slower than a human receptionist.
- Hindi FAQ answers in mock mode are static templates; with Gemini they come from the knowledge base.
- Cancel/reschedule are verified by name + phone only.
- Free-tier hosting sleeps when idle; the deployed backend has no PyTorch.
- The code was written for one clinic, one timezone (Asia/Kolkata), four fixed services and a 30-minute grid.

More detail: [TODO_VERIFY.md](TODO_VERIFY.md) (every unverified provider assumption), [DEMO.md](DEMO.md) (3-minute script), [DEPLOY.md](DEPLOY.md).
