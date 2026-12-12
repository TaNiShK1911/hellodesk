# TODO_VERIFY: unverified provider assumptions and known issues

Nothing below has been run against a live provider. Every integration has a mock path and the app runs end to end with no keys.

## Gnani (voice). Docs read: https://docs.gnani.ai (STT overview, TTS inference, audio formats, voices, languages)

Implemented in `backend/voice/gnani.py` using only what the docs state. Request shapes are unit-tested with `httpx.MockTransport`, **not** against the real API (no key available).

| Item | Status |
|---|---|
| Base URL `https://api.vachana.ai`, header `X-API-Key-ID` | Stated in docs |
| STT `POST /stt/v3` multipart (`audio_file`, `language_code`, `model`, `format`), response `transcript` + `detected_language_code` | Stated in docs/marketing example. `model=prisma-v3.0` and `format=codemix` come from the docs' own Hindi/English example |
| STT accepted audio container / sample rate for REST | **Not stated.** We send 16 kHz mono 16-bit WAV from the browser. Confirm it is accepted |
| STT streaming `WS /stt/v3/stream` | Exists, **message format not read** (`docs.gnani.ai/api/STT/stt-websocket.md`). Not used. Push-to-talk + REST (clips up to 30 s) instead, so latency is per-utterance, not streaming |
| `language_code` values: `hi-IN`, `en-IN`, `indic-auto`, lists like `hi-IN,en-IN` | Stated. We use `indic-auto` for "Auto" |
| TTS `POST /api/v1/tts/inference`, JSON in, binary audio out | Stated |
| TTS `voice` default, `language` default, `speed` default | **Not stated.** We always send `voice` (`GNANI_VOICE`, default `Shivani`) and `language` (`hi-IN`/`en-IN`) |
| TTS `timbre-v3.0` + voice `Shivani` speaks both Hindi and English naturally | Docs list Hindi and English samples per voice. **Listen and confirm** |
| TTS rate limit: docs example shows "Only 1 active request is allowed at a time" (429) | Adapter serializes TTS requests with a lock. Plan limits **not read** |
| Pricing, free trial, signup terms | **Not read** (`limits-and-billing.md`). Anything costing money: ask before enabling `MOCK_VOICE=0` |
| Marketing TTS sample uses `vachana-voice-v3` / voice `Karan`, which are not in the official catalog | We ignore it and use the docs' model names |
| Latency, real-world Hindi/Hinglish accuracy | Unmeasured |

To switch on: set `GNANI_API_KEY`, `MOCK_VOICE=0`.

## Voice loop design limits (by design, not bugs)
- Turn-taking is push-to-talk. No VAD yet.
- Barge-in: when the caller presses "Hold to talk" the browser stops playback and sends `interrupt`. The server does not stop in-flight TTS synthesis.
- Mock mode cannot transcribe microphone audio (it says so). Mock "TTS" returns a short beep; the browser speaks the text with `speechSynthesis` if available.
- Browser capture uses `ScriptProcessorNode` (deprecated but universally supported); move to AudioWorklet if it misbehaves.
- The call panel has been type-checked and built, but **not yet exercised in a real browser with a real microphone** at this point in the build.

## Environment notes
- `package.json` pins `pnpm@12.3.4`, which fails to self-install on the dev machine. Build was run with pnpm 10.15.1 and `npm_config_manage_package_manager_versions=false`.

## Credentials / integration status (checked 2026-12-13; secrets live only in the gitignored `.env`)
| Integration | Status |
|---|---|
| Gemini (`LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.1-flash-lite`) | **Verified**: key valid, `generateContent` returned a correct Hinglish intent in ~1.4 s. `gemini-2.5-flash` returns 404 ("no longer available to new users") for this key, so do not use it |
| Supabase REST (`SUPABASE_URL` + service key) | **Verified**: `/rest/v1/` returns 200. No tables exist yet |
| Supabase Postgres from the backend | **Blocked**: needs `DATABASE_URL` with the DB password (not provided). Backend runs on SQLite meanwhile. Apply `supabase/migrations/0001_init.sql` via the Supabase MCP (after `/mcp` authentication) or the SQL editor, then set `DATABASE_URL` |
| Supabase MCP (`.mcp.json`, project scope) | Added. **Needs interactive OAuth**: run `claude /mcp`, pick `supabase`, Authenticate |
| Gnani MCP (`.mcp.json`: `uvx gnani-mcp`, stdio, docs.gnani.ai/mcp/introduction.md) | Added without a key. Needs `GNANI_API_KEY` in the environment or `~/.gnani/credentials` (`api_key = ...`) |
| Gnani API key | **Missing**: `GNANI_API_KEY` is empty, so real STT/TTS is untested. Voice stays in mock mode |
