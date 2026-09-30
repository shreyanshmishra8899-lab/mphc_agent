"""Local LLM client - talks to a locally running Ollama server (qwen2.5:7b-instruct by default).

No API keys, no network calls beyond localhost. If the Ollama server is not
running, every call raises LLMUnavailableError with instructions to start it.
"""
import json
import os
import re
import requests

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct")
DEFAULT_TIMEOUT = int(os.environ.get("MPMARS_LLM_TIMEOUT", "600"))
# qwen2.5:7b-instruct on CPU-only Ollama runs at only a few tokens/sec on
# typical laptop hardware (no GPU picked up) - a single structured-JSON call
# with this schema can take 2-4 minutes. Raise MPMARS_LLM_TIMEOUT further, or
# set OLLAMA_MODEL to a smaller pulled model (e.g. qwen2.5:3b-instruct), if
# calls still time out.


class LLMUnavailableError(RuntimeError):
    pass


class LLMOutputError(RuntimeError):
    """Raised when the model's output could not be parsed as required (e.g. JSON)."""


def _post(path: str, payload: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    try:
        resp = requests.post(f"{OLLAMA_HOST}{path}", json=payload, timeout=timeout)
    except requests.exceptions.ConnectionError as exc:
        raise LLMUnavailableError(
            f"Could not reach Ollama at {OLLAMA_HOST}. "
            f"Start it with `ollama serve` and make sure `{OLLAMA_MODEL}` is pulled "
            f"(`ollama pull {OLLAMA_MODEL}`)."
        ) from exc
    if resp.status_code == 404 and "model" in resp.text.lower():
        raise LLMUnavailableError(
            f"Model '{OLLAMA_MODEL}' not found on the Ollama server. "
            f"Run `ollama pull {OLLAMA_MODEL}` first."
        )
    resp.raise_for_status()
    return resp.json()


def complete(prompt: str, *, json_mode: bool = False, temperature: float = 0.0,
             model: str | None = None, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Single-turn completion. Returns the raw text response."""
    payload = {
        "model": model or OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature},
    }
    if json_mode:
        payload["format"] = "json"
    data = _post("/api/generate", payload, timeout=timeout)
    return data.get("response", "")


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _extract_json_text(raw: str) -> str:
    raw = raw.strip()
    m = _JSON_FENCE_RE.search(raw)
    if m:
        return m.group(1).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        return raw[start:end + 1]
    start = raw.find("[")
    end = raw.rfind("]")
    if start != -1 and end != -1 and end > start:
        return raw[start:end + 1]
    return raw


def complete_json(prompt: str, *, temperature: float = 0.0, model: str | None = None,
                   timeout: int = DEFAULT_TIMEOUT, retries: int = 2) -> dict:
    """Completion that must return parseable JSON. Retries once with a stricter
    reminder if the first attempt does not parse."""
    last_err = None
    attempt_prompt = prompt
    for attempt in range(retries + 1):
        raw = complete(attempt_prompt, json_mode=True, temperature=temperature,
                        model=model, timeout=timeout)
        candidate = _extract_json_text(raw)
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_err = exc
            attempt_prompt = (
                prompt
                + "\n\nYour previous reply could not be parsed as JSON. "
                  "Return ONLY a single valid JSON object or array, no prose, no markdown fences."
            )
    raise LLMOutputError(f"Model did not return valid JSON after {retries + 1} attempts: {last_err}")


def is_available() -> bool:
    try:
        requests.get(f"{OLLAMA_HOST}/api/tags", timeout=5)
        return True
    except requests.exceptions.RequestException:
        return False
