# Hugging Face Space for the MP-MARS backend (FastAPI + LangGraph).
#
# The Space repo holds only this Dockerfile and its README.md. At build time
# the code is cloned from GitHub, so every "Factory rebuild" of the Space
# deploys the latest pushed version of the main branch.
#
# Private GitHub repo? Add a Space secret named GITHUB_TOKEN (a fine-grained
# token with read access to the repo); it is used only during the build.
#
# Runtime secrets (Space -> Settings -> Variables and secrets):
#   GROQ_API_KEY (required), GROQ_MODEL, INDIANKANOON_API_TOKEN, MPMARS_ACCESS_KEY

FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hin git \
 && rm -rf /var/lib/apt/lists/*

# Spaces run containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1
WORKDIR /home/user

ARG REPO_URL=https://github.com/shreyanshmishra8899-lab/mphc_agent.git
ARG BRANCH=main
RUN --mount=type=secret,id=GITHUB_TOKEN,mode=0444,required=false \
    TOKEN="$(cat /run/secrets/GITHUB_TOKEN 2>/dev/null || true)"; \
    if [ -n "$TOKEN" ]; then URL="$(echo "$REPO_URL" | sed "s#https://#https://x-access-token:${TOKEN}@#")"; else URL="$REPO_URL"; fi; \
    git clone --depth 1 --branch "$BRANCH" "$URL" repo && rm -rf repo/.git

WORKDIR /home/user/repo/mp-mars/backend
RUN pip install --no-cache-dir --user -r requirements.txt

# Build the Chroma vector index now (downloads the MiniLM embedding model
# once) so the first request after a restart doesn't wait for it.
RUN python -m mpmars.retrieval.chroma_index || echo "Chroma index not built now - it will be built on first use"

EXPOSE 7860
CMD ["sh", "-c", "python -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860}"]
