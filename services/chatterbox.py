"""Client for Chatterbox Multilingual V3 (port 9008, FastAPI wrapper with an
OpenAI-compatible speech endpoint). Used for DJ voice clips and voice
cloning.
"""
from __future__ import annotations

from config import settings
from services.base import BaseClient
from services.errors import AppError


class ChatterboxClient(BaseClient):
    """Speech synthesis via POST /v1/audio/speech."""

    name = "chatterbox"
    service_label = "the speech service"
    messages = {
        "timeout": "The speech service took too long to respond. Try again.",
        "unreachable": "The speech service is unreachable right now. Try again in a moment.",
        "busy": "The speech service is busy right now. Try again in a moment.",
        "http_error": "The speech service hit a server error. Try again.",
        "bad_request": "The speech service rejected the request.",
        "bad_response": "The speech service returned an unreadable answer. Try again.",
        "empty_response": "The speech service returned an empty audio clip. Try again.",
    }

    def __init__(self) -> None:
        super().__init__(base_url=settings.tts_base_url, timeout=settings.chatterbox_timeout)

    def speak(self, text: str, voice: str = "default",
              ref_audio_b64: str | None = None, language_id: str = "en",
              response_format: str = "mp3") -> bytes:
        """Synthesize speech; returns raw audio bytes.

        Voice cloning: pass base64 reference audio in ref_audio (kept in
        server memory only — never written to disk).
        """
        payload: dict = {
            "model": settings.tts_model_id,
            "input": text,
            "voice": voice,
            "language_id": language_id,
            "response_format": response_format,
        }
        if ref_audio_b64:
            payload["ref_audio"] = ref_audio_b64
        resp = self._request(
            "POST", "/v1/audio/speech", json_body=payload,
            headers={"Content-Type": "application/json"},
        )
        if not resp.content:
            raise self._error(
                "empty_response", "empty_response", retryable=False,
                detail="speech response had empty audio",
            )
        return resp.content

    def healthy(self) -> bool:
        return self._reachable("/health")
