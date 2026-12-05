"""Client for FLUX.2 klein 4B (port 9006, vLLM-Omni, OpenAI-compatible
images API). Used for cover art.
"""
from __future__ import annotations

import base64

from config import settings
from services.base import BaseClient
from services.errors import AppError


class FluxClient(BaseClient):
    """Cover-art generation via /v1/images/generations."""

    name = "flux"
    service_label = "the cover art service"
    messages = {
        "timeout": "The cover art service took too long to respond. Try again.",
        "unreachable": "The cover art service is unreachable right now. Try again in a moment.",
        "busy": "The cover art service is busy right now. Try again in a moment.",
        "http_error": "The cover art service hit a server error. Try again.",
        "bad_request": "The cover art service rejected the image request.",
        "bad_response": "The cover art service returned an unreadable image. Try again.",
    }

    def __init__(self) -> None:
        super().__init__(base_url=settings.flux_base_url, timeout=settings.flux_timeout)

    def generate(self, prompt: str, size: str = "1024x1024",
                 seed: int | None = None) -> bytes:
        """Generate one image; returns raw PNG bytes. A fixed seed makes the
        image reproducible (verified: same prompt + seed -> identical bytes)."""
        body = {
            "model": settings.flux_model_id,
            "prompt": prompt,
            "size": size,
            "response_format": "b64_json",
        }
        if seed is not None:
            body["seed"] = int(seed)
        resp = self._request(
            "POST", "/images/generations", json_body=body,
            headers={"Content-Type": "application/json"},
        )
        data = self._json_dict(resp, "image response")
        try:
            b64 = data["data"][0]["b64_json"]
        except (KeyError, IndexError, TypeError) as exc:
            raise self._error(
                "invalid_response", "bad_response", retryable=False,
                detail="image response missing data[0].b64_json",
            ) from exc
        try:
            image = base64.b64decode(b64)
        except (ValueError, TypeError) as exc:
            raise self._error(
                "invalid_response", "bad_response", retryable=False,
                detail="image b64 payload did not decode",
            ) from exc
        if not image:
            raise self._error(
                "empty_response", "bad_response", retryable=False,
                detail="decoded image was empty",
            )
        return image

    def healthy(self) -> bool:
        return self._reachable("/models")
