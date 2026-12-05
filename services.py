"""Clients for the four class AI services used by the AI Jukebox.

Each client wraps one class endpoint (see class-endpoints.txt / .env.example):
- Qwen 3.6 (9001):     text generation — lyrics, cover prompts, DJ commentary
- FLUX.2 klein (9006): cover art images (vLLM-Omni /v1/images/generations)
- ACE-Step 1.5 (9007): music generation (async task API: submit, poll, download)
- Chatterbox V3 (9008):DJ speech + voice cloning (FastAPI /v1/audio/speech)

The class API key is read from the environment (default = shared class key)
and is only ever used server-side.
"""
import base64
import json
import os
import time
import urllib.parse

import requests

# The shared class key must come from the environment (.env, exported, or
# CI secret). There is deliberately NO default/fallback value in code —
# see docs/SECURITY_HISTORY_CLEANUP.md for why the old fallback is gone.
CLASS_API_KEY = os.environ.get("CLASS_API_KEY", "")

QWEN_BASE = os.environ.get("QWEN_BASE_URL", "http://dobolyi.com:9001/v1")
FLUX_BASE = os.environ.get("FLUX_BASE_URL", "http://dobolyi.com:9006/v1")
ACE_BASE = os.environ.get("ACESTEP_BASE_URL", "http://dobolyi.com:9007")
TTS_BASE = os.environ.get("TTS_BASE_URL", "http://dobolyi.com:9008")

QWEN_MODEL = "cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit"
FLUX_MODEL = "black-forest-labs/FLUX.2-klein-4B"


class ServiceError(Exception):
    """Raised when a class service fails; message is safe to show the user."""


def _auth_headers(extra=None):
    headers = {"Authorization": f"Bearer {CLASS_API_KEY}"}
    if extra:
        headers.update(extra)
    return headers


def _retryable(fn, attempts=3, base_delay=2.0, label="service"):
    """Call fn() up to `attempts` times. Retries on connection errors and
    server (5xx) errors — the class servers occasionally drop a connection;
    never retries client (4xx) errors, which are permanent."""
    delay = base_delay
    last = None
    for i in range(attempts):
        try:
            resp = fn()
            if resp.status_code >= 500 and i < attempts - 1:
                last = f"HTTP {resp.status_code}: {resp.text[:120]}"
                time.sleep(delay)
                delay *= 2
                continue
            return resp
        except requests.RequestException as exc:
            last = str(exc)
            if i < attempts - 1:
                time.sleep(delay)
                delay *= 2
    raise ServiceError(f"{label} failed after {attempts} attempts: {last}")


class QwenClient:
    """Text generation via Qwen3.6-35B (vLLM, OpenAI-compatible)."""

    def __init__(self, base=QWEN_BASE):
        self.base = base.rstrip("/")

    def chat(self, system, user, max_tokens=2000, temperature=0.8, timeout=240):
        """One chat turn; returns the assistant's text (never None)."""
        payload = {
            "model": QWEN_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            # Qwen3 spends tokens on internal reasoning first; turn it off so
            # the answer shows up in "content" instead of getting truncated.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        # First attempt with thinking disabled; if the server rejects that
        # kwarg (older vLLM), retry plainly with even more token room.
        attempts = [payload.copy(), {k: v for k, v in payload.items() if k != "chat_template_kwargs"}]
        last_err = None
        for body in attempts:
            try:
                resp = requests.post(
                    f"{self.base}/chat/completions", json=body,
                    headers=_auth_headers({"Content-Type": "application/json"}),
                    timeout=timeout,
                )
            except requests.RequestException as exc:
                last_err = f"Qwen unreachable: {exc}"
                continue
            if resp.status_code != 200:
                last_err = f"Qwen HTTP {resp.status_code}: {resp.text[:200]}"
                continue
            try:
                msg = resp.json()["choices"][0]["message"]
            except (ValueError, KeyError, IndexError):
                last_err = "Qwen returned an unreadable response"
                continue
            text = (msg.get("content") or "").strip()
            if text:
                return text
            last_err = "Qwen returned empty content"
        raise ServiceError(f"Qwen failed after retries: {last_err}")

    def healthy(self, timeout=10):
        """Reachability probe: the models list answers even with a bad key."""
        try:
            resp = requests.get(f"{self.base}/models", timeout=timeout)
            return resp.status_code in (200, 401)
        except requests.RequestException:
            return False


class FluxClient:
    """Cover art via FLUX.2 klein (vLLM-Omni /v1/images/generations)."""

    def __init__(self, base=FLUX_BASE):
        self.base = base.rstrip("/")

    def generate(self, prompt, size="1024x1024", timeout=300):
        """Returns PNG bytes of the generated image."""
        payload = {
            "model": FLUX_MODEL,
            "prompt": prompt,
            "size": size,
            "response_format": "b64_json",
        }
        resp = _retryable(
            lambda: requests.post(
                f"{self.base}/images/generations", json=payload,
                headers=_auth_headers({"Content-Type": "application/json"}),
                timeout=timeout,
            ),
            label="FLUX",
        )
        try:
            b64 = resp.json()["data"][0]["b64_json"]
        except (ValueError, KeyError, IndexError) as exc:
            raise ServiceError("FLUX returned an unreadable image payload") from exc
        return base64.b64decode(b64)

    def healthy(self, timeout=10):
        try:
            resp = requests.get(f"{self.base}/models", timeout=timeout)
            return resp.status_code in (200, 401)
        except requests.RequestException:
            return False


class AceStepClient:
    """Music generation via ACE-Step 1.5 XL Turbo (async task API).

    Flow: POST /release_task -> task id; poll POST /query_result with
    task_id_list until status == 1 (ok) or 2 (failed); download the audio
    file at GET /v1/audio?path=<url-encoded path>.
    """

    POLL_INTERVAL = 4.0

    def __init__(self, base=ACE_BASE):
        self.base = base.rstrip("/")

    def release_task(self, prompt, lyrics="", duration=30, audio_format="mp3"):
        payload = {
            "prompt": prompt,
            "lyrics": lyrics,
            "duration": int(duration),
            "audio_format": audio_format,
            "inference_steps": 8,
        }
        resp = _retryable(
            lambda: requests.post(
                f"{self.base}/release_task", json=payload,
                headers=_auth_headers({"Content-Type": "application/json"}),
                timeout=60,
            ),
            label="ACE-Step",
        )
        try:
            task_id = resp.json()["data"]["task_id"]
        except (ValueError, KeyError) as exc:
            raise ServiceError("ACE-Step did not return a task id") from exc
        return task_id

    def wait_for_audio(self, task_id, timeout=900):
        """Poll until the song is ready; returns raw MP3 bytes."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                resp = requests.post(
                    f"{self.base}/query_result", json={"task_id_list": [task_id]},
                    headers=_auth_headers({"Content-Type": "application/json"}),
                    timeout=60,
                )
            except requests.RequestException as exc:
                raise ServiceError(f"ACE-Step unreachable while polling: {exc}") from exc
            if resp.status_code != 200:
                raise ServiceError(f"ACE-Step poll HTTP {resp.status_code}")
            entries = resp.json().get("data") or []
            if not entries:
                time.sleep(self.POLL_INTERVAL)
                continue
            status = entries[0].get("status")
            if status == 2:
                raise ServiceError("ACE-Step failed to compose the song (task failed)")
            if status == 1:
                result_text = entries[0].get("result") or "[]"
                try:
                    result = json.loads(result_text)
                    file_url = result[0]["file"]
                except (ValueError, KeyError, IndexError) as exc:
                    raise ServiceError("ACE-Step returned an unreadable result") from exc
                return self.download(file_url)
            time.sleep(self.POLL_INTERVAL)
        raise ServiceError("ACE-Step timed out composing the song")

    def download(self, file_url, timeout=120):
        """file_url is like '/v1/audio?path=%2Fhome%2F...' — absolute on the host."""
        url = f"{self.base}{file_url}" if file_url.startswith("/") else file_url
        try:
            resp = requests.get(url, headers=_auth_headers(), timeout=timeout)
        except requests.RequestException as exc:
            raise ServiceError(f"ACE-Step audio download failed: {exc}") from exc
        if resp.status_code != 200:
            raise ServiceError(f"ACE-Step audio download HTTP {resp.status_code}")
        return resp.content

    def health(self, timeout=15):
        try:
            resp = requests.get(f"{self.base}/health", timeout=timeout)
            return resp.status_code == 200
        except requests.RequestException:
            return False


class ChatterboxClient:
    """DJ speech via Chatterbox Multilingual V3.

    POST /v1/audio/speech with {model: chatterbox-v3, input, voice, language_id}.
    Voice cloning: base64 reference audio in ref_audio (used with voice="default"),
    or a saved voice id from /v1/voices. Reference audio lives only in memory.
    """

    def __init__(self, base=TTS_BASE):
        self.base = base.rstrip("/")

    def speak(self, text, voice="default", ref_audio_b64=None,
              language_id="en", response_format="mp3", timeout=240):
        payload = {
            "model": "chatterbox-v3",
            "input": text,
            "voice": voice,
            "language_id": language_id,
            "response_format": response_format,
        }
        if ref_audio_b64:
            payload["ref_audio"] = ref_audio_b64
        resp = _retryable(
            lambda: requests.post(
                f"{self.base}/v1/audio/speech", json=payload,
                headers=_auth_headers({"Content-Type": "application/json"}),
                timeout=timeout,
            ),
            label="Chatterbox",
        )
        if not resp.content:
            raise ServiceError("Chatterbox returned an empty audio response")
        return resp.content

    def health(self, timeout=15):
        try:
            resp = requests.get(f"{self.base}/health", timeout=timeout)
            return resp.status_code == 200
        except requests.RequestException:
            return False


# Small shared JSON helpers -------------------------------------------------

def extract_json(text):
    """Pull the first {...} block out of an LLM answer (models sometimes
    wrap JSON in prose or markdown fences)."""
    text = text.strip()
    fence = text.find("```")
    if fence != -1:
        start = text.find("{", fence)
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start:end + 1]
    try:
        return json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise
