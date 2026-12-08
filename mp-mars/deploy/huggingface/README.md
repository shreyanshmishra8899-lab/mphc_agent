---
title: MP-MARS API
emoji: ⚖️
colorFrom: indigo
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Backend for the MP-MARS petition drafting pipeline
---

# MP-MARS backend

FastAPI + LangGraph backend for MP-MARS (bail/quashing petition drafting for
the High Court of Madhya Pradesh). The code lives on GitHub and is cloned at
build time - see the Dockerfile. The frontend is hosted separately on Vercel.

Health check: `/health`
