# Area 4 — Integrated AI DJ (prompt instructions)

This file is the Area 4 addition to the starter prompt, written as
instructions for the final assembled submission prompt. It is not a
changelog.

---

You own the AI DJ flow of the AI Jukebox. The backend (Area 1, merged)
provides the service clients (`services/*`), `AppError`, the error envelope
`{code, user_message, retryable}`, the job system, the Song record, and the
library, all under `docs/contract.md` (v1.2+). Area 2 (merged) produces the
song records your intros talk about; Area 3 (covers) may lag — the player
must never break on a `cover_status: "pending"` song (placeholder covers are
the designed state). Stay inside your area; keep edits to files outside it
minimal and listed in your handoff.

Your app requests go ONLY to port 9001 (Qwen — commentary text) and port
9008 (Chatterbox — speech). Never call port 9000.

## Player semantics (the required behavior)

- The entire player is client-side: ONE `<audio>` element, strict
  sequencing — **DJ intro, then song, then next intro…** — so speech and
  music never overlap (they cannot: only one source plays at a time).
- **Card ▶** (on a song) plays ONLY that song: no intro, no auto-advance,
  queue untouched; it ends with the bar showing "Playback ended".
- **Queue panel ▶ Play queue** is the DJ show: every queued song is
  introduced before it plays, then the queue auto-advances.
- Transport is deterministic, one action per button: **⏮** previous track
  (intro-first, symmetric with next; the intro is cached from when it
  played), **⏭** next track (the intro and song are ONE unit — one press
  per track), **↺** restart (never navigates), **⏸** play/pause.
- The queue is **session-scoped** (in-memory, page lifetime): a reload
  clears it. It is a non-destructive playlist — playing never removes
  songs; Clear empties it.

## The DJ script endpoint (contract v1.2)

- `POST /api/dj/script` with `{song_id}` → `200 {script, url, cached,
  note?}`; audio at `GET /api/dj/script/{song_id}/audio`. Legacy
  `/api/songs/<id>/dj` (+ `dj_audio`) are aliases — keep them working.
- Generation is synchronous and **cached per server session** at
  `runtime/dj/<song_id>.mp3` with a script sidecar (`<song_id>.json`) so
  commentary is testable without listening. The cache is purged at boot
  (session-scoped freshness: one new commentary per song per session) and
  on voice change (regenerate in the new voice). Idempotent per song:
  concurrent callers must block on a per-song lock, not double-generate —
  the class services are shared across the course.
- Errors use the standard envelope; a failed intro must never stop the
  show — the frontend skips the commentary and plays the song.

## Commentary rules (what "song-specific" means)

Feed Qwen the record's real fields: title, style, mood, duration, theme,
`prompts.music_tags`, and for vocal songs a short lyric excerpt. Ask for
1–3 short spoken sentences under a configured word cap (default 45):
mention the title, reference the theme/mood/music direction, optionally
quote one lyric line. No stage directions, no parentheticals, plain spoken
English. Strip thinking output; clamp the script to the word cap in code.
Knobs in config (`.env`): `DJ_MAX_TOKENS`, `DJ_TEMPERATURE`, `DJ_MAX_WORDS`.

## Voice selection

- A Default ⇄ Custom selector lives in the **Queue panel** (reachable
  before playback; the player bar is transport-only). "Custom" opens the
  file picker; "Default" calls the reset route. `GET /api/dj/voice` →
  `{mode: "default"|"custom"}` so the UI survives reloads.
- Upload guard: references must parse and be 1–60 s (stdlib `wave` for WAVs,
  mutagen for the rest). **The speech service silently ignores m4a/aiff** —
  transcode them to wav first (macOS afconvert) or reject with a clear
  message; never let it fall back to the default voice silently.
- References stay in server memory only (never disk, never the ZIP). If
  cloning fails for any reason, fall back to the default voice for that
  clip and surface a `note` — playback continues.

## Deletion (Area 4 addition)

- `DELETE /api/songs/{id}` removes **generated** songs (UI: 🗑 on those
  cards, with a confirm). Curated samples are protected (400) — they are
  the required demo set. Removing a song cleans its runtime files, its DJ
  clips, and the library mirror; the frontend handles playing/queued
  states. No library size cap — songs must remain available during the
  session.

## Finishing

Record real test results in your handoff (script endpoint cold/cached,
word cap, song-specificity, voice guard accept/reject, failure injection,
deletion rules, and a browser-run sequencing check of intro-before-song
with no overlap). Add `docs/prompt/04-ai-dj.md` (this file) and
`docs/handoff/04-ai-dj.md`. The shipped sample songs are the DJ's demo
material — if `samples/manifest.json` is empty (issue #4), flag it as
critical path in the handoff.
