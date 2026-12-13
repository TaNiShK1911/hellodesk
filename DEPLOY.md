# Deploying Hellodesk: Supabase (database) + Render (backend) + Vercel (frontend)

Order matters: database, then backend (you need its URL), then frontend (it is built with the backend URL), then a final
CORS update on the backend with the frontend URL.

## 0. Read this first

- **There is no login.** Anyone with the frontend URL can open the dashboard (transcripts, phone numbers), place calls
  that spend your Gnani and Gemini credits, and trigger Telegram alerts. Rate limits and call caps exist
  (`SECURITY.md`) but are not access control. For anything beyond a short demo, keep the URL private or put the app
  behind an authenticating proxy, and prefer `MOCK_VOICE=1 MOCK_LLM=1` on a public URL.
- The free Render plan sleeps after about 15 minutes idle (the first request takes ~30-60 s) and has 512 MB RAM. That is why the deployed
  backend runs `CLASSIFIER=generic`: the trained adapted model needs PyTorch (about 1 GB) and is only available when running locally.
  `Retrain` in the dashboard does not work on Render for the same reason.

## 1. Supabase (Postgres)

1. In the Supabase dashboard open **Connect** and copy the **Session pooler** connection string (host `aws-0-<region>.pooler.supabase.com`, port 5432, user `postgres.<project-ref>`). Render cannot reach the direct host (`db.<ref>.supabase.co`) because it is IPv6-only.
2. Rewrite its scheme for SQLAlchemy: `postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`. This is your `DATABASE_URL`. The password is the database password (Project Settings → Database), not the service key.
3. Tables are created automatically on first start (the backend runs `create_all` and seeds the demo clinic). `supabase/migrations/0001_init.sql` is the same schema if you prefer to apply it by hand (SQL editor, or the Supabase MCP once authenticated).

## 2. Render (backend)

Blueprint: **New → Blueprint →** pick this repo (`render.yaml`). Set the `sync: false` variables when asked:

| Variable | Value |
|---|---|
| `DATABASE_URL` | from step 1 |
| `CORS_ORIGINS` | the Vercel URL (set after step 3; use `http://localhost:3000` until then) |
| `FEATHERLESS_API_KEY`, `LLM_API_KEY`, `GNANI_API_KEY` | your keys (Featherless is the primary LLM; `LLM_API_KEY` is the Gemini backup) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | your bot and chat |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | optional (not used by the backend today) |

Check `https://<service>.onrender.com/health` returns `{"status":"ok",...}`.

## 3. Vercel (frontend)

Import the repo (framework: Next.js, root directory: repository root). One environment variable, needed at **build** time:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_BACKEND_URL` | `https://<service>.onrender.com` (no trailing slash) |

The Content-Security-Policy in `next.config.mjs` is built from this variable, so changing the backend URL requires a redeploy.

## 4. Close the loop

Set Render's `CORS_ORIGINS` to the Vercel URL (exactly, with `https://`, no trailing slash) and redeploy. Without it the browser blocks API calls and the call panel's WebSocket is rejected by the Origin check.

## Verify

Open the Vercel URL → Dashboard → **Try a call** → type a booking. Then check the call appears under Call history.

## This project's live deployment

| Piece | Where |
|---|---|
| Frontend (Vercel) | https://hellodesk-henna.vercel.app |
| Backend (Render, free plan, Singapore) | https://hellodesk-backend-9meq.onrender.com (`/health`) |
| Database (Supabase Postgres) | project `axsrrklaomuebmrawfoy`, reached through the Tokyo session pooler |

Notes from the first deployment:
- The Vercel project was created by uploading the frontend files through the Vercel API; it is **not** connected to GitHub, so pushes to `main` redeploy only the backend (Render auto-deploys from `main`). Connect the repo in the Vercel dashboard (Project → Settings → Git) to get automatic frontend deploys, and keep `NEXT_PUBLIC_BACKEND_URL` set on the project.
- The Render backend runs with real providers (`MOCK_VOICE=0`, `MOCK_LLM=0`, `MOCK_NOTIFY=0`) and `CLASSIFIER=generic`. A live typed call returned a correct, spoken (Gnani) answer in roughly 3 s of agent time plus about 1 s of voice synthesis.
- Free Render services sleep when idle: the first request after a quiet period can take a minute.
