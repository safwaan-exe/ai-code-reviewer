"""
Ollama LLM client with retry logic, JSON reliability, and graceful 500 recovery.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, Optional

import requests

from config import config
from logger import get_logger

logger = get_logger(__name__)


class OllamaClient:
    """HTTP client for Ollama local LLM server."""

    def __init__(self):
        self.base_url = config.ollama.base_url
        self.model = config.ollama.model
        self.timeout = config.ollama.timeout
        self.max_retries = config.ollama.max_retries
        self.retry_delay = config.ollama.retry_delay
        logger.info("OllamaClient ready — model: %s @ %s", self.model, self.base_url)

    def generate(self, prompt: str, system: str = "") -> str:
        """Generate a plain-text response from the LLM."""
        prompt = prompt[:6000]
        if system:
            system = system[:2000]

        payload: Dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {
                "num_predict": 1024,
                "temperature": 0.1,
            },
        }
        if system:
            payload["system"] = system

        for attempt in range(1, self.max_retries + 1):
            try:
                logger.debug("Ollama generate attempt %d/%d", attempt, self.max_retries)
                resp = requests.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                    timeout=self.timeout,
                )

                if resp.status_code == 500:
                    logger.warning(
                        "Ollama 500 error (attempt %d/%d) — retrying in %ds...",
                        attempt, self.max_retries, self.retry_delay * attempt * 2,
                    )
                    if attempt < self.max_retries:
                        time.sleep(self.retry_delay * attempt * 2)
                        continue
                    else:
                        logger.error("Ollama kept returning 500 — skipping this file.")
                        return ""

                resp.raise_for_status()
                data = resp.json()
                return data.get("response", "")

            except requests.RequestException as exc:
                logger.warning("Ollama request failed (attempt %d): %s", attempt, exc)
                if attempt < self.max_retries:
                    time.sleep(self.retry_delay * attempt)
                else:
                    logger.error("Ollama failed after %d attempts — skipping file.", self.max_retries)
                    return ""

        return ""

    def generate_json(self, prompt: str, system: str = "") -> Dict[str, Any]:
        """
        Generate a response that MUST be valid JSON.
        Retries if the model returns invalid JSON.
        """
        json_system = (system + "\n" if system else "") + (
            "IMPORTANT: You MUST respond with ONLY valid JSON. "
            "No explanations, no markdown, no code fences. Raw JSON only."
        )

        for attempt in range(1, self.max_retries + 1):
            raw = self.generate(prompt, system=json_system)

            if not raw:
                logger.warning("Empty response from Ollama (attempt %d) — skipping.", attempt)
                return {"issues": []}

            parsed = self._try_parse_json(raw)
            if parsed is not None:
                return parsed

            logger.warning(
                "Invalid JSON from LLM (attempt %d/%d). Raw:\n%s",
                attempt, self.max_retries, raw[:300],
            )
            if attempt < self.max_retries:
                prompt = (
                    prompt
                    + "\n\nPREVIOUS RESPONSE WAS NOT VALID JSON. "
                    "Return ONLY a valid JSON object."
                )
                time.sleep(self.retry_delay)

        logger.error("LLM failed to return valid JSON after %d attempts.", self.max_retries)
        return {"issues": []}

    def health_check(self) -> bool:
        """Return True if Ollama is reachable."""
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=5)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    @staticmethod
    def _try_parse_json(text: str) -> Optional[Dict[str, Any]]:
        """Try several strategies to extract valid JSON from LLM output."""
        # 1) Direct parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 2) Strip markdown code fences
        cleaned = re.sub(r"```(?:json)?|```", "", text).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # 3) Extract first {...} block
        m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if m:
            try:
                return json.loads(m.group())
            except json.JSONDecodeError:
                pass

        # 4) Fix common issues: trailing commas, single quotes
        fixed = re.sub(r",\s*([}\]])", r"\1", cleaned)
        fixed = fixed.replace("'", '"')
        try:
            return json.loads(fixed)
        except json.JSONDecodeError:
            pass

        return {"issues": []}