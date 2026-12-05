"""Cover art (Area 3): FLUX covers for generated songs.

Flow: the song pipeline adds a record (cover_status "pending") and calls
request_cover(record). A background thread asks FLUX (port 9006) for a cover
built from the song's own fields, writes runtime/<song_id>/cover.png, then
flips the record to cover_status "ready" (with cover_url) or "failed" (with a
readable cover_error). The song is playable the whole time — it never waits
on its cover.

Covers run one at a time (the class GPU is shared by the whole course); extra
requests wait their turn. A failed cover is retried with
POST /api/songs/<id>/cover/regenerate, which re-runs only the cover.
"""
from __future__ import annotations

import re
import threading
import time

from library import COVER_FILE, RUNTIME_DIR
from logging_conf import get_logger
from services.errors import AppError

logger = get_logger("cover")

# Wired up by app.py at startup (init()); the pipeline only needs request_cover.
_state: dict = {"library": None, "flux": None}
_flux_slot = threading.Semaphore(1)   # one FLUX call at a time
_in_flight: set[str] = set()          # song ids with a cover being generated
_in_flight_lock = threading.Lock()

# Prompt wording, tested live against FLUX (10/28, same seeds per variant):
#  - "album cover" framing plus a labelled "Theme: ..." made FLUX typeset the
#    theme as a title across the image;
#  - negations ("no text, no letters") did not stop stray lettering, so they
#    are stripped from Qwen's scene before it is sent;
#  - a painterly style plus "every sign ... is blank" left no lettering in any
#    test image whose scene had no text-bearing objects (Qwen is told to avoid
#    those in pipeline.SYSTEM_PLAN_PROMPT).
COVER_STYLE = "Painterly digital illustration."
COVER_SUFFIX = (
    "Square centered composition, rich color, soft brushwork. "
    "Wordless image: every sign, screen, poster, cover and label is blank, smooth color."
)
_NEGATION = re.compile(r"^\s*(no|without|avoid)\b", re.IGNORECASE)
# "... wood grain with no visible text or faces" — a negation tucked mid-clause
_INLINE_TEXT_NEGATION = re.compile(
    r"\s*\b(with\s+)?(no|without)\b[^,.;]*\b(text|letters?|words?|logos?|titles?|typography|watermarks?)\b[^,.;]*",
    re.IGNORECASE)


def _strip_negations(text: str) -> str:
    """Drop clauses like "no text" / "without logos" from a scene description."""
    clauses = [_INLINE_TEXT_NEGATION.sub("", c).strip() for c in re.split(r"[,.;]", text)]
    return ", ".join(c for c in clauses if c and not _NEGATION.match(c))


def build_cover_prompt(record: dict) -> str:
    """The exact prompt sent to FLUX: Qwen's scene (written from the song's
    theme) plus the song's style and mood, so the artwork always reflects the
    track even if the scene is generic."""
    scene = _strip_negations(str((record.get("prompts") or {}).get("cover_prompt") or ""))
    title = str(record.get("title") or "").strip()
    style = str(record.get("style") or "").strip()
    mood = str(record.get("mood") or "").strip()
    theme = str(record.get("theme") or "").strip().rstrip(".")
    if not scene:
        scene = f"A scene inspired by a song called {title}"
    if theme and theme.lower() not in scene.lower():
        scene += f", evoking {theme[0].lower() + theme[1:]}"
    return f"{COVER_STYLE} {scene}. {style} music, {mood} mood. {COVER_SUFFIX}"


def init(library, flux) -> None:
    """Give the hook its library and FLUX client, then resume any covers that
    were still pending when the server last stopped."""
    _state["library"] = library
    _state["flux"] = flux
    for record in library.all():
        if record.get("source") == "generated" and record.get("cover_status") == "pending":
            logger.info("resuming pending cover for %s", record["id"])
            request_cover(record)


def request_cover(record: dict) -> bool:
    """Start generating a cover in the background. Returns False when one is
    already being generated for this song (no double FLUX calls)."""
    song_id = record.get("id")
    if not song_id or _state["library"] is None:
        logger.warning("cover hook not initialised — skipping cover for %s", song_id)
        return False
    with _in_flight_lock:
        if song_id in _in_flight:
            return False
        _in_flight.add(song_id)
    threading.Thread(target=_generate, args=(song_id,), daemon=True,
                     name=f"cover-{song_id}").start()
    return True


def is_generating(song_id: str) -> bool:
    with _in_flight_lock:
        return song_id in _in_flight


def _generate(song_id: str) -> None:
    library, flux = _state["library"], _state["flux"]
    try:
        with _flux_slot:
            record = library.get(song_id)
            if record is None:  # song removed while waiting
                return
            prompt = build_cover_prompt(record)
            logger.info("generating cover for %s", song_id)
            started = time.time()
            image = flux.generate(prompt)
            song_dir = RUNTIME_DIR / song_id
            if library.get(song_id) is None or not song_dir.is_dir():
                return  # removed during generation — don't resurrect files
            (song_dir / COVER_FILE).write_bytes(image)
        # ?v= busts the browser cache when a cover is regenerated
        library.update(song_id, cover_status="ready", cover_error=None,
                       cover_url=f"/media/{song_id}/{COVER_FILE}?v={int(time.time())}")
        logger.info("cover ready for %s (%.1fs, %d KB)",
                    song_id, time.time() - started, len(image) // 1024)
    except AppError as exc:
        library.update(song_id, cover_status="failed", cover_error=exc.user_message)
        logger.warning("cover failed for %s: code=%s", song_id, exc.code)
    except Exception:  # noqa: BLE001 — a cover must never take the app down
        library.update(song_id, cover_status="failed",
                       cover_error="Something went wrong while painting the cover. Try again.")
        logger.exception("cover crashed for %s", song_id)
    finally:
        with _in_flight_lock:
            _in_flight.discard(song_id)
