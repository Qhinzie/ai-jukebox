# Area 2 handoff — Custom song generation

Branch: `feat/02-song-generation` (from the Area 1 head; **see note 1**).
Status: implemented and verified live (all five STEP-6 tests pass).

## What was built

The custom song-generation flow on top of the Area 1 backend:

1. **Create panel** (`templates/index.html`, `static/app.js`) — style and
   mood preset dropdowns (8 / 7 options) **plus** custom text fields
   (custom wins when filled in), duration slider **30–180 s (default 60)**
   with an expected-wait hint, vocal/instrumental toggle, optional theme
   field (max 200 chars), optional title.
2. **Server-side validation** (`app.py` `POST /api/songs`) — style/mood
   required, title ≤ 60, theme ≤ 200, duration 30–180; every rejection is a
   400 with the standard error envelope and a readable message.
3. **Qwen plan step** (`pipeline.py:fetch_plan`) — strict JSON plan
   `{title, theme, music_tags, lyrics (vocal only), cover_prompt}` via the
   Area 1 `QwenClient` (thinking disabled + stripped); parsed/validated;
   **one repair retry** on malformed JSON; final failure = retryable
   `AppError("invalid_plan", …)`.
4. **ACE-Step step** (`pipeline.py:run_song_job`) — `prompt` = the plan's
   `music_tags` caption, lyrics empty for instrumentals (the documented way;
   no dedicated flag), random seed recorded with `use_random_seed: false`.
   **Mutagen playability check** (new dependency `mutagen>=1.45`):
   non-zero file + duration within tolerance (|actual−requested| ≤ max(15 s,
   25%)) → `AppError("invalid_audio", retryable)` otherwise.
5. **Job stages** — "Writing lyrics" / "Planning the track" → "Composing
   music" → "Finishing up"; **elapsed time shown while composing**
   (client-side from `job.started_at`).
6. **Library** — record with `source: "generated"`, `prompts{music_tags,
   lyrics_prompt, cover_prompt}`, `seed`; added, immediately playable.
   `cover_service.request_cover(record)` hook called at the end — **no-op
   until Area 3**; songs start `cover_status: "pending"`, `cover_url: null`
   and the UI shows a 🎵 placeholder cover (no 404s). The song never waits
   on the cover.
7. **Stage-level retry** — the Qwen plan and song id are cached in the
   job's in-memory params (never exposed via the API, verified: the job
   payload has no `params` field). A Retry after a music-stage failure
   reuses the lyrics and re-runs only the failed stage.

## Files touched

In-area:
- `pipeline.py` — rewritten song pipeline (Area 2 flow), `cover_service.py`
  — new cover hook integration point.

New / added:
- `cover_service.py` (new), `scripts/test_song_flow.py` (new, reusable
  API-level harness), `docs/prompt/02-song-generation.md`,
  `docs/handoff/02-song-generation.md`.

Outside-area, minimal (listed per the rules):
- `app.py` — create-endpoint validation (30–180, theme ≤ 200) + pipeline
  wiring (FLUX no longer in the song pipeline — covers moved to Area 3's
  hook; ~10 lines).
- `templates/index.html`, `static/app.js` — the create panel, elapsed
  display, placeholder cover logic (Area 2's UI surface; no changes to the
  player/queue/DJ code paths).
- `requirements.txt` — added `mutagen>=1.45`.
- `docs/contract.md` — documented the changes this area introduced
  (duration range, stage labels, `invalid_plan`/`invalid_audio` codes,
  `cover_status` lifecycle; see the changelog in the contract).
- `docs/services.md` — ACE-Step caption/instrumental notes verified live.
- `README.md` — feature description sync (presets, theme, cover pending).
- `docs/prompt/README.md` — 02 row.

Untouched: `jobs.py`, `library.py`, `services/*`, `scripts/smoke_test.py`,
`config.py`, `logging_conf.py` (smoke suite still passes unmodified).

## How to run and test

```bash
cd "MBAX 6418 Assignment #3"
ENABLE_TEST_HOOKS=1 .venv/bin/python app.py        # server
.venv/bin/python scripts/smoke_test.py             # Area 1 suite (regression)
.venv/bin/python scripts/test_song_flow.py         # Area 2 quick flow (30 s vocal)
.venv/bin/python scripts/test_song_flow.py longest # 180 s instrumental
```

The create form is at http://127.0.0.1:5000 (🎛️ Generate song); progress,
elapsed time, and Retry appear in the card while a job runs. Retry on a
failed card re-runs only the failed stage (watch the stage label jump
straight to "Composing music" after a music failure).

## Test table (live, 2026-10-27, real class services)

| # | Input | Expected | Actual | Status |
|---|---|---|---|---|
| 1 | Vocal, pop, happy, 60 s ("Sunlight Parade", theme: farmers market, seed 1001) | Playable audio, lyrics shown, song in library | Succeeded in 20 s; real audio 60.0 s (mutagen); lyrics 340 chars; record `cover_status: pending`; `/media` serves audio/mpeg | **Passed** |
| 2 | Instrumental, lo-fi, calm, 30 s ("Rain Check", seed 1002) | Playable audio, no lyrics | Succeeded in 12 s; real audio 30.0 s; `lyrics: null`; stage label was "Planning the track" | **Passed** |
| 3 | Longest UI duration: electronic, dark, 180 s ("Deep Field", seed 1003) | Completes or readable failure | Succeeded in 20 s; real audio 180.0 s (2.9 MB, tolerance 180±45 s) | **Passed** |
| 4 | ACE-Step URL → closed port (server on :5001 with env override; Qwen still fine) | Readable retryable error; Retry reruns only the failed stage; working after restore | Attempt 1: failed, `service_unreachable`, user_message "The music service is unreachable right now. Try again in a moment."; stages Writing lyrics → Composing music. Retry: `attempts: 2`, stages started at **Composing music** (plan reused — lyrics kept). After restoring the URL on a fresh server, the same request ("Phoenix Rise", seed 3002) succeeded in 17 s | **Passed** |
| 5 | Two songs back to back (jazz/calm instrumental + folk/happy vocal, 30 s each, seeds 2001/2002) | Both complete, queue respected | Both succeeded; polling never observed two jobs `running` at once | **Passed** |

Regressions: full Area 1 smoke suite (`scripts/smoke_test.py`) — **ALL
CHECKS PASSED** on the Area 2 code (10 library songs, retry flow, 400
envelopes). All 8 generated songs listed with `cover_status: pending` and
placeholder covers; the 2 migrated demo songs keep their real covers.

## Notes and deviations

1. **Branch base**: the prompt says Area 1 is merged to main; at start it
   was **not** on `origin/main` (still `78a486c` skeleton; the Area 1
   commits are local-only, awaiting Area 1's push/merge). `feat/02-song-
   generation` therefore branches from the Area 1 head so the code builds
   on the real backend. When both PRs merge, merge order: Area 1 first.
2. **Audio path**: the prompt suggests `runtime/media/songs/{song_id}.<ext>`;
   I kept the Area 1 contract layout `runtime/<song_id>/audio.mp3` so
   `/media/<id>/audio.mp3`, the library `audio_url`, and Area 4's player
   keep working without layout changes.
3. **Retry across restarts**: jobs are in-memory (Area 1 decision). A
   server restart wipes failed jobs, so "working Retry after restoring"
   was verified in-session and re-verified with a fresh request after
   restore (see test 4).
4. **Covers**: the Area 1 pipeline generated covers inline with FLUX; the
   Area 2 flow deliberately does **not** (Area 3 owns covers per the area
   plan). Songs are fully playable with a placeholder cover until Area 3
   merges and its hook fills them in.
5. **Contract changes** (documented in `docs/contract.md`): duration range
   10–180 → 30–180 for `/api/songs`; job stage labels; new error codes
   `invalid_plan`, `invalid_audio`; `cover_status` lifecycle note.
6. **Known issue to verify by listening**: vocal clarity/timing was not
   auditioned — the generated songs are on disk under `runtime/`
   (`sunlight-parade-…`, `queue-b-…`, `phoenix-rise-…` etc.) for the lead
   to listen to.

## What Areas 3 and 4 need from Area 2

- **Area 3 (covers)**: implement the no-op hook — call the image service
  with `record["prompts"]["cover_prompt"]` (never contains text/logos/real
  people), write `runtime/<song_id>/cover.png`, then flip the record:
  `cover_status: "pending" → "ready"` and set `cover_url` (add a small
  `library.update_cover(id, url, status)` helper — nothing exists yet;
  Area 3 may add it). `services/flux.py` is ready and proven. Songs may
  arrive with `cover_prompt: ""` — fall back to a style/mood-derived
  prompt. The `POST /api/songs/{id}/cover/regenerate` stub stays with
  Area 3.
- **Area 4 (DJ)**: no dependencies on Area 2 internals; the job stage
  labels changed (above) and elapsed time is computed client-side from
  `started_at` — both already exposed by the job payload. Song records now
  default to `cover_status: "pending"`; if the DJ UI draws song covers,
  handle null `cover_url` (the card already does).
