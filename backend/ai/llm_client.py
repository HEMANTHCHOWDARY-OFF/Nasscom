"""Pluggable LLM inference client for Groq (Llama 3.3 70B) and Google Gemini."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import requests

from config import Config

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", flags=re.IGNORECASE)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Safely extract and parse a JSON object from an LLM text response."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("LLM returned an empty response.")

    # Direct parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Markdown code fence parse
    fence_match = _FENCE_RE.search(text)
    if fence_match:
        try:
            parsed = json.loads(fence_match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    # Outermost {...} span parse
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("Could not parse a valid JSON object from the LLM response.")


class LLMClient:
    """Unified JSON-mode inference client with provider fallback and retries."""

    def __init__(self, config: Config) -> None:
        self.config = config

    def _provider_order(self) -> list[str]:
        setting = self.config.llm_provider_setting.lower()
        order: list[str] = []
        if setting == "groq":
            if self.config.groq_api_key:
                order.append("groq")
        elif setting == "gemini":
            if self.config.gemini_api_key:
                order.append("gemini")
        else:
            if self.config.groq_api_key:
                order.append("groq")
            if self.config.gemini_api_key:
                order.append("gemini")
        return order

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
    ) -> tuple[dict[str, Any] | None, str, str, str | None]:
        """Try configured LLM provider(s) and return (data, provider, model, error)."""
        temp = self.config.llm_temperature if temperature is None else temperature
        providers = self._provider_order()
        if not providers:
            return None, "extractive", "extractive-fallback", None

        last_error: str | None = None
        for provider in providers:
            for attempt in range(2):
                try:
                    if provider == "groq":
                        raw = self._call_groq(system_prompt, user_prompt, temp)
                        parsed = extract_json_object(raw)
                        return parsed, "groq", self.config.groq_model, None
                    if provider == "gemini":
                        raw = self._call_gemini(system_prompt, user_prompt, temp)
                        parsed = extract_json_object(raw)
                        return parsed, "gemini", self.config.gemini_model, None
                except requests.HTTPError as exc:
                    status = exc.response.status_code if exc.response is not None else 0
                    last_error = f"{provider} HTTP {status}: {exc}"
                    logger.warning("LLM call error (%s attempt %d): %s", provider, attempt + 1, last_error)
                    if status in {429, 500, 502, 503, 504} and attempt == 0:
                        time.sleep(0.9)
                        continue
                    break
                except Exception as exc:
                    last_error = f"{provider}: {exc}"
                    logger.warning("LLM call error (%s attempt %d): %s", provider, attempt + 1, last_error)
                    if attempt == 0:
                        continue
                    break

        return None, "extractive", "extractive-fallback", last_error

    def _call_groq(self, system_prompt: str, user_prompt: str, temperature: float) -> str:
        url = f"{self.config.groq_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.groq_api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.config.groq_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=self.config.llm_timeout_seconds,
        )
        # Retry once without strict response_format if unsupported
        if resp.status_code == 400 and "response_format" in resp.text.lower():
            payload.pop("response_format", None)
            resp = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=self.config.llm_timeout_seconds,
            )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    def _call_gemini(self, system_prompt: str, user_prompt: str, temperature: float) -> str:
        model = self.config.gemini_model
        url = f"{self.config.gemini_base_url}/models/{model}:generateContent?key={self.config.gemini_api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }
        resp = requests.post(
            url,
            json=payload,
            timeout=self.config.llm_timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ValueError("Gemini returned no candidates.")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts)
        if not text:
            raise ValueError("Gemini candidate contained no text.")
        return text
