# MP-MARS backend (FastAPI + LangGraph). The React frontend is deployed
# separately from mp-mars/frontend (Vercel).
#
#   docker build -t mpmars .
#   docker run -p 8000:8000 --env-file .env mpmars      # then open http://localhost:8000/health
#
# or simply: docker compose up --build
#
# The Groq key is NOT baked into the image: pass it at run time with
# --env-file .env (see .env.example) or -e GROQ_API_KEY=...

FROM python:3.12-slim

# Tesseract OCR (English + Hindi) for scanned chargesheets
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hin \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Pre-build the Chroma vector index from corpus/processed/ (downloads the
# MiniLM embedding model once). If the download fails, the server builds it
# on first use, or falls back to TF-IDF search.
RUN python -m mpmars.retrieval.chroma_index || echo "Chroma index not built now - it will be built on first use"

EXPOSE 8000
# hosts like Railway/Render tell the app which port to use via $PORT
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}
