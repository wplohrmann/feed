"""Thin httpx wrapper over Ollama's HTTP API (`/api/chat`)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def strip_reasoning(text: str) -> str:
    """Remove `<think>...</think>` blocks emitted by reasoning models (e.g.
    deepseek-r1). Multiple blocks and unclosed blocks both handled.
    """
    # Remove closed think blocks.
    stripped = _THINK_BLOCK_RE.sub("", text)
    # If a <think> opened but never closed (rare), drop everything before the
    # first </think>; otherwise drop everything up to the last <think>.
    if "<think>" in stripped.lower():
        idx_close = stripped.lower().rfind("</think>")
        if idx_close >= 0:
            stripped = stripped[idx_close + len("</think>") :]
        else:
            idx_open = stripped.lower().rfind("<think>")
            stripped = stripped[:idx_open]
    return stripped.strip()


@dataclass
class OllamaResponse:
    content: str
    model: str


class OllamaClient:
    def __init__(self, host: str, model: str, timeout: float = 120.0):
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout

    def chat_json(
        self,
        system: str,
        user: str,
        *,
        model: str | None = None,
        temperature: float = 0.2,
    ) -> OllamaResponse:
        """Send a chat request asking for JSON output.

        Returns the raw model content; caller is responsible for stripping
        any reasoning preamble and parsing JSON.
        """
        payload = {
            "model": model or self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        url = f"{self.host}/api/chat"
        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            data = r.json()
        content = data.get("message", {}).get("content", "")
        return OllamaResponse(content=content, model=payload["model"])
