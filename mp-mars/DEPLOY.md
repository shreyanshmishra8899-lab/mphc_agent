# Deploying MP-MARS

The app is split into two parts, deployed separately:

| Folder | What | Host |
|---|---|---|
| `mp-mars/backend` | FastAPI + LangGraph pipeline, Tesseract OCR, Chroma index (Docker) | **Railway** |
| `mp-mars/frontend` | React + Vite UI | **Vercel** |

Plan: a new Railway account starts on a 30-day trial with a one-time $5
credit (no card). For the full version with Chroma, use the Hobby plan
($5/month, includes $5 of usage); the free plan's 0.5 GB RAM is too small
for it (see "Low memory" below). Vercel's free Hobby plan is enough for the frontend.

## 0. Push to GitHub

Both hosts deploy from your GitHub repo. From the repo root (`mphc_agent`):

```bash
git add -A
git status          # check that no .env file is listed
git commit -m "..."
git push origin main
```

## 1. Backend on Railway

1. Sign in at https://railway.com with GitHub.
2. **New Project → Deploy from GitHub repo** → pick `mphc_agent`.
3. Open the new service → **Settings**:
   - **Root Directory**: `/mp-mars/backend`. Railway then finds the Dockerfile there.
   - **Networking → Generate Domain**: gives you `https://<something>.up.railway.app`.
     If it asks for a port, enter `8000`.
4. **Variables** tab → add:

   | Variable | Value |
   |---|---|
   | `GROQ_API_KEY` | your Groq key (required) |
   | `ALLOWED_ORIGINS` | your Vercel URL, e.g. `https://mp-mars.vercel.app` (fill in after step 2) |
   | `GROQ_MODEL` | `openai/gpt-oss-120b` |
   | `MPMARS_ACCESS_KEY` | a password you choose; stops strangers spending your credit |
   | `MPMARS_DATA_DIR` | `/data` |
   | `INDIANKANOON_API_TOKEN` | optional |

5. **Add a volume** so cases survive redeploys: right-click the service on
   the project canvas (or press Ctrl/Cmd+K) → **Add Volume**, mount path `/data`.

The first build takes about 5-10 minutes (Tesseract, Python packages,
building the search index). Watch **Deployments → View logs**. When you see
`Uvicorn running on http://0.0.0.0:...`, open:

- `https://<your-domain>.up.railway.app/`: `{"status": "ok"}`
- `https://<your-domain>.up.railway.app/health`: should show
  `"llm_available": true`, `"model_ok": true`, `"auth_required": true`

### Low memory (free plan, 0.5 GB)

If the service keeps restarting or the logs show it was killed for memory,
add the variable `MPMARS_DENSE_BACKEND` = `tfidf`. Search then uses the
lighter TF-IDF index instead of Chroma, which needs much less RAM. Results
are a bit less precise, and everything else works the same.

## 2. Frontend on Vercel

1. https://vercel.com → **Add New → Project** → import `mphc_agent`.
2. **Root Directory**: `mp-mars/frontend`. Vercel detects Vite automatically.
3. **Environment Variables**: `VITE_API_URL` = `https://<your-domain>.up.railway.app`
   (no trailing slash).
4. **Deploy**. Redeploy whenever you change `VITE_API_URL`; it's fixed at build time.
5. Copy the Vercel URL into Railway's `ALLOWED_ORIGINS` variable.

The app asks for the access key once and remembers it in that browser.
Every push to `main` redeploys both.

## 3. Costs to watch

- Railway bills by usage (CPU and RAM per second). Check
  **Workspace → Usage** after a few days. You can set a usage limit there so
  it can never exceed your budget.
- Groq and Indian Kanoon bill separately on their own accounts.

## Other hosts

The same `mp-mars/backend/Dockerfile` runs anywhere that runs Docker containers:

- **Render**: Web Service → Docker, root directory `mp-mars/backend`. The free
  512 MB plan needs `MPMARS_DENSE_BACKEND=tfidf`. Render free has no
  persistent disk, so cases reset on restart.
- **Hugging Face Spaces**: files in `backend/deploy/huggingface/`. Hugging Face
  currently gives new free accounts no CPU quota, so it needs PRO.
- **Your own machine**: `docker compose up --build` in `mp-mars/backend` (see README.md).
