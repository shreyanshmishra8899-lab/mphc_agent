"""LLM client - talks to the Groq API (OpenAI-compatible chat completions).

Configuration (environment variables, or a `.env` file in mp-mars/ - see
.env.example; it is loaded by mpmars/__init__.py):

  GROQ_API_KEY        required - create one at https://console.groq.com/keys
  GROQ_MODEL          default "openai/gpt-oss-120b"
  GROQ_BASE_URL       default "https://api.groq.com/openai/v1"
  MPMARS_LLM_TIMEOUT  per-request timeout in seconds (default 120)
  MPMARS_LLM_MAX_RETRIES  retries on rate-limit / 5xx errors (default 5)

The public interface (complete, complete_json, is_available,
LLMUnavailableError, LLMOutputError) is unchanged from the old Ollama client,
so no node had to change.

Note: chargesheet text, facts and party names ARE sent to Groq's servers now.
Use synthetic or anonymised chargesheets unless you are cleared to send real
case data to a third-party API.
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

GROQ_BASE_URL = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
DEFAULT_TIMEOUT = int(os.environ.get("MPMARS_LLM_TIMEOUT", "120"))
MAX_RETRIES = int(os.environ.get("MPMARS_LLM_MAX_RETRIES", "5"))
MAX_TOKENS = int(os.environ.get("MPMARS_LLM_MAX_TOKENS", "8192"))
# gpt-oss models "think" before answering and the thinking counts against
# max_tokens and the rate limit; low effort is plenty for extraction/drafting
REASONING_EFFORT = os.environ.get("MPMARS_REASONING_EFFORT", "low")

# kept so older imports (api/main.py, eval scripts) don't break
MODEL = GROQ_MODEL


class LLMUnavailableError(RuntimeError):
    pass


class LLMOutputError(RuntimeError):
    """Raised when the model's output could not be parsed as required (e.g. JSON)."""


def _api_key() -> str:
    # read at call time so a key added to the environment after import still works
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise LLMUnavailableError(
            "GROQ_API_KEY is not set. Create a key at https://console.groq.com/keys and put "
            "GROQ_API_KEY=... in mp-mars/.env (see .env.example), then restart uvicorn."
        )
    return key


def _retry_delay(resp: requests.Response | None, attempt: int) -> float:
    if resp is not None:
        retry_after = resp.headers.get("retry-after")
        if retry_after:
            try:
                return min(float(retry_after), 60.0)
            except ValueError:
                pass
    return min(2 ** attempt, 30)


def _chat(messages: list[dict], *, json_mode: bool, temperature: float,
          model: str | None, timeout: int) -> str:
    payload = {
        "model": model or GROQ_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": MAX_TOKENS,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if payload["model"].startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = REASONING_EFFORT
    headers = {"Authorization": f"Bearer {_api_key()}", "Content-Type": "application/json"}

    last_error = ""
    for attempt in range(MAX_RETRIES + 1):
        resp = None
        try:
            resp = requests.post(f"{GROQ_BASE_URL}/chat/completions", json=payload,
                                 headers=headers, timeout=timeout)
        except requests.exceptions.RequestException as exc:
            last_error = f"network error: {exc}"
        else:
            if resp.status_code == 200:
                data = resp.json()
                return (data["choices"][0]["message"].get("content") or "").strip()
            if resp.status_code in (401, 403):
                raise LLMUnavailableError(
                    f"Groq rejected the API key ({resp.status_code}). Check GROQ_API_KEY in mp-mars/.env.")
            if resp.status_code == 404:
                available = list_models()
                raise LLMUnavailableError(
                    f"Groq returned 404 for model '{payload['model']}': {resp.text[:300]} "
                    f"Models your key can use: {', '.join(available) if available else '(could not list)'}. "
                    f"Set GROQ_MODEL in mp-mars/.env to one of them.")
            if resp.status_code == 400 and json_mode and "json_validate_failed" in resp.text:
                # model produced invalid JSON in JSON mode - let complete_json retry with a reminder
                raise LLMOutputError(f"Groq JSON validation failed: {resp.text[:300]}")
            if resp.status_code not in (408, 429) and resp.status_code < 500:
                raise LLMUnavailableError(f"Groq API error {resp.status_code}: {resp.text[:500]}")
            last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
        if attempt < MAX_RETRIES:
            time.sleep(_retry_delay(resp, attempt))
    raise LLMUnavailableError(f"Groq API unavailable after {MAX_RETRIES + 1} attempts ({last_error}).")


def complete(prompt: str, *, json_mode: bool = False, temperature: float = 0.0,
             model: str | None = None, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Single-turn completion. Returns the raw text response."""
    messages = []
    if json_mode:
        # Groq's JSON mode requires the word "JSON" in the messages
        messages.append({"role": "system",
                         "content": "Reply with a single valid JSON object only. No prose, no markdown fences."})
    messages.append({"role": "user", "content": prompt})
    return _chat(messages, json_mode=json_mode, temperature=temperature, model=model, timeout=timeout)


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
    """Completion that must return a JSON object. Retries with a stricter
    reminder if an attempt does not parse."""
    last_err: Exception | None = None
    attempt_prompt = prompt
    for _ in range(retries + 1):
        try:
            raw = complete(attempt_prompt, json_mode=True, temperature=temperature,
                           model=model, timeout=timeout)
            parsed = json.loads(_extract_json_text(raw))
            if isinstance(parsed, dict):
                return parsed
            last_err = LLMOutputError(f"expected a JSON object, got {type(parsed).__name__}")
        except (json.JSONDecodeError, LLMOutputError) as exc:
            last_err = exc
        attempt_prompt = (
            prompt
            + "\n\nYour previous reply could not be parsed as a JSON object. "
              "Return ONLY a single valid JSON object, no prose, no markdown fences."
        )
    raise LLMOutputError(f"Model did not return valid JSON after {retries + 1} attempts: {last_err}")


def list_models() -> list[str]:
    """Chat model ids this API key can use (empty list if they can't be fetched)."""
    try:
        resp = requests.get(f"{GROQ_BASE_URL}/models",
                            headers={"Authorization": f"Bearer {_api_key()}"}, timeout=10)
        resp.raise_for_status()
        ids = [m.get("id", "") for m in resp.json().get("data", []) if m.get("active", True)]
        return sorted(i for i in ids if i and not any(x in i for x in ("whisper", "tts", "guard")))
    except Exception:
        return []


def is_available() -> bool:
    """True if a key is configured and Groq answers the models endpoint."""
    try:
        key = _api_key()
        resp = requests.get(f"{GROQ_BASE_URL}/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
        return resp.status_code == 200
    except (LLMUnavailableError, requests.exceptions.RequestException):
        return False
