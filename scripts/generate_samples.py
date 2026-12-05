"""Generate the three ready-to-play sample songs (Area 3) with the class services.

Runs the same steps the app uses for a new song — Qwen plan (title, theme,
music tags, AI lyrics, cover scene) -> ACE-Step audio -> playability check ->
FLUX cover from cover_service.build_cover_prompt — with fixed seeds, then
writes:

    samples/<id>/audio.mp3, samples/<id>/cover.png   media (tracked in git)
    samples/manifest.json                            library entries
    samples/generation_log.json                      full provenance per sample
    samples/GENERATION.md                            the same, human-readable

Usage (needs a filled-in .env; no server needed):
    .venv/bin/python scripts/generate_samples.py --dry-run   # Qwen plans only
    .venv/bin/python scripts/generate_samples.py             # generate all three
    .venv/bin/python scripts/generate_samples.py --force     # replace existing samples

Credentials are read from .env by config.py and never written to any output.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings  # noqa: E402
from cover_service import build_cover_prompt  # noqa: E402
from library import SAMPLES_DIR, SAMPLES_MANIFEST  # noqa: E402
from pipeline import _slugify, fetch_plan, verify_audio  # noqa: E402
from services import AceStepClient, AppError, FluxClient, QwenClient  # noqa: E402

LOG_PATH = SAMPLES_DIR / "generation_log.json"
DOC_PATH = SAMPLES_DIR / "GENERATION.md"
MAX_ATTEMPTS = 2  # per stage; the class services are shared and occasionally busy

# The three samples: one each of vocal / instrumental across distinct styles,
# so the library, lyrics view and DJ all have something to show. Themes avoid
# signs/posters/screens/books, which FLUX fills with fake lettering
# (docs/evidence/03-cover-art/README.md), and vehicles, which it gives
# brand-like logos (seen on a first run with a road-trip theme).
SPECS = [
    {"style": "pop", "mood": "happy", "duration_s": 60, "vocal": True,
     "theme": "a summer day at the beach with friends, dancing in the waves at sunset",
     "music_seed": 2024101, "cover_seed": 31},
    {"style": "lo-fi", "mood": "calm", "duration_s": 45, "vocal": False,
     "theme": "a quiet rainy morning, raindrops running down a window and a warm cup of tea",
     "music_seed": 2024102, "cover_seed": 32},
    {"style": "folk", "mood": "hopeful", "duration_s": 60, "vocal": True,
     "theme": "walking home through a meadow as the sun comes up",
     "music_seed": 2024103, "cover_seed": 33},
]


def with_retries(label: str, fn):
    """Run one stage, retrying once on retryable service errors."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return fn(), attempt
        except AppError as exc:
            print(f"    {label} failed (attempt {attempt}): {exc.user_message}")
            if not exc.retryable or attempt == MAX_ATTEMPTS:
                raise
            time.sleep(5)


def generate_one(spec: dict, qwen, acestep, flux, *, dry_run: bool) -> dict:
    print(f"\n== {spec['style']} / {spec['mood']} / {spec['duration_s']}s / "
          f"{'vocal' if spec['vocal'] else 'instrumental'}")
    started = datetime.now(timezone.utc)

    plan, plan_attempts = with_retries("Qwen plan", lambda: fetch_plan(
        qwen, style=spec["style"], mood=spec["mood"], vocal=spec["vocal"],
        theme=spec["theme"], duration_s=spec["duration_s"], requested_title=""))
    print(f"    title: {plan['title']}\n    music_tags: {plan['music_tags']}\n"
          f"    cover scene: {plan.get('cover_prompt', '')}")
    if dry_run:
        return {"plan": plan}

    song_id = f"{_slugify(plan['title'], 'sample')}-{uuid.uuid4().hex[:6]}"
    song_dir = SAMPLES_DIR / song_id
    song_dir.mkdir(parents=True, exist_ok=True)
    try:
        return _make_media(spec, plan, plan_attempts, song_id, song_dir, acestep, flux, started)
    except BaseException:
        shutil.rmtree(song_dir, ignore_errors=True)  # never leave a half-made sample
        raise


def _make_media(spec, plan, plan_attempts, song_id, song_dir, acestep, flux, started) -> dict:
    lyrics = str(plan.get("lyrics") or "") if spec["vocal"] else ""

    def make_audio():
        task_id = acestep.release_task(plan["music_tags"], lyrics=lyrics,
                                       duration=spec["duration_s"], seed=spec["music_seed"])
        (song_dir / "audio.mp3").write_bytes(acestep.wait_for_audio(task_id))
        return verify_audio(song_dir / "audio.mp3", spec["duration_s"])

    t0 = time.time()
    actual_s, audio_attempts = with_retries("ACE-Step", make_audio)
    audio_secs = time.time() - t0
    print(f"    audio: {actual_s:.1f}s long, made in {audio_secs:.0f}s")

    record = {
        "id": song_id,
        "title": plan["title"],
        "style": spec["style"],
        "mood": spec["mood"],
        "duration_s": spec["duration_s"],
        "vocal": spec["vocal"],
        "lyrics": lyrics or None,
        "theme": str(plan.get("theme") or spec["theme"]),
        "cover_status": "ready",
        "source": "sample",
        "prompts": {
            "music_tags": plan["music_tags"],
            "lyrics_prompt": "",
            "cover_prompt": plan.get("cover_prompt") or "",
        },
        "seed": spec["music_seed"],
        "created_at": int(time.time()),
    }
    flux_prompt = build_cover_prompt(record)
    t0 = time.time()
    image, cover_attempts = with_retries(
        "FLUX", lambda: flux.generate(flux_prompt, seed=spec["cover_seed"]))
    (song_dir / "cover.png").write_bytes(image)
    print(f"    cover: {len(image) // 1024} KB in {time.time() - t0:.1f}s")

    provenance = {
        "id": song_id,
        "generated_at": started.isoformat(timespec="seconds"),
        "inputs": {k: spec[k] for k in ("style", "mood", "duration_s", "vocal", "theme")},
        "qwen": {"model": settings.qwen_model_id, "port": 9001, "attempts": plan_attempts,
                 "output": {k: plan.get(k) for k in ("title", "theme", "music_tags", "lyrics", "cover_prompt")}},
        "acestep": {"service": "ACE-Step 1.5 XL Turbo", "port": 9007, "seed": spec["music_seed"],
                    "inference_steps": 8, "requested_s": spec["duration_s"],
                    "actual_s": round(actual_s, 1), "attempts": audio_attempts},
        "flux": {"model": settings.flux_model_id, "port": 9006, "seed": spec["cover_seed"],
                 "size": "1024x1024", "prompt": flux_prompt, "attempts": cover_attempts},
    }
    return {"record": record, "provenance": provenance}


def write_doc(entries: list[dict]) -> None:
    lines = [
        "# How the sample songs were generated",
        "",
        "All three samples were generated in advance with the class services only, by",
        "`scripts/generate_samples.py` — the same steps the app runs for a new song.",
        "Nothing third-party is included: titles, lyrics, music and covers are all",
        "AI-generated. The full machine-readable record is `generation_log.json`.",
        "",
        "Steps for each sample:",
        "",
        "1. **Qwen** (port 9001) receives the style, mood, duration, vocal flag and theme",
        "   below, and returns a title, a one-sentence theme, a music caption",
        "   (`music_tags`), original lyrics for vocal songs, and a cover scene",
        "   (prompt: `pipeline.SYSTEM_PLAN_PROMPT`).",
        "2. **ACE-Step** (port 9007) composes the audio from `music_tags` + lyrics with",
        "   the fixed seed shown; the file is checked for playability and duration.",
        "3. **FLUX** (port 9006) paints the cover from the exact prompt shown, built by",
        "   `cover_service.build_cover_prompt`, with the fixed seed shown.",
        "",
        "To regenerate: fill in `.env`, then run",
        "`.venv/bin/python scripts/generate_samples.py --force`. Qwen output can",
        "differ between runs, so a rerun gives new songs; the FLUX seed reproduces a",
        "cover exactly for the same prompt.",
        "",
    ]
    for n, e in enumerate(entries, 1):
        p, r = e["provenance"], e["record"]
        lines += [
            f"## {n}. {r['title']}",
            "",
            f"- **Folder:** `samples/{r['id']}/`",
            f"- **Generated:** {p['generated_at']} (UTC)",
            f"- **Inputs:** style `{p['inputs']['style']}`, mood `{p['inputs']['mood']}`, "
            f"{p['inputs']['duration_s']} s, {'vocal' if p['inputs']['vocal'] else 'instrumental'}",
            f"- **Theme given to Qwen:** {p['inputs']['theme']}",
            f"- **Qwen theme:** {p['qwen']['output']['theme']}",
            f"- **Music caption (`music_tags`):** {p['qwen']['output']['music_tags']}",
            f"- **ACE-Step:** seed `{p['acestep']['seed']}`, {p['acestep']['inference_steps']} steps, "
            f"requested {p['acestep']['requested_s']} s, got {p['acestep']['actual_s']} s",
            f"- **FLUX:** seed `{p['flux']['seed']}`, {p['flux']['size']}",
            f"- **FLUX prompt:** {p['flux']['prompt']}",
            "",
        ]
        if r["lyrics"]:
            lines += ["<details><summary>AI-generated lyrics (Qwen)</summary>", "",
                      "```", r["lyrics"].strip(), "```", "", "</details>", ""]
        else:
            lines += ["- **Lyrics:** none (instrumental)", ""]
    DOC_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Qwen plans only; write nothing")
    parser.add_argument("--force", action="store_true", help="replace existing samples")
    args = parser.parse_args()

    manifest = json.loads(SAMPLES_MANIFEST.read_text(encoding="utf-8")) if SAMPLES_MANIFEST.is_file() else {}
    existing = manifest.get("samples", [])
    if existing and not (args.force or args.dry_run):
        print(f"samples/manifest.json already has {len(existing)} sample(s). "
              "Use --force to replace them.")
        return 1

    qwen, acestep, flux = QwenClient(), AceStepClient(), FluxClient()
    entries = []
    try:
        for spec in SPECS:
            entries.append(generate_one(spec, qwen, acestep, flux, dry_run=args.dry_run))
    except AppError as exc:
        print(f"\nStopped: {exc.user_message} Nothing was added to the manifest.")
        for e in entries:  # discard this run's partial media
            if "record" in e:
                shutil.rmtree(SAMPLES_DIR / e["record"]["id"], ignore_errors=True)
        return 1
    if args.dry_run:
        print("\nDry run: nothing written.")
        return 0

    for old in existing:  # --force: remove the previous samples' media
        shutil.rmtree(SAMPLES_DIR / old["id"], ignore_errors=True)
    manifest["samples"] = [e["record"] for e in entries]
    SAMPLES_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    LOG_PATH.write_text(json.dumps([e["provenance"] for e in entries], ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    write_doc(entries)
    print(f"\nWrote {len(entries)} samples to {SAMPLES_DIR.name}/ "
          f"(manifest.json, generation_log.json, GENERATION.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
