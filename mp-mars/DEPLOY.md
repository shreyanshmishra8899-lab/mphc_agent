# Deploying MP-MARS

- **Backend** (FastAPI, LangGraph, OCR, Chroma): Hugging Face Spaces, Docker.
- **Frontend** (React, `web/`): Vercel.

Vercel can't run the backend: its functions stop after 300 s, keep no files
between requests, and can't install Tesseract.

## 0. Push to GitHub

From the repo root (`mphc_agent`):

```bash
git add -A
git status          # check mp-mars/.env is NOT listed
git commit -m "Groq LLM, bug fixes, React frontend, deployment config"
git push origin main
```

## 1. Backend on Hugging Face Spaces

1. Sign in at https://huggingface.co → **New Space**.
   - Space name: `mp-mars` · SDK: **Docker** (blank template) · Hardware: **CPU basic (free)**.
2. In the new Space, open **Files** → upload the two files from
   `mp-mars/deploy/huggingface/`: `Dockerfile` and `README.md`
   (replace the Space's own README.md).
3. **Settings → Variables and secrets** → add secrets:
   - `GROQ_API_KEY` = your Groq key (required)
   - `GROQ_MODEL` = `openai/gpt-oss-120b`
   - `MPMARS_ACCESS_KEY` = any password you choose (stops strangers using your credit)
   - `INDIANKANOON_API_TOKEN` = optional
   - `GITHUB_TOKEN` = only if the GitHub repo is private (fine-grained token, read-only, this repo)
4. The Space builds automatically (5-10 minutes the first time). When it says
   **Running**, open `https://<your-hf-username>-mp-mars.hf.space/health`.
   You should see `"llm_available": true` and `"auth_required": true`.

To deploy new code later: push to GitHub, then Space → **Settings → Factory rebuild**.

Free-tier notes: the Space sleeps after a period without visits (the first
request then takes a minute to wake it), and cases/outputs are wiped whenever
it restarts. That's fine for demos; download the .docx you want to keep.

## 2. Frontend on Vercel

1. https://vercel.com → **Add New → Project** → import the GitHub repo `mphc_agent`.
2. **Root Directory**: `mp-mars/web` (click Edit). Framework is detected as Vite.
3. **Environment Variables**: `VITE_API_URL` = `https://<your-hf-username>-mp-mars.hf.space`
   (no trailing slash).
4. **Deploy**. Open the Vercel URL; the first API call asks for the access
   key you set as `MPMARS_ACCESS_KEY` and remembers it in that browser.

Every push to `main` redeploys the frontend automatically. If you change
`VITE_API_URL`, redeploy, because it's baked in at build time.
