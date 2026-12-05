"""Smoke test for the AI Jukebox backend (Area 1).

Part A — service probes: the smallest real request each class service's docs
allow, using the app's own clients (config-driven). Prints PASS/FAIL with
latency. Never prints credentials, headers, or response bodies — only byte
counts and statuses.

Part B — app checks (requires the server running):
  - service status, library endpoint, validation and 404 envelopes
  - the full retry flow with a fake failing job (needs ENABLE_TEST_HOOKS=1)

Part C — AI DJ (Area 4, requires the server running):
  - voice lifecycle (1-60s upload guard, mode state, reset)
  - failure injection + recovery (needs ENABLE_TEST_HOOKS=1)
  - script endpoint: cold generation, word cap, song-specificity, caching,
    audio serving; deletion rules. Clip checks need at least one song in the
    library (the shipped samples — see issue #4).

Usage:
    .venv/bin/python scripts/smoke_test.py            # parts A + B
    .venv/bin/python scripts/smoke_test.py --services # part A only
    JUKEBOX_URL=http://host:port .venv/bin/python scripts/smoke_test.py
"""
from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import time
import wave

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings  # noqa: E402  (validates env config)
from services import (AceStepClient, AppError, ChatterboxClient,  # noqa: E402
                      FluxClient, QwenClient)

BASE = os.environ.get("JUKEBOX_URL", f"http://{settings.host}:{settings.port}")
POLL_INTERVAL = 2.5
FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


def timed(label: str, fn):
    started = time.monotonic()
    try:
        result = fn()
        check(label, True, f"{time.monotonic() - started:.1f}s")
        return result
    except AppError as exc:
        check(label, False, f"{time.monotonic() - started:.1f}s — {exc.user_message}")
    except Exception as exc:  # noqa: BLE001
        check(label, False, f"{time.monotonic() - started:.1f}s — {type(exc).__name__}")
    return None


# ---------------------------------------------------------------------------
# Part A: smallest real requests per class service
# ---------------------------------------------------------------------------

def probe_services() -> None:
    print("# Part A — service probes (smallest real requests)\n")

    qwen = QwenClient()
    flux = FluxClient()
    acestep = AceStepClient()
    chatterbox = ChatterboxClient()

    text = timed("Qwen (9001) chat", lambda: qwen.chat(
        "Reply with exactly one word.", "Say OK.", max_tokens=10, temperature=0))
    check("Qwen returned non-empty text", bool(text and text.strip()), repr(text)[:40])
    print()

    image = timed("FLUX (9006) image (512x512)", lambda: flux.generate(
        "A tiny flat solid-color abstract square.", size="512x512"))
    check("FLUX returned image bytes", image is not None and len(image) > 1000,
          f"{len(image or b'')} bytes")
    print()

    # Music is the slow one (shared class GPU; 10s is the documented minimum).
    def music_probe():
        task_id = acestep.release_task(
            "A short calm ambient pad, no vocals.", duration=10,
            seed=12345, audio_format="mp3")
        return acestep.wait_for_audio(task_id)

    audio = timed("ACE-Step (9007) song (10s)", music_probe)
    check("ACE-Step returned audio bytes", audio is not None and len(audio) > 1000,
          f"{len(audio or b'')} bytes")
    print()

    speech = timed("Chatterbox (9008) speech", lambda: chatterbox.speak(
        "Hello from the AI jukebox smoke test."))
    check("Chatterbox returned audio bytes", speech is not None and len(speech) > 500,
          f"{len(speech or b'')} bytes")
    print()


# ---------------------------------------------------------------------------
# Part B: app-level checks (server must be running)
# ---------------------------------------------------------------------------

def poll_job(job_id: str, timeout: int = 60) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = requests.get(f"{BASE}/api/jobs/{job_id}", timeout=15)
            job = resp.json()
        except (requests.RequestException, ValueError):
            time.sleep(POLL_INTERVAL)
            continue
        if job.get("status") in ("succeeded", "failed"):
            return job
        time.sleep(POLL_INTERVAL)
    return None


def check_app() -> None:
    print(f"# Part B — app checks against {BASE}\n")

    try:
        resp = requests.get(f"{BASE}/api/services/status", timeout=20)
    except requests.RequestException as exc:
        check("server is up", False, str(exc))
        return
    check("services/status endpoint", resp.status_code == 200)
    services = resp.json().get("services", {})
    check("all four class services reachable",
          all(v.get("ok") for v in services.values()),
          str({k: v.get("ok") for k, v in services.items()}))

    resp = requests.get(f"{BASE}/api/library", timeout=15)
    check("library endpoint", resp.status_code == 200)
    songs = resp.json().get("songs", [])
    check("library returns song records",
          all("id" in s and "audio_url" in s and "duration_s" in s for s in songs),
          f"{len(songs)} song(s)")

    resp = requests.post(f"{BASE}/api/songs",
                         json={"style": "jazz", "mood": "", "duration_s": 15}, timeout=15)
    err = resp.json().get("error", {})
    check("missing mood rejected with 400 + envelope",
          resp.status_code == 400 and err.get("code") == "validation_error"
          and bool(err.get("user_message")))

    resp = requests.get(f"{BASE}/api/jobs/does-not-exist", timeout=10)
    check("unknown job returns 404 + envelope",
          resp.status_code == 404 and resp.json().get("error", {}).get("code") == "not_found")

    # Retry flow with the fake failing job (fails on attempt 1, succeeds on retry).
    print("\n# Retry flow (fake failing job, ENABLE_TEST_HOOKS=1)")
    resp = requests.post(f"{BASE}/api/test/jobs/failing", timeout=15)
    if resp.status_code == 404:
        check("fake failing job available", False,
              "test hooks disabled — restart the server with ENABLE_TEST_HOOKS=1")
        return
    check("fake failing job created", resp.status_code == 202)
    job_id = resp.json().get("job_id")
    job = poll_job(job_id, timeout=30)
    check("job failed with retryable error",
          bool(job and job["status"] == "failed"
               and (job.get("error") or {}).get("retryable") is True
               and bool((job.get("error") or {}).get("user_message"))),
          repr((job or {}).get("error"))[:80])

    resp = requests.post(f"{BASE}/api/jobs/{job_id}/retry", timeout=15)
    check("retry accepted", resp.status_code == 202 and resp.json().get("status") == "queued")
    job2 = poll_job(job_id, timeout=30)
    check("retried job succeeded", bool(job2 and job2["status"] == "succeeded"),
          f"attempts={((job2 or {}).get('attempts'))}")

    # Retry must be refused while a job is not failed.
    resp = requests.post(f"{BASE}/api/jobs/{job_id}/retry", timeout=15)
    check("retry on succeeded job refused (409)",
          resp.status_code == 409 and resp.json().get("error", {}).get("code") == "not_retryable")


# ---------------------------------------------------------------------------
# Part C: AI DJ checks (Area 4)
# ---------------------------------------------------------------------------

def _make_wav(seconds: float, path: str, rate: int = 8000, freq: float = 220.0) -> str:
    """Minimal valid PCM WAV (no real speech needed for upload-validation)."""
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(int(rate * seconds)):
            frames += struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / rate)))
        w.writeframes(bytes(frames))
    return path


def check_dj() -> None:
    print("\n# Part C — AI DJ (Area 4)")

    # --- voice lifecycle ---------------------------------------------------
    tmp = tempfile.gettempdir()
    ref2 = _make_wav(2.0, os.path.join(tmp, "dj_ref_2s.wav"))
    ref60 = _make_wav(61.0, os.path.join(tmp, "dj_ref_61s.wav"))
    bad_txt = os.path.join(tmp, "dj_ref_bad.txt")
    with open(bad_txt, "w") as fh:
        fh.write("this is not audio")

    resp = requests.get(f"{BASE}/api/dj/voice", timeout=10)
    check("voice: state endpoint answers",
          resp.status_code == 200 and resp.json().get("mode") in ("default", "custom"))

    with open(ref2, "rb") as fh:
        resp = requests.post(f"{BASE}/api/dj/voice",
                             files={"file": ("ref.wav", fh, "audio/wav")}, timeout=30)
    check("voice: 2s wav accepted", resp.status_code == 200, resp.text[:80])
    resp = requests.get(f"{BASE}/api/dj/voice", timeout=10)
    check("voice: mode == custom after upload", resp.json().get("mode") == "custom")

    with open(ref60, "rb") as fh:
        resp = requests.post(f"{BASE}/api/dj/voice",
                             files={"file": ("long.wav", fh, "audio/wav")}, timeout=30)
    err = resp.json().get("error", {})
    check("voice: 61s wav rejected (400 + envelope)",
          resp.status_code == 400 and err.get("code") == "validation_error"
          and "60" in err.get("user_message", ""))

    with open(bad_txt, "rb") as fh:
        resp = requests.post(f"{BASE}/api/dj/voice",
                             files={"file": ("bad.txt", fh, "text/plain")}, timeout=30)
    check("voice: non-audio extension rejected (400)",
          resp.status_code == 400 and resp.json().get("error", {}).get("code") == "validation_error")

    resp = requests.post(f"{BASE}/api/dj/voice/reset", timeout=10)
    check("voice: reset to default", resp.status_code == 200)
    resp = requests.get(f"{BASE}/api/dj/voice", timeout=10)
    check("voice: mode == default after reset", resp.json().get("mode") == "default")

    # --- failure injection (needs ENABLE_TEST_HOOKS=1) ----------------------
    resp = requests.post(f"{BASE}/api/test/dj/failing", timeout=10)
    if resp.status_code == 404:
        check("dj failure hook available", False,
              "test hooks disabled — restart the server with ENABLE_TEST_HOOKS=1")
        return
    check("dj failure hook armed", resp.status_code == 202)

    songs = requests.get(f"{BASE}/api/library", timeout=10).json().get("songs", [])
    if not songs:
        check("dj clip generation", False,
              "library is empty — sample songs are required (issue #4)")
        return
    # Prefer a sample for the checks: deterministic, and sample delete is
    # always refused (400), so the smoke never consumes user-generated songs.
    song = next((s for s in songs if s.get("source") == "sample"), songs[0])

    resp = requests.post(f"{BASE}/api/dj/script", json={"song_id": song["id"]}, timeout=180)
    err = resp.json().get("error", {})
    check("dj: injected failure -> 502 + readable retryable envelope",
          resp.status_code == 502 and err.get("code") == "service_unreachable"
          and err.get("retryable") is True,
          repr(err)[:100])

    resp = requests.post(f"{BASE}/api/dj/script", json={"song_id": song["id"]}, timeout=180)
    body = resp.json()
    check("dj: recovers after failure (200)", resp.status_code == 200, body.get("error") or "")
    script = body.get("script", "")
    check("dj: returns script + url", bool(script) and bool(body.get("url")), f"{len(script)} chars")
    check("dj: stays within the word cap", len(script.split()) <= settings.dj_max_words,
          f"{len(script.split())} words (cap {settings.dj_max_words})")
    check("dj: commentary mentions the song title",
          song["title"].lower() in script.lower(), script[:80])

    resp2 = requests.post(f"{BASE}/api/dj/script", json={"song_id": song["id"]}, timeout=60)
    body2 = resp2.json()
    check("dj: second call cached with identical script",
          resp2.status_code == 200 and body2.get("cached") is True
          and body2.get("script") == script)

    resp = requests.get(f"{BASE}{body['url']}", timeout=15)
    check("dj: clip audio served", resp.status_code == 200 and len(resp.content) > 500,
          f"{len(resp.content)} bytes")

    resp = requests.post(f"{BASE}/api/dj/script", json={"song_id": "does-not-exist"}, timeout=15)
    check("dj: unknown song -> 404 envelope",
          resp.status_code == 404 and resp.json().get("error", {}).get("code") == "not_found")

    # --- deletion rules ------------------------------------------------------
    resp = requests.delete(f"{BASE}/api/songs/{song['id']}", timeout=15)
    if song.get("source") == "sample":
        check("delete: sample protected (400)", resp.status_code == 400, resp.text[:80])
    else:
        check("delete: generated song removed", resp.status_code == 200, resp.text[:80])
    resp = requests.delete(f"{BASE}/api/songs/does-not-exist", timeout=15)
    check("delete: unknown song -> 404",
          resp.status_code == 404 and resp.json().get("error", {}).get("code") == "not_found")


def main() -> None:
    only_services = "--services" in sys.argv
    probe_services()
    if not only_services:
        check_app()
        check_dj()
    print("\n" + ("ALL CHECKS PASSED ✔" if not FAILURES else f"{len(FAILURES)} CHECK(S) FAILED"))
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
