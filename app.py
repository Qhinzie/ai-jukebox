"""AI Jukebox — Flask server: backend + integration (Area 1).

Serves:
  - pages:            / (single-page shell, templates/index.html)
  - contract API:     /api/health, /api/services/status, /api/library,
                      POST /api/songs, GET /api/jobs/<id>,
                      POST /api/jobs/<id>/retry
  - media mounts:     /media/<path>   (runtime files, gitignored)
                      /samples/<path> (curated sample files)
  - legacy aliases:   /api/songs/<id>/audio, /api/songs/<id>/cover
  - interim DJ routes under /api/dj/*  (OWNER: Area 4)
  - cover art:        POST /api/songs/<id>/cover/regenerate (Area 3)

The browser never receives credentials and never calls class endpoints
directly — everything goes through this server.
"""
from __future__ import annotations

import base64
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory
from mutagen import File as MutagenFile
from werkzeug.utils import secure_filename

import cover_service
from config import settings
from jobs import JobManager, JobNotRetryable
from library import Library, RUNTIME_DIR, SAMPLES_DIR
from logging_conf import get_logger, setup_logging
from pipeline import run_fake_failing_job, run_song_job
from services import AceStepClient, AppError, ChatterboxClient, FluxClient, QwenClient

setup_logging()
logger = get_logger("app")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024  # 30 MB voice upload cap
# Re-read templates on every render (dev-friendly: multiple areas edit the UI
# without restarting the server; negligible cost at this scale).
app.config["TEMPLATES_AUTO_RELOAD"] = True

# --- Services & state ---------------------------------------------------------
qwen = QwenClient()
flux = FluxClient()
acestep = AceStepClient()
chatterbox = ChatterboxClient()
library = Library()
cover_service.init(library, flux)

# Server-side only: uploaded DJ voice reference (base64), never written to disk.
_DJ_REF_AUDIO: dict[str, str | None] = {"b64": None}
_DJ_REF_AUDIO_LOCK = threading.Lock()

# Test-hook state: how many DJ generations to force-fail (ENABLE_TEST_HOOKS=1).
_DJ_FAIL_NEXT: dict[str, int] = {"armed": 0}
_DJ_FAIL_NEXT_LOCK = threading.Lock()

# Per-song generation locks: concurrent requests for the same clip must never
# double-generate (the class services are shared across the whole course).
_DJ_CLIP_LOCKS: dict[str, threading.Lock] = {}
_DJ_CLIP_LOCKS_GUARD = threading.Lock()


def _dj_clip_lock(song_id: str) -> threading.Lock:
    with _DJ_CLIP_LOCKS_GUARD:
        lock = _DJ_CLIP_LOCKS.get(song_id)
        if lock is None:
            lock = threading.Lock()
            _DJ_CLIP_LOCKS[song_id] = lock
        return lock

jobs = JobManager({"song": lambda job: run_song_job(job, qwen, acestep, library)})
if settings.enable_test_hooks:
    jobs.register("fake", run_fake_failing_job)
    logger.info("test hooks enabled (ENABLE_TEST_HOOKS=1)")

SERVICE_STATUS = {
    "qwen": {"name": "Qwen (text)", "check": qwen.healthy},
    "flux": {"name": "FLUX (cover art)", "check": flux.healthy},
    "acestep": {"name": "ACE-Step (music)", "check": acestep.healthy},
    "chatterbox": {"name": "Chatterbox (speech)", "check": chatterbox.healthy},
}


def service_status_snapshot() -> dict:
    """Reachability snapshot for the status bar. Never includes secrets."""
    return {
        key: {"name": info["name"], "ok": bool(info["check"]())}
        for key, info in SERVICE_STATUS.items()
    }


def error_response(exc: AppError, status: int):
    return jsonify({"error": exc.to_dict()}), status


def validation_error(message: str):
    return error_response(AppError("validation_error", message, retryable=False), 400)


# --- Pages ---------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


# --- Contract API ---------------------------------------------------------------

@app.get("/api/health")
def api_health():
    """Alias of /api/services/status kept for tooling compatibility."""
    return jsonify({"status": "ok", "services": service_status_snapshot()})


@app.get("/api/services/status")
def api_services_status():
    """Green/red per class service (9001/9006/9007/9008), no secrets."""
    return jsonify({"services": service_status_snapshot()})


@app.get("/api/library")
def api_library():
    return jsonify({"songs": library.all()})


@app.post("/api/songs")
def api_create_song():
    """Create a song-generation job. Area 2 owns the create form and this
    endpoint's validation."""
    data = request.get_json(silent=True) or {}
    style = str(data.get("style", "")).strip()
    mood = str(data.get("mood", "")).strip()
    title = str(data.get("title", "")).strip()
    theme = str(data.get("theme", "")).strip()
    if not style or not mood:
        return validation_error("Style and mood are required.")
    if len(title) > 60:
        return validation_error("Title must be 60 characters or fewer.")
    if len(theme) > 200:
        return validation_error("Theme must be 200 characters or fewer.")
    try:
        duration_s = int(data.get("duration_s", data.get("duration", 60)))
    except (TypeError, ValueError):
        return validation_error("Duration must be a whole number of seconds.")
    if not (30 <= duration_s <= 180):
        return validation_error("Duration must be between 30 and 180 seconds.")
    vocal = bool(data.get("vocal", True))
    seed = data.get("seed")
    if seed is not None:
        try:
            seed = int(seed)
        except (TypeError, ValueError):
            return validation_error("Seed must be a whole number.")
        if not 0 <= seed < 2 ** 31:
            return validation_error("Seed must be between 0 and 2147483647.")

    job = jobs.create(
        "song",
        {"style": style, "mood": mood, "title": title, "theme": theme,
         "duration_s": duration_s, "vocal": vocal, "seed": seed},
        stage="Queued", note="Waiting for a music slot",
    )
    return jsonify({"job_id": job.id}), 202


@app.get("/api/jobs")
def api_jobs():
    """All known jobs (newest first) so a reloaded page can re-attach
    in-flight generation progress (#17)."""
    return jsonify({"jobs": jobs.list()})


@app.get("/api/jobs/<job_id>")
def api_job(job_id):
    job = jobs.get(job_id)
    if job is None:
        return error_response(AppError("not_found", "Unknown job.", retryable=False), 404)
    return jsonify(job.to_dict())


@app.post("/api/jobs/<job_id>/retry")
def api_job_retry(job_id):
    try:
        job = jobs.retry(job_id)
    except KeyError:
        return error_response(AppError("not_found", "Unknown job.", retryable=False), 404)
    except JobNotRetryable as exc:
        return error_response(AppError(
            "not_retryable",
            f"This job cannot be retried (status: {exc}). Retry is available after a job has failed.",
            retryable=False), 409)
    return jsonify({"job_id": job.id, "status": job.status}), 202


# --- Media mounts ----------------------------------------------------------------

@app.get("/media/<path:path>")
def media_file(path):
    """Runtime media (generated songs, DJ clips) — gitignored directory."""
    return send_from_directory(RUNTIME_DIR, path)


@app.get("/samples/<path:path>")
def sample_file(path):
    """Curated sample media (tracked in git)."""
    return send_from_directory(SAMPLES_DIR, path)


# --- Legacy aliases (kept for older clients; use /media and /samples URLs) --------

def _resolve_media(song_id: str, filename: str):
    record = library.get(song_id)
    if record is None:
        return None
    source_dir = SAMPLES_DIR if record.get("source") == "sample" else RUNTIME_DIR
    return source_dir / record["id"] / filename


@app.get("/api/songs/<song_id>/audio")
def api_song_audio(song_id):
    path = _resolve_media(song_id, "audio.mp3")
    if path is None or not path.is_file():
        return error_response(AppError("not_found", "Audio not found.", retryable=False), 404)
    return send_from_directory(path.parent, path.name, mimetype="audio/mpeg")


@app.get("/api/songs/<song_id>/cover")
def api_song_cover(song_id):
    path = _resolve_media(song_id, "cover.png")
    if path is None or not path.is_file():
        return error_response(AppError("not_found", "Cover not found.", retryable=False), 404)
    return send_from_directory(path.parent, path.name, mimetype="image/png")


@app.delete("/api/songs/<song_id>")
def api_delete_song(song_id):
    """Remove a generated song (samples are protected). Also cleans up its
    runtime files and cached DJ clips."""
    status = library.remove(song_id)
    if status == "missing":
        return error_response(AppError("not_found", "Song not found.", retryable=False), 404)
    if status == "sample":
        return error_response(AppError(
            "validation_error",
            "Sample songs are part of the required demo set and cannot be removed.",
            retryable=False), 400)
    shutil.rmtree(RUNTIME_DIR / song_id, ignore_errors=True)
    for path in (RUNTIME_DIR / "dj" / f"{song_id}.mp3",
                 RUNTIME_DIR / "dj" / f"{song_id}.json"):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    return jsonify({"ok": True, "message": "Song removed from the library"})


# --- DJ routes -------------------------------------------------------------------
# OWNER NOTE (Area 4): /api/dj/* is Area 4's territory. The routes below are
# interim implementations kept from the original skeleton so the jukebox stays
# playable until the AI DJ lands. Area 4 may replace or extend them; the error
# envelope {"error": {code, user_message, retryable}} must stay consistent.

def _dj_files(song_id: str) -> tuple[Path, Path]:
    dj_dir = RUNTIME_DIR / "dj"
    return dj_dir / f"{song_id}.mp3", dj_dir / f"{song_id}.json"


def _commentary_prompt(record: dict) -> tuple[str, str]:
    """System + user prompt for the DJ intro. Song-specific by construction:
    title, style, mood, theme, music tags, and a lyric line all come from the
    song record, so two songs never get the same intro."""
    title = record.get("title") or "this next track"
    style = record.get("style") or ""
    mood = record.get("mood") or ""
    theme = (record.get("theme") or "").strip()
    tags = ((record.get("prompts") or {}).get("music_tags") or "").strip()
    lyrics = record.get("lyrics") or ""
    excerpt = ""
    if lyrics:
        lines = [ln.strip() for ln in lyrics.splitlines() if ln.strip()]
        body = [ln for ln in lines if not (ln.startswith("[") and ln.endswith("]"))]
        if body:
            excerpt = body[0][:120]
    system = (
        "You are a charismatic radio DJ on an AI jukebox introducing the next song. "
        f"Write 1-3 short spoken sentences, under {settings.dj_max_words} words total, "
        "that hype THIS specific song. Mention the title. Reference its style, mood, "
        "and theme; you may quote one short line of its lyrics. No stage directions, "
        "no parentheticals, no quote marks around the whole thing, plain spoken English."
    )
    user = (
        f"Introduce this song:\nTitle: {title}\nStyle: {style}\nMood: {mood}\n"
        f"Theme: {theme or '(none given)'}\n"
        f"Music direction: {tags or '(same as style)'}\n"
        f"Lyric line: {excerpt or '(instrumental — no lyrics)'}\n"
        f"Vocal: {'yes' if record.get('vocal') else 'no'}\n"
        f"Duration: {record.get('duration_s', '?')} seconds\n"
        "Write the DJ intro now."
    )
    return system, user


def ensure_dj_clip(song_id: str) -> dict:
    """Generate (or return the cached) DJ intro for a song.

    Returns {"script", "mp3", "cached", "note"} — the script text is
    persisted next to the clip so commentary is verifiable without listening.
    Idempotent per song: concurrent callers block on a per-song lock and the
    second one gets the cached result.
    """
    mp3_path, script_path = _dj_files(song_id)
    with _dj_clip_lock(song_id):
        # Failure injection (smoke test): fail the requested number of
        # generations with a readable retryable error before touching services.
        with _DJ_FAIL_NEXT_LOCK:
            if _DJ_FAIL_NEXT["armed"] > 0:
                _DJ_FAIL_NEXT["armed"] -= 1
                raise AppError(
                    "service_unreachable",
                    "The speech service is unreachable right now. Try again in a moment.",
                    retryable=True, detail="injected by test hook")
        if mp3_path.is_file() and script_path.is_file():
            try:
                script = json.loads(script_path.read_text(encoding="utf-8")).get("script", "")
            except (OSError, ValueError):
                script = ""
            if script:
                return {"script": script, "mp3": mp3_path, "cached": True, "note": None}
        record = library.get(song_id)
        if record is None:
            raise AppError("not_found", "Song not found.", retryable=False)
        system, user = _commentary_prompt(record)
        script = qwen.chat(system, user,
                           max_tokens=settings.dj_max_tokens,
                           temperature=settings.dj_temperature)
        script = script.strip().strip('"')
        words = script.split()
        if len(words) > settings.dj_max_words:
            script = " ".join(words[: settings.dj_max_words]).rstrip(" ,;:-")
        with _DJ_REF_AUDIO_LOCK:
            ref_b64 = _DJ_REF_AUDIO["b64"]
        note = None
        try:
            audio = chatterbox.speak(script, ref_audio_b64=ref_b64)
        except AppError as exc:
            if not ref_b64:
                raise
            # Cloned-voice failure: fall back to the default voice for this
            # clip. The stored ref is kept — a transient service blip must
            # not silently reset the user's voice choice.
            audio = chatterbox.speak(script)
            note = "The custom voice failed, so the DJ used the default voice for this intro."
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        mp3_path.write_bytes(audio)
        script_path.write_text(
            json.dumps({"song_id": song_id, "script": script,
                        "created": int(time.time())},
                       ensure_ascii=False, indent=2),
            encoding="utf-8")
        return {"script": script, "mp3": mp3_path, "cached": False, "note": note}


def _purge_dj_clips() -> None:
    """Drop cached DJ clips + script sidecars. Called at boot (session-scoped
    freshness: one new commentary per song per session) and on voice change
    (regenerate in the new voice). Never touches samples."""
    dj_dir = RUNTIME_DIR / "dj"
    if not dj_dir.is_dir():
        return
    for entry in dj_dir.iterdir():
        try:
            entry.unlink()
        except OSError:
            pass


def _reference_duration(data: bytes, filename: str) -> float | None:
    """Duration (seconds) of an uploaded voice reference, or None if unreadable.

    WAV durations come from the stdlib wave module (PCM WAVs are the common
    case and mutagen's WAVE info is unreliable for them); everything else goes
    through mutagen, which dispatches by file extension — hence the named temp
    file (a bare BytesIO has no name to type it).
    """
    ext = Path(filename).suffix.lower()
    try:
        if ext == ".wav":
            with wave.open(io.BytesIO(data)) as wav:
                return wav.getnframes() / float(wav.getframerate())
        with tempfile.NamedTemporaryFile(suffix=ext or ".mp3") as tmp:
            tmp.write(data)
            tmp.flush()
            probe = MutagenFile(tmp.name)
            if probe and probe.info and getattr(probe.info, "length", None) is not None:
                return float(probe.info.length)
    except Exception:
        pass
    return None


def _transcode_to_wav(data: bytes, filename: str) -> bytes | None:
    """Best-effort m4a/aiff → wav via macOS afconvert (no new dependencies).

    The speech service silently ignores ref formats it cannot parse (notably
    m4a) and falls back to the default voice — verified empirically. Returns
    None when the converter is unavailable or fails (caller rejects clearly).
    """
    exe = shutil.which("afconvert")
    if not exe:
        return None
    ext = Path(filename).suffix.lower()
    if ext not in (".m4a", ".aiff", ".aif"):
        return None
    try:
        with tempfile.TemporaryDirectory() as td:
            src_path = Path(td) / ("ref" + ext)
            dst_path = Path(td) / "converted.wav"
            src_path.write_bytes(data)
            # afconvert will NOT overwrite an existing output file (it exits 0
            # and writes nothing), so the destination must not pre-exist.
            subprocess.run([exe, str(src_path), str(dst_path), "-f", "WAVE", "-d", "LEI16"],
                           check=True, capture_output=True, timeout=120)
            return dst_path.read_bytes() or None
    except Exception:
        return None


@app.post("/api/dj/script")
def api_dj_script():
    """Canonical Area 4 endpoint: generate/return the DJ intro for a song.

    Body: {"song_id": "..."} -> 200 {"script", "url", "cached", "note?"}
    or the standard error envelope. Generation is on-demand and cached for
    the server session (see _purge_dj_clips).
    """
    data = request.get_json(silent=True) or {}
    song_id = str(data.get("song_id") or "").strip()
    if not song_id:
        return validation_error("song_id is required.")
    try:
        result = ensure_dj_clip(song_id)
    except AppError as exc:
        status = 404 if exc.code == "not_found" else 502
        return error_response(exc, status)
    return jsonify({
        "script": result["script"],
        "url": f"/api/dj/script/{song_id}/audio",
        "cached": result["cached"],
        "note": result["note"],
    })


@app.get("/api/dj/script/<song_id>/audio")
def api_dj_script_audio(song_id):
    mp3_path, _ = _dj_files(song_id)
    if not mp3_path.is_file():
        return error_response(AppError(
            "not_found", "DJ clip not ready yet.", retryable=False), 404)
    return send_from_directory(mp3_path.parent, mp3_path.name, mimetype="audio/mpeg")


@app.get("/api/songs/<song_id>/dj")
def api_song_dj(song_id):
    """Legacy alias — URL of the DJ intro clip (generates on first request).
    Kept for older clients; use POST /api/dj/script."""
    try:
        ensure_dj_clip(song_id)
    except AppError as exc:
        status = 404 if exc.code == "not_found" else 502
        return error_response(exc, status)
    return jsonify({"url": f"/api/songs/{song_id}/dj_audio"})


@app.get("/api/songs/<song_id>/dj_audio")
def api_song_dj_audio(song_id):
    mp3_path, _ = _dj_files(song_id)
    if not mp3_path.is_file():
        return error_response(AppError(
            "not_found", "DJ clip not ready yet.", retryable=False), 404)
    return send_from_directory(mp3_path.parent, mp3_path.name, mimetype="audio/mpeg")


@app.post("/api/dj/voice")
def api_dj_voice():
    """Accept an MP3/WAV voice reference; kept ONLY in server memory."""
    if "file" not in request.files:
        return error_response(AppError(
            "validation_error", "No file uploaded (field name: file).", retryable=False), 400)
    fh = request.files["file"]
    name = secure_filename(fh.filename or "ref").lower()
    if not any(name.endswith(ext) for ext in (".mp3", ".wav", ".m4a", ".aiff", ".flac", ".ogg", ".aac")):
        return error_response(AppError(
            "validation_error",
            "Please upload an MP3, WAV, M4A, FLAC, OGG or AAC reference (1-60s).",
            retryable=False), 400)
    data = fh.read()
    if not data:
        return error_response(AppError("validation_error", "Empty file.", retryable=False), 400)
    # The speech service cannot parse m4a/aiff references (silent default-voice
    # fallback — verified empirically). Transcode them to wav on macOS when
    # possible instead of letting it fail silently.
    if Path(name).suffix.lower() in (".m4a", ".aiff", ".aif"):
        wav = _transcode_to_wav(data, name)
        if wav is None:
            return error_response(AppError(
                "validation_error",
                "M4A/AIFF references need macOS audio conversion to import. "
                "Please export the clip as MP3 or WAV.",
                retryable=False), 400)
        data = wav
        name = "converted.wav"
    # Enforce the documented 1-60s reference window.
    duration = _reference_duration(data, name)
    if duration is None:
        return error_response(AppError(
            "validation_error",
            "Could not read the audio file — please upload a speech reference (MP3, WAV or M4A; 1-60s).",
            retryable=False), 400)
    if not (1.0 <= duration <= 60.0):
        return error_response(AppError(
            "validation_error",
            f"The reference is {duration:.0f}s long — please upload a 1-60 second clip.",
            retryable=False), 400)
    with _DJ_REF_AUDIO_LOCK:
        _DJ_REF_AUDIO["b64"] = base64.b64encode(data).decode()
    _purge_dj_clips()
    return jsonify({"ok": True, "message": "DJ voice reference loaded (session only)"})


@app.get("/api/dj/voice")
def api_dj_voice_status():
    """Which DJ voice is active for this session (never exposes the ref)."""
    with _DJ_REF_AUDIO_LOCK:
        active = _DJ_REF_AUDIO["b64"] is not None
    return jsonify({"mode": "custom" if active else "default"})


@app.post("/api/dj/voice/reset")
def api_dj_voice_reset():
    with _DJ_REF_AUDIO_LOCK:
        _DJ_REF_AUDIO["b64"] = None
    _purge_dj_clips()
    return jsonify({"ok": True, "message": "Back to the default DJ voice"})


# --- Cover art (OWNER: Area 3) ---------------------------------------------------
# Covers are generated in the background by cover_service (FLUX, port 9006);
# the record's cover_status (pending|ready|failed) is the state surface.
@app.post("/api/songs/<song_id>/cover/regenerate")
def api_cover_regenerate(song_id):
    """Re-run only the cover for a generated song (the audio is untouched).
    Used by the Retry button on a failed cover, and to repaint a cover."""
    record = library.get(song_id)
    if record is None:
        return error_response(AppError("not_found", "Song not found.", retryable=False), 404)
    if record.get("source") == "sample":
        return error_response(AppError(
            "validation_error",
            "Sample covers are part of the curated demo set and cannot be regenerated.",
            retryable=False), 400)
    if cover_service.is_generating(song_id):
        return error_response(AppError(
            "cover_in_progress", "A cover is already being painted for this song.",
            retryable=False), 409)
    record = library.update(song_id, cover_status="pending", cover_error=None)
    cover_service.request_cover(record)
    return jsonify({"ok": True, "cover_status": "pending",
                    "message": "Painting a new cover"}), 202


# --- Developer test hooks ---------------------------------------------------------

@app.post("/api/test/jobs/failing")
def api_test_failing_job():
    """Fake failing job for the retry-flow smoke test. Only active when
    ENABLE_TEST_HOOKS=1; 404 otherwise."""
    if not settings.enable_test_hooks:
        return error_response(AppError("not_found", "Test hooks are disabled.", retryable=False), 404)
    job = jobs.create("fake", {}, stage="Queued", note="Waiting for a worker")
    return jsonify({"job_id": job.id}), 202


@app.post("/api/test/dj/failing")
def api_test_dj_failing():
    """Arm the next N DJ generations to fail (smoke-test failure injection for
    the 'understandable errors + music continues' requirement)."""
    if not settings.enable_test_hooks:
        return error_response(AppError("not_found", "Test hooks are disabled.", retryable=False), 404)
    with _DJ_FAIL_NEXT_LOCK:
        _DJ_FAIL_NEXT["armed"] += 1
    return jsonify({"ok": True, "armed": _DJ_FAIL_NEXT["armed"]}), 202


if __name__ == "__main__":
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    # Session-scoped DJ freshness: every server start generates new commentary.
    _purge_dj_clips()
    logger.info("DJ clip cache cleared (session-scoped freshness)")
    logger.info("AI Jukebox starting — library: %d song(s), music workers: %d",
                len(library.all()), settings.max_concurrent_music_jobs)
    print(f"AI Jukebox running at http://{settings.host}:{settings.port}")
    app.run(host=settings.host, port=settings.port, threaded=True, debug=False)
