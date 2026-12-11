"""MP-MARS package. Loads mp-mars/.env (GROQ_API_KEY etc.) on import, before
any submodule reads its environment variables at import time."""
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:  # python-dotenv not installed: rely on real environment variables
    pass
