"""In-memory song library, mirrored to runtime/library.json.

Loaded at startup from two sources (see docs/contract.md):
  - samples/manifest.json   -> curated sample songs (source="sample"),
                               media files served from /samples/<id>/
  - runtime/library.json    -> previously generated songs that survived a
                               server restart (source="generated"),
                               media files under runtime/<id>/, served from /media/

Generated songs stay available for the whole server session; each new song is
appended to the in-memory list and the mirror is rewritten atomically.
"""
from __future__ import annotations

import json
import os
import threading

from config import BASE_DIR
from logging_conf import get_logger

RUNTIME_DIR = BASE_DIR / "runtime"
SAMPLES_DIR = BASE_DIR / "samples"
LIBRARY_MIRROR = RUNTIME_DIR / "library.json"
SAMPLES_MANIFEST = SAMPLES_DIR / "manifest.json"

logger = get_logger("library")

# Files that make a song playable: audio required, cover optional.
AUDIO_FILE = "audio.mp3"
COVER_FILE = "cover.png"

# ---------------------------------------------------------------------------
# Record normalization (contract schema, docs/contract.md)
# ---------------------------------------------------------------------------

RECORD_FIELDS = [
    "id", "title", "style", "mood", "duration_s", "vocal", "lyrics", "theme",
    "audio_url", "cover_url", "cover_status", "cover_error", "source",
    "prompts", "seed", "created_at",
]

_DEFAULTS = {
    "duration_s": 0, "vocal": False, "lyrics": None, "theme": "",
    "cover_url": None, "cover_status": "ready", "cover_error": None, "source": "generated",
    "prompts": {}, "seed": None, "created_at": 0,
}


def normalize_record(raw: dict) -> dict:
    """Fill missing contract fields with safe defaults so old/partial files
    on disk never crash the app."""
    record = dict(raw)
    for field in RECORD_FIELDS:
        if field not in record:
            record[field] = _DEFAULTS.get(field, "")
    record.setdefault("prompts", {})
    for key in ("music_tags", "lyrics_prompt", "cover_prompt"):
        record["prompts"].setdefault(key, "")
    return record


def sample_record(entry: dict) -> dict:
    """Build a full contract record for a manifest entry (media under
    /samples/<id>/)."""
    record = normalize_record(entry)
    record["source"] = "sample"
    record["audio_url"] = f"/samples/{record['id']}/audio.mp3"
    record["cover_url"] = f"/samples/{record['id']}/cover.png"
    record["cover_status"] = "ready"
    return record


def load_samples() -> list[dict]:
    """Sample songs from samples/manifest.json (empty manifest is fine)."""
    if not SAMPLES_MANIFEST.is_file():
        logger.warning("samples/manifest.json missing — creating placeholder")
        SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        SAMPLES_MANIFEST.write_text(
            json.dumps({"samples": []}, indent=2) + "\n", encoding="utf-8")
        return []
    try:
        data = json.loads(SAMPLES_MANIFEST.read_text(encoding="utf-8"))
    except ValueError as exc:
        logger.error("samples/manifest.json unreadable: %s", exc)
        return []
    records = []
    for entry in data.get("samples", []):
        try:
            if not entry.get("id") or not entry.get("title"):
                continue
            records.append(sample_record(entry))
        except Exception:
            logger.exception("skipping invalid sample manifest entry")
    return records


def load_generated() -> list[dict]:
    """Generated songs from the runtime mirror (empty file is fine)."""
    if not LIBRARY_MIRROR.is_file():
        return []
    try:
        data = json.loads(LIBRARY_MIRROR.read_text(encoding="utf-8"))
    except ValueError as exc:
        logger.error("runtime/library.json unreadable: %s", exc)
        return []
    records = []
    for entry in data.get("songs", []):
        try:
            if not entry.get("id") or not entry.get("title"):
                continue
            records.append(normalize_record(entry))
        except Exception:
            logger.exception("skipping invalid generated song record")
    return records


def _atomic_write(path, payload: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


class Library:
    """Thread-safe in-memory library with a runtime mirror for generated songs."""

    def __init__(self) -> None:
        self._songs: list[dict] = []
        self._lock = threading.Lock()
        self.reload()

    def reload(self) -> None:
        with self._lock:
            self._songs = load_samples() + load_generated()

    def all(self) -> list[dict]:
        """All songs, newest first."""
        with self._lock:
            return sorted(
                self._songs, key=lambda r: r.get("created_at", 0), reverse=True)

    def get(self, song_id: str) -> dict | None:
        with self._lock:
            for record in self._songs:
                if record["id"] == song_id:
                    return record
        return None

    def add(self, record: dict) -> None:
        """Append a generated song and mirror the generated set to disk."""
        normalized = normalize_record(record)
        with self._lock:
            self._songs = [r for r in self._songs if r["id"] != normalized["id"]]
            self._songs.append(normalized)
            generated = [r for r in self._songs if r.get("source") == "generated"]
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        _atomic_write(LIBRARY_MIRROR, {"songs": generated})
        logger.info(
            "song %s (%s) added to library — %d generated song(s) mirrored",
            normalized["id"], normalized["title"], len(generated))

    def update(self, song_id: str, **fields) -> dict | None:
        """Merge fields into a generated song (e.g. the cover hook flipping
        cover_status) and re-mirror. Returns the updated record, or None when
        the song is unknown or a protected sample."""
        with self._lock:
            index = next((i for i, r in enumerate(self._songs) if r["id"] == song_id), None)
            if index is None or self._songs[index].get("source") != "generated":
                return None
            updated = {**self._songs[index], **fields}
            self._songs[index] = updated
            generated = [r for r in self._songs if r.get("source") == "generated"]
        _atomic_write(LIBRARY_MIRROR, {"songs": generated})
        return updated

    def remove(self, song_id: str) -> str:
        """Remove a song and re-mirror the generated set.

        Returns "removed", "missing" (unknown id) or "sample" (protected —
        curated sample songs are part of the required demo set and can never
        be deleted from the app).
        """
        with self._lock:
            record = next((r for r in self._songs if r["id"] == song_id), None)
            if record is None:
                return "missing"
            if record.get("source") == "sample":
                return "sample"
            self._songs = [r for r in self._songs if r["id"] != song_id]
            generated = [r for r in self._songs if r.get("source") == "generated"]
        _atomic_write(LIBRARY_MIRROR, {"songs": generated})
        logger.info("song %s removed from library — %d generated song(s) mirrored",
                    song_id, len(generated))
        return "removed"
