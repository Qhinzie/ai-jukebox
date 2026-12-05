"""Client for Qwen 3.6-35B-A3B (port 9001, vLLM, OpenAI-compatible).

Handles the model's thinking output: thinking is disabled via
`chat_template_kwargs.enable_thinking` when the server supports it, and any
stray thinking block (full-width or ASCII tags) is stripped from returned
text as a safety net.
"""
from __future__ import annotations

import re

from config import settings
from services.base import BaseClient
from services.errors import AppError

_THINKING_RE = [
    re.compile(r"＜?thinking＞.*?＜?/thinking＞", re.S),  # Qwen3 full-width tags
    re.compile(r"<thinking>.*?</thinking>", re.S),      # ASCII fallback
]


def strip_thinking(text: str) -> str:
    """Remove any leftover thinking/reasoning block from model output."""
    out = text
    for pattern in _THINKING_RE:
        out = pattern.sub("", out)
    return out.strip()


class QwenClient(BaseClient):
    """Text generation (lyrics, song plans, cover prompts, DJ commentary)."""

    name = "qwen"
    service_label = "the text generation service"
    messages = {
        "timeout": "The text service took too long to respond. Try again.",
        "unreachable": "The text service is unreachable right now. Try again in a moment.",
        "busy": "The text service is busy right now. Try again in a moment.",
        "http_error": "The text service hit a server error. Try again.",
        "bad_request": "The text service rejected the request.",
        "bad_response": "The text service returned an unreadable answer. Try again.",
        "empty_response": "The text service returned an empty answer. Try again.",
    }

    def __init__(self) -> None:
        super().__init__(base_url=settings.qwen_base_url, timeout=settings.qwen_timeout)

    def chat(self, system: str, user: str, max_tokens: int = 2000,
             temperature: float = 0.8) -> str:
        """One chat turn; returns the assistant text with thinking stripped.

        Attempt 1 disables thinking (Qwen3 spends tokens on internal reasoning
        otherwise). If the server rejects that keyword (older vLLM), attempt 2
        retries with a plain payload.
        """
        payload = {
            "model": settings.qwen_model_id,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        plain = {k: v for k, v in payload.items() if k != "chat_template_kwargs"}

        last_error: AppError | None = None
        for body in (payload, plain):
            try:
                resp = self._request(
                    "POST", "/chat/completions", json_body=body,
                    headers={"Content-Type": "application/json"},
                )
            except AppError as exc:
                last_error = exc
                continue
            data = self._json_dict(resp, "text response")
            try:
                message = data["choices"][0]["message"]
            except (KeyError, IndexError, TypeError) as exc:
                last_error = self._error(
                    "invalid_response", "bad_response", retryable=False,
                    detail="chat response missing choices[0].message",
                )
                continue
            text = strip_thinking((message.get("content") or "").strip())
            if text:
                return text
            last_error = self._error(
                "empty_response", "empty_response", retryable=False,
                detail="chat response had empty content",
            )
        raise last_error if last_error is not None else AppError(
            "service_error", self._msg("http_error"), retryable=True)

    def healthy(self) -> bool:
        """Reachability probe: /models answers even with a bad key."""
        return self._reachable("/models")
