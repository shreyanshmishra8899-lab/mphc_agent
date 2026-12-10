# Deploying MP-MARS

Recommended: **the whole app on Railway**. One Docker container holds the
FastAPI backend, the LangGraph pipeline, Tesseract OCR, the Chroma search
index and the React frontend. Vercel for the frontend is optional; see
section 3.

Plan: a new Railway account starts on a 30-day trial with a one-time $5
credit (no card). For the full version with Chroma, use the Hobby plan
($5/month, includes $5 of usage); the free plan's 0.5 GB RAM is too small
for it (see "Low memory" below).

## 0. Push to GitHub

Railway deploys from your GitHub repo. From the repo root (`mphc_agent`):

```bash
git add -A
git status          # check mp-mars/.env is NOT listed
git commit -m "Groq LLM, bug fixes, React frontend, Docker + Railway deploy"
git push origin main
```

## 1. Create the Railway service

1. Sign in at https://railway.com with GitHub.
2. **New Project → Deploy from GitHub repo** → pick `mphc_agent`
   (allow Railway access to the repo if asked).
3. Open the new service → **Settings**:
   - **Root Directory**: `/mp-mars`. Railway then finds `mp-mars/Dockerfile` and builds with it.
   - **Networking → Generate Domain**: gives you `https://<something>.up.railway.app`.
     If it asks for a port, enter `8000`.
4. **Variables** tab → add:

   | Variable | Value |
   |---|---|
   | `GROQ_API_KEY` | your Groq key (required) |
   | `GROQ_MODEL` | `openai/gpt-oss-120b` |
   | `MPMARS_ACCESS_KEY` | a password you choose; stops strangers spending your credit |
   | `MPMARS_DATA_DIR` | `/data` |
   | `INDIANKANOON_API_TOKEN` | optional |

5. **Add a volume** so cases survive redeploys: right-click the service on
   the project canvas (or press Ctrl/Cmd+K) → **Add Volume**, mount path `/data`.

Railway builds and deploys automatically. The first build takes about 5-10
minutes (Tesseract, Python packages, building the search index). Watch
**Deployments → View logs**. When you see `Uvicorn running on http://0.0.0.0:...`, open:

- `https://<your-domain>.up.railway.app/health`: should show
  `"llm_available": true`, `"model_ok": true`, `"auth_required": true`
- `https://<your-domain>.up.railway.app/`: the MP-MARS app itself. It asks
  for the access key once and remembers it in that browser.

Every push to `main` redeploys automatically.

### Low memory (free plan, 0.5 GB)

If the service keeps restarting or the logs show it was killed for memory,
add the variable `MPMARS_DENSE_BACKEND` = `tfidf`. Search then uses the
lighter TF-IDF index instead of Chroma, which needs much less RAM. Results
are a bit less precise, and everything else works the same.

## 2. Costs to watch

- Railway bills by usage (CPU and RAM per second). Check
  **Workspace → Usage** after a few days. You can set a usage limit there so
  it can never exceed your budget.
- Groq and Indian Kanoon bill separately on their own accounts.

## 3. Optional: frontend on Vercel

Railway already serves the frontend at the root URL, so this is only needed
if you want a `*.vercel.app` address.

1. https://vercel.com → **Add New → Project** → import `mphc_agent`.
2. **Root Directory**: `mp-mars/web`. Vercel detects Vite automatically.
3. **Environment Variables**: `VITE_API_URL` = `https://<your-domain>.up.railway.app`
   (no trailing slash).
4. **Deploy**. Redeploy whenever you change `VITE_API_URL`; it's fixed at build time.

## Other hosts

The same `mp-mars/Dockerfile` runs anywhere that runs Docker containers:

- **Render**: Web Service → Docker. The free 512 MB plan needs
  `MPMARS_DENSE_BACKEND=tfidf`. Render free has no persistent disk, so cases
  reset on restart.
- **Hugging Face Spaces**: files in `deploy/huggingface/`. Hugging Face
  currently gives new free accounts no CPU quota, so it needs PRO.
- **Your own machine**: `docker compose up --build` (see README.md).
