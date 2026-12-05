"""Song-generation pipeline — Area 2 (custom song generation).

Flow: Qwen writes a strict-JSON song plan (title, theme, music_tags, lyrics
for vocal tracks, cover_prompt for Area 3) -> ACE-Step composes the music
from music_tags + lyrics -> mutagen verifies the audio -> the song joins the
library (cover_status "pending" until cover_service paints the cover).

User-facing job stages:
  "Writing lyrics"     — vocal tracks (Qwen plan including lyrics)
  "Planning the track" — instrumental tracks (no lyrics)
  "Composing music"    — ACE-Step (submit -> poll -> download)
  "Finishing up"       — playability check + library add

Retry granularity: the Qwen plan and the song id are cached in job.params
(in-memory only, never exposed through the API), so a Retry after a
music-stage failure reuses the lyrics and re-runs only the failed stage.
"""
from __future__ import annotations

import json
import random
import re
import shutil
import time
import uuid

from mutagen.mp3 import MP3

from library import Library, RUNTIME_DIR
from logging_conf import get_logger
from services import AceStepClient, AppError, QwenClient

logger = get_logger("pipeline")

# ACE-Step documented range is 10-600 s; the UI/API surface (Area 2) is 30-180.
MIN_DURATION_S = 30
MAX_DURATION_S = 180
DEFAULT_DURATION_S = 60
MAX_THEME_LEN = 200
MAX_TITLE_LEN = 60


def audio_tolerance(requested_s: float) -> float:
    """Reasonable tolerance for the playability check (seconds)."""
    return max(15.0, 0.25 * requested_s)


SYSTEM_PLAN_PROMPT = (
    "You are the creative director of an AI jukebox that writes original songs. "
    "Always answer with ONLY a JSON object, no markdown, no extra text, exactly: "
    '{"title": "short catchy title", "theme": "one sentence about what the song is about", '
    '"music_tags": "a short caption describing the music itself for the generation model — '
    'genre, instruments, tempo, energy (e.g. \\"upbeat 90s pop with driving bass and bright '
    'synths, 118 BPM\\")", "lyrics": "full original lyrics", "cover_prompt": "one vivid '
    "visual scene for the cover art\". Rules: music_tags describes the MUSIC only, no artist names; "
    "lyrics are original, never quote existing songs, never name real artists or songs, no "
    "hateful or explicit content; write lyrics with the section tags [verse], [chorus], "
    "[bridge]; size the lyrics to the requested duration so the song is neither rushed nor "
    "padded (about 2 verses + 1 chorus per 60 seconds); for instrumental tracks OMIT the "
    "lyrics field; cover_prompt describes the subject, setting, lighting and colors of one "
    "scene that captures the song's theme and mood. The image model paints any writing it "
    "can imagine, so the scene must not include things that carry writing (signs, posters, "
    "marquees, screens, books, record sleeves, packaging), must not mention text or titles, "
    "and must not include real people or brand names."
)


def _extract_json(text: str) -> dict:
    """Pull the first {...} block out of an LLM answer (models sometimes
    wrap JSON in prose or markdown fences)."""
    text = text.strip()
    fence = text.find("```")
    if fence != -1:
        start = text.find("{", fence)
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    try:
        return json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


def _slugify(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9-]", "-", text.lower()).strip("-")[:40]
    return slug or fallback


def _parse_plan(text: str, *, vocal: bool) -> dict | None:
    """Validate the Qwen plan; None means malformed (triggers the repair retry)."""
    try:
        plan = _extract_json(text)
    except ValueError:
        return None
    if not isinstance(plan, dict):
        return None
    title = str(plan.get("title") or "").strip()
    music_tags = str(plan.get("music_tags") or "").strip()
    if not title or len(title) > MAX_TITLE_LEN or not music_tags:
        return None
    if vocal and not str(plan.get("lyrics") or "").strip():
        return None
    plan["title"] = title
    plan["music_tags"] = music_tags
    plan.setdefault("theme", "")
    plan.setdefault("cover_prompt", "")
    if not vocal:
        plan.pop("lyrics", None)
    return plan


def fetch_plan(qwen: QwenClient, *, style: str, mood: str, vocal: bool,
               theme: str, duration_s: int, requested_title: str) -> dict:
    """One Qwen call -> strict JSON plan; one repair retry for malformed JSON.

    On final failure raises a readable, retryable AppError."""
    def ask(repair: str = "") -> str:
        user = (
            f"Plan an original {'vocal song' if vocal else 'instrumental track'}.\n"
            f"Style: {style}\nMood: {mood}\nDuration: {duration_s} seconds.\n"
            f"Theme: {theme or '(invent one)'}\n"
            f"Title (if I asked for one, use it, otherwise invent): "
            f"{requested_title or 'invent one'}\n"
            f"Answer with the JSON object only.{repair}"
        )
        return qwen.chat(SYSTEM_PLAN_PROMPT, user, max_tokens=2500)

    plan = _parse_plan(ask(), vocal=vocal)
    if plan is None:
        plan = _parse_plan(
            ask(" Fix the previous answer: return the JSON object only, with valid JSON "
                "including a non-empty title, non-empty music_tags and, for vocal songs, "
                "a full non-empty lyrics field."),
            vocal=vocal,
        )
    if plan is None:
        raise AppError(
            "invalid_plan",
            "The text service returned an unusable song plan. Try again.",
            retryable=True,
            detail="Qwen plan unparseable or missing required fields after repair attempt",
        )
    # #16: the user's requested title always wins — Qwen is only asked to
    # fill the gap when no title was given. Cap at the same limit the
    # validator enforces so the slug + meta stay consistent.
    if requested_title:
        plan["title"] = requested_title.strip()[:MAX_TITLE_LEN]
    return plan


def verify_audio(path, requested_s: int) -> float:
    """Return the real audio duration in seconds, or raise AppError."""
    try:
        length = float(MP3(str(path)).info.length)
    except Exception as exc:  # noqa: BLE001 — unreadable/truncated file
        raise AppError(
            "invalid_audio",
            "The music service produced a file that could not be read as audio. Try again.",
            retryable=True,
            detail=f"mutagen could not parse {path.name}: {exc!r}",
        ) from exc
    if abs(length - requested_s) > audio_tolerance(requested_s):
        raise AppError(
            "invalid_audio",
            "The music service produced a song with an unexpected duration. Try again "
            "or pick another duration.",
            retryable=True,
            detail=f"requested ~{requested_s}s, got {length:.1f}s",
        )
    return length


def run_song_job(job, qwen: QwenClient, acestep: AceStepClient,
                 library: Library) -> dict:
    """Song-generation pipeline (Area 2), staged for the UI.

    Retry-aware: the Qwen plan is cached in job.params["_plan"] and the song
    id in job.params["_song_id"], so a Retry re-runs only the failed stage.
    """
    params = job.params
    style = str(params["style"])
    mood = str(params["mood"])
    duration_s = int(params["duration_s"])
    vocal = bool(params["vocal"])
    requested_title = str(params.get("title") or "")
    theme = str(params.get("theme") or "")
    seed = params.get("seed")

    def stage(label: str, note: str) -> None:
        job.stage = label
        job.note = note

    song_id = params.get("_song_id")
    song_dir = RUNTIME_DIR / song_id if song_id else None
    try:
        # --- Stage 1: Qwen plan (skipped on retry when already cached) --------
        if "_plan" not in params:
            if vocal:
                stage("Writing lyrics",
                      "Qwen is writing the lyrics and planning the song")
            else:
                stage("Planning the track",
                      "Qwen is planning the instrumental track")
            plan = fetch_plan(
                qwen, style=style, mood=mood, vocal=vocal, theme=theme,
                duration_s=duration_s, requested_title=requested_title,
            )
            params["_plan"] = plan  # survives a music-stage failure for retry
        else:
            plan = params["_plan"]
            stage("Composing music",
                  "Lyrics already written — composing the music now")

        lyrics = str(plan.get("lyrics") or "") if vocal else ""

        if song_id is None:
            song_id = f"{_slugify(plan['title'], 'song')}-{uuid.uuid4().hex[:6]}"
            params["_song_id"] = song_id
        song_dir = RUNTIME_DIR / song_id

        # --- Stage 2: ACE-Step -------------------------------------------------
        if seed is None:
            seed = random.SystemRandom().randint(0, 2 ** 31 - 1)
        stage("Composing music",
              "ACE-Step is composing the song — this can take a few minutes")
        song_dir.mkdir(parents=True, exist_ok=True)
        task_id = acestep.release_task(
            plan["music_tags"], lyrics=lyrics if vocal else "",
            duration=duration_s, seed=int(seed))
        audio = acestep.wait_for_audio(task_id)
        audio_path = song_dir / "audio.mp3"
        audio_path.write_bytes(audio)
        actual_s = verify_audio(audio_path, duration_s)
        logger.info("song audio verified: %s %.1fs (requested %ds)",
                    song_id, actual_s, duration_s)

        # --- Stage 3: Finishing up ----------------------------------------------
        stage("Finishing up", "Adding the song to your library")
        record = {
            "id": song_id,
            "title": plan["title"],
            "style": style,
            "mood": mood,
            "duration_s": int(duration_s),
            "vocal": vocal,
            "lyrics": lyrics or None,
            "theme": str(plan.get("theme") or theme or style),
            "audio_url": f"/media/{song_id}/audio.mp3",
            "cover_url": None,          # set by cover_service when FLUX finishes
            "cover_status": "pending",  # cover_service flips to ready/failed
            "source": "generated",
            "prompts": {
                "music_tags": plan["music_tags"],
                "lyrics_prompt": "",
                "cover_prompt": plan.get("cover_prompt") or (
                    f"Album cover art for '{plan['title']}', {style}, {mood}. "
                    "Square composition, vivid colors, stylized, no text."),
            },
            "seed": int(seed),
            "created_at": int(time.time()),
        }
        library.add(record)
        from cover_service import request_cover  # cover runs in the background (Area 3)
        request_cover(record)
        logger.info("song %s generated (%ds, %s, seed %d)", song_id, duration_s,
                    "vocal" if vocal else "instrumental", int(seed))
        return {"song_id": song_id, "title": record["title"], "url": record["audio_url"]}
    except AppError:
        # keep the cached plan (retry resumes at the failed stage); drop the
        # partial song folder so retry starts the music stage on a clean slat
        if song_dir is not None:
            shutil.rmtree(song_dir, ignore_errors=True)
        raise
    except Exception as exc:  # noqa: BLE001 — surface as a retryable job failure
        if song_dir is not None:
            shutil.rmtree(song_dir, ignore_errors=True)
        raise AppError(
            "pipeline_error",
            "Something went wrong while generating the song. Try again.",
            retryable=True,
            detail=f"pipeline crashed: {exc!r}",
        ) from exc


def run_fake_failing_job(job) -> dict:
    """Test hook: fails on the first attempt, succeeds when retried."""
    if job.attempts <= 1:
        raise AppError(
            "test_failure",
            "Fake failure injected by the smoke test. Click Retry to continue.",
            retryable=True,
            detail="fake failing job, first attempt",
        )
    return {"ok": True, "attempts": job.attempts}
