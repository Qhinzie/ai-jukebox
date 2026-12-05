# Area 4 handoff — Integrated AI DJ

Branch: `feat/04-ai-dj` (cut from the Area 2/PR #2 head `3437b36`; merge order
and ground rules posted in issue #6). Status: implemented and verified live
against the real class services on 10/28.

## What was built

1. **`POST /api/dj/script`** (contract v1.2) — `{song_id}` → `200 {script,
   url, cached, note?}`. Synchronous on-demand generation (Qwen :9001 writes,
   Chatterbox :9008 speaks), per-song generation lock (no double-generation
   on the shared services), cached at `runtime/dj/<song_id>.mp3` with a
   **script sidecar** (`<song_id>.json`) so commentary is testable without
   listening. `GET /api/dj/script/<song_id>/audio` serves the clip. Legacy
   `/api/songs/<id>/dj` (+ `dj_audio`) kept as aliases.
2. **Session-scoped freshness** — the DJ clip cache is purged at server boot
   (one fresh commentary per song per session) and on voice change. The
   queue itself is **session-scoped** (in-memory, page lifetime; reload =
   empty) and a **non-destructive playlist** — playing never removes tracks.
3. **Player rework (intro-before-song)** — single `<audio>` element, strict
   sequence: intro → song → next intro…, so speech and music **cannot
   overlap**. Card **▶** = play only that song (no DJ, no auto-advance);
   Queue panel **▶ Play queue** = the DJ show. Prefetch: intros for the next
   two queued songs are generated while the current song plays — transitions
   are instant once warmed. Deterministic transport: **⏮** previous track
   (intro-first, cached so instant), **⏭** next track (one press per track),
   **↺** restart (never navigates), **⏸** play/pause. Queue panel shows the
   playlist with the current track highlighted and survives nothing but the
   session (deliberate). Stale intro fetches are guarded by a token so a
   skip during generation can never hijack the player or the bar.
4. **Commentary quality** — the prompt feeds Qwen the record's real fields:
   title, style, mood, duration, theme, `prompts.music_tags`, and a lyric
   excerpt for vocal songs; word cap enforced in code (default 45);
   `DJ_MAX_TOKENS` / `DJ_TEMPERATURE` / `DJ_MAX_WORDS` in config.
5. **Voice selection** — Default ⇄ Custom selector in the Queue panel
   (reachable before playback; the player bar is transport-only). Custom
   uploads an MP3/WAV/M4A reference; Default resets. `GET /api/dj/voice` →
   `{mode}` survives reloads. Refs stay memory-only; upload purges cached
   clips so the next intro speaks in the new voice. Clone failure falls back
   to the default voice with a `note` surfaced as a toast.
6. **Upload guard** — 1–60 s enforced (stdlib `wave` for WAVs — mutagen's
   WAVE info is None on plain PCM — and mutagen via a named temp file for
   the rest). **m4a/aiff are transcoded to wav via macOS `afconvert`** — the
   speech service silently ignores m4a refs (verified: both inline
   `ref_audio` and voice registration return default-voice audio for m4a,
   no error); where the converter is unavailable, uploads are rejected with
   a clear message instead of failing silently.
7. **Deletion** — `DELETE /api/songs/{id}` removes **generated** songs only
   (UI: 🗑 with confirm on those cards); curated samples are protected
   (400). Cleans runtime files, DJ clips, and the library mirror; frontend
   handles playing/queued/last-played states. No library cap (songs must
   remain available during the session).
8. **Failure handling** — standard error envelope everywhere; a failed intro
   skips the commentary and plays the song (the show continues); failure
   injection hook (`POST /api/test/dj/failing`, `ENABLE_TEST_HOOKS=1`)
   proves the 502 + recovery path in the smoke suite. Also:
   `TEMPLATES_AUTO_RELOAD=True` (multiple areas edit the UI; saves the
   template-cache surprise).

## Files touched

In-area (new): `docs/prompt/04-ai-dj.md`, `docs/handoff/04-ai-dj.md`,
`scripts/smoke_test.py` Part C (DJ + voice + deletion + failure injection).

Shared, minimal (listed per the rules): `app.py` (DJ routes/owner note,
`DELETE /api/songs/{id}`, `GET /api/dj/voice`, test hook, `TEMPLATES_
AUTO_RELOAD`), `static/app.js` (player/queue; the Area 2 create-panel code
paths untouched), `templates/index.html` (queue panel + voice selector +
transport; create panel untouched), `static/style.css` (queue panel, voice
select, danger button, status), `library.py` (`Library.remove`), `config.py`
+ `.env.example` (DJ knobs), `docs/contract.md` (v1.2 changelog + endpoint
rows), `README.md` (DJ section, controls, owner line).

## How to run and test

```bash
cd "MBAX 6418 Assignment 3"
ENABLE_TEST_HOOKS=1 .venv/bin/python app.py          # server
.venv/bin/python scripts/smoke_test.py               # Parts A + B + C
```

The full smoke suite covers services, the Area 1/2 app checks, and the Area
4 checks below. Requires sample songs in the library for the clip checks
(issue #4) and `ENABLE_TEST_HOOKS=1` for failure injection.

## Test table (live, 10/28, real class services)

| # | Input | Expected | Actual | Status |
|---|---|---|---|---|
| 1 | `POST /api/dj/script` (cold, Neon Heartbeat) | 200, script + url, cached:false | 200; 32–34-word intro quoting the theme ("neon night… fading electronic dream") and an actual lyric line ("Static on the radio waves") | **Passed** |
| 2 | Same request again | cached:true, identical script | cached:true, byte-identical script | **Passed** |
| 3 | `GET /api/dj/script/<id>/audio` | audio/mpeg clip | 200, 143 KB mp3 | **Passed** |
| 4 | Script word cap | ≤ DJ_MAX_WORDS (45) | 32–34 words; cap enforced in code | **Passed** |
| 5 | Upload 2 s WAV | accepted; mode→custom | 200 + `{mode:"custom"}` | **Passed** |
| 6 | Upload 61 s WAV | readable 400 | "The reference is 61s long — please upload a 1-60 second clip." | **Passed** |
| 7 | Upload non-audio file | readable 400 | "Could not read the audio file…" | **Passed** |
| 8 | Real m4a (Voice Memos-style, AAC) | accepted + clone active | 200 + `{mode:"custom"}` (auto-transcoded to wav); next intro generated with the clone | **Passed** |
| 9 | Reset voice | mode→default; clips purge | 200 + `{mode:"default"}`; next play regenerates in default | **Passed** |
| 10 | Clone actually clones | output differs from default | Chatterbox probes: default rms 3646/zcr .149 vs registered-clone rms 2502/zcr .180 and inline-ref rms 2296/zcr .128 — audibly distinct | **Passed** |
| 11 | Failure injection (test hook armed) | 502 + retryable envelope | `service_unreachable`, retryable:true; next call recovers 200 | **Passed** |
| 12 | Delete a sample | 400 protected | "Sample songs are part of the required demo set…" | **Passed** |
| 13 | Delete unknown id | 404 | 404 + not_found envelope | **Passed** |
| 14 | Delete a real generated song (30 s, live ACE-Step) | 200; mirror/files cleaned | 200; library back to samples; runtime dir + DJ clips gone; re-delete 404 | **Passed** |
| 15 | Sequencing: intro-before-song, no overlap (browser) | intro → song → intro → song on one element | **Manual (real Chrome gestures, 10/28)**: single `<audio>` element; npTitle cycles "🎙️ DJ intro — X" → "X" with no overlap across full queue sessions. Automated browser attempt (same day): app rendered, all songs queued, Play queue started **intro → music** for the first track, but the headless harness's synthetic clicks grant no user activation, so Chrome's autoplay policy blocks programmatic playback — audible sequencing needs a real gesture, so this row stays manual | **Passed (manual)** |

Regressions: full smoke suite Parts A–C green on the Area 4 branch.

## Notes and deviations

1. **Branch base**: `feat/04-ai-dj` is cut from the PR #2 head — same
   situation Area 2 documented. Our PR opens only after PR #2 merges; we
   then `git merge origin/main` (no force-pushes, per team rule) so the PR
   diff is Area-4-only. See issue #6.
2. **m4a clone**: the speech service silently ignores m4a references (no
   error — verified empirically with both clone mechanisms and waveform
   stats). We transcode m4a/aiff → wav via macOS `afconvert`; on machines
   without it, uploads are rejected with instructions rather than failing
   silently. This also means the UI accepts what it can actually deliver.
3. **Queue persistence removed**: the starter persisted the queue to
   localStorage; the team-debated behavior is now session-scoped (page
   lifetime). Anything relying on queue persistence across reloads must be
   re-checked (flagged in issue #6).
4. **Session-scoped DJ freshness**: clips purge at boot by design — each
   server session generates its own commentary (evidence-friendly; also
   means first play of a session generates visibly). Voice refs are memory-
   only and reset on restart (safeguard, not a bug).
5. **Port 5000**: macOS ControlCenter (AirPlay Receiver) can occupy the
   wildcard `*:5000`; the app binds loopback and co-exists, but the grader
   should use `JUKEBOX_PORT` if port conflicts appear.
6. **Covers**: generated songs show the placeholder until Area 3 lands
   (issue #5) — the player handles `cover_url: null` and never breaks on
   pending covers.
7. **Automated browser check**: attempts to drive the sequencing check
   headlessly are blocked upstream — the harness browser (a) asked for the
   remote-debugging permission and (b) can't unlock Chrome autoplay with
   synthetic clicks (no user activation). Partial signal is still useful
   (intro-before-song fires for the first track), but audible sequencing
   evidence rests on the real-browser manual run.
8. **Word-cap assertion**: smoke Part C asserts the title appears in the
   script — the prompt requires it; tighten the prompt, not the test, if it
   ever flakes.

## What the other areas need from Area 4

- **Lead / Area 5 (samples)**: the three sample songs are the DJ's demo
  material; with an empty manifest the DJ (and the whole app) cannot be
  demonstrated from a fresh checkout (issue #4).
- **Area 2**: nothing internally; the create panel is untouched. Note the
  queue is no longer persisted and the player semantics changed (issue #6).
- **Area 3**: nothing — pending covers are handled (placeholder); once
  covers land, the cards and player bar pick them up automatically via
  `cover_url`.
