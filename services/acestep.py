"""Client for ACE-Step 1.5 XL Turbo (port 9007, async task API).

Flow (per the official ACE-Step API doc): submit via POST /release_task,
poll POST /query_result until status 1 (succeeded) or 2 (failed), then
download the audio file at GET /v1/audio?path=<url-encoded path>.
"""
from __future__ import annotations

import json
import time

from config import redact, settings
from services.base import BaseClient
from services.errors import AppError

POLL_INTERVAL = 4.0  # seconds between status polls


class AceStepClient(BaseClient):
    """Music generation (submit -> poll -> download)."""

    name = "acestep"
    service_label = "the music service"
    messages = {
        "timeout": "The music service took too long to respond. Try again.",
        "compose_timeout": "The music service took too long to compose the song. Try again or choose a shorter duration.",
        "unreachable": "The music service is unreachable right now. Try again in a moment.",
        "busy": "The music service is busy right now. Try again in a moment.",
        "http_error": "The music service hit a server error. Try again.",
        "bad_request": "The music service rejected the song request. Try different settings.",
        "bad_response": "The music service returned an unreadable answer. Try again.",
        "task_failed": "The music service could not finish this song. Try again (you can keep the same settings).",
    }

    def __init__(self) -> None:
        super().__init__(base_url=settings.acestep_base_url,
                         timeout=settings.acestep_release_timeout)

    def release_task(self, prompt: str, lyrics: str = "", duration: int = 30,
                     seed: int | None = None, audio_format: str = "mp3",
                     inference_steps: int = 8) -> str:
        """Submit a generation task; returns the task id.

        Seed semantics (per the ACE-Step doc): a seed only takes effect with
        use_random_seed=false.
        """
        payload: dict = {
            "prompt": prompt,
            "lyrics": lyrics,
            "audio_duration": int(duration),
            "audio_format": audio_format,
            "inference_steps": inference_steps,
        }
        if seed is not None:
            payload["use_random_seed"] = False
            payload["seed"] = int(seed)
        resp = self._request(
            "POST", "/release_task", json_body=payload,
            headers={"Content-Type": "application/json"},
        )
        data = self._json_dict(resp, "music task response")
        try:
            task_id = data["data"]["task_id"]
        except (KeyError, TypeError) as exc:
            raise self._error(
                "invalid_response", "bad_response", retryable=False,
                detail="release_task response missing data.task_id",
            ) from exc
        return task_id

    def wait_for_audio(self, task_id: str, timeout: float | None = None) -> bytes:
        """Poll until the song is ready; returns the raw audio bytes."""
        deadline = time.monotonic() + (timeout or settings.acestep_poll_timeout)
        while True:
            if time.monotonic() >= deadline:
                raise self._error(
                    "service_timeout", "compose_timeout", retryable=True,
                    detail=f"task {task_id[:8]} not finished after "
                           f"{timeout or settings.acestep_poll_timeout}s",
                )
            try:
                resp = self._request(
                    "POST", "/query_result",
                    json_body={"task_id_list": [task_id]},
                    headers={"Content-Type": "application/json"},
                )
            except AppError:
                raise  # _request already applied the retry policy
            data = self._json_dict(resp, "music task status")
            entries = data.get("data") or []
            if not entries:
                time.sleep(POLL_INTERVAL)
                continue
            entry = entries[0]
            status = entry.get("status")
            if status == 2:
                raise self._error(
                    "task_failed", "task_failed", retryable=True,
                    detail="task " + task_id[:8] + " failed: "
                           + redact(json.dumps(entry)[:300]),
                )
            if status == 1:
                try:
                    result = json.loads(entry.get("result") or "[]")
                    file_url = result[0]["file"]
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    raise self._error(
                        "invalid_response", "bad_response", retryable=False,
                        detail="task result could not be parsed",
                    ) from exc
                return self.download(file_url)
            time.sleep(POLL_INTERVAL)

    def download(self, file_url: str, timeout: float | None = None) -> bytes:
        """Download the finished audio file (url like /v1/audio?path=...)."""
        path = file_url if file_url.startswith("/") else "/" + file_url
        resp = self._request("GET", path, timeout=timeout or settings.acestep_download_timeout)
        if not resp.content:
            raise self._error(
                "empty_response", "bad_response", retryable=False,
                detail="audio download returned empty content",
            )
        return resp.content

    def healthy(self) -> bool:
        return self._reachable("/health")
