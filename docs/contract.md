# AI Jukebox — Shared Contract (Area 1)

This is the stable interface the other areas build on. If you need a
change, open an issue and wait for the backend to bump the version —
never fork the contract silently.

Changelog:
- **v1.3 (Area 3, 2026-10-28):** cover hook implemented — generated songs
  go `cover_status` `pending` → `ready` (`cover_url`
  `/media/<id>/cover.png?v=<ts>`) or `failed` with a readable
  `cover_error`. New record field `cover_error` (string | null).
  `POST /api/songs/{id}/cover/regenerate` implemented (was 501): `202`
  pending; `409` in progress; `404` unknown; `400` for samples. Three
  samples now ship in `samples/manifest.json`.
- **v1.2 (Area 4, 2026-10-28):** `POST /api/dj/script` implemented — body
  `{song_id}` → `200 {script, url, cached, note?}`; audio served at
  `GET /api/dj/script/{song_id}/audio`; legacy `/api/songs/<id>/dj` routes
  stay as aliases. DJ clips are cached under `runtime/dj/` per server
  session (purged at boot and on voice change); voice references stay
  memory-only. Voice references validated 1–60 s at upload (mutagen);
  `GET /api/dj/voice` → `{mode: default|custom}`. Voice refs in m4a/aiff are
  transcoded to wav first (the speech service cannot parse them). Removed
  stubs: none. Added `DELETE /api/songs/{id}` (generated songs only; curated
  samples are protected).
- **v1.1 (Area 2, 2026-10-27):** `POST /api/songs` duration range now
  30–180 s (Area 2 UI range; ACE-Step still allows 10–600); job stage
  labels include the Area 2 stages; new error codes `invalid_plan`,
  `invalid_audio`; generated songs start `cover_status: "pending"` (Area 3
  flips to ready/failed via the cover hook).

---

## 1. Song record

Every song in the library is a JSON object with exactly these fields:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Unique, URL-safe (slug + 6-hex suffix). |
| `title` | string | Display title. |
| `style` | string | Genre/style as entered by the user. |
| `mood` | string | Mood as entered by the user. |
| `duration_s` | int | Requested duration in seconds (30–180; ACE-Step itself allows 10–600). |
| `vocal` | bool | True = song has lyrics/singing. |
| `lyrics` | string \| null | Full lyrics; **null for instrumental**. |
| `theme` | string | Free-text theme; defaults to `style` when not given. |
| `audio_url` | string | Serve-ready path, e.g. `/media/<id>/audio.mp3`. |
| `cover_url` | string \| null | `/media/<id>/cover.png`, or null before a cover exists. |
| `cover_status` | string | `pending` \| `ready` \| `failed` (Area 3 hook surface). |
| `cover_error` | string \| null | Readable reason when `cover_status` is `failed`; otherwise null. |
| `source` | string | `sample` (curated, in git) \| `generated` (runtime). |
| `prompts` | object | `{music_tags, lyrics_prompt, cover_prompt}` — exactly these three string keys (empty string when unused). |
| `seed` | int \| null | Music seed actually used (ACE-Step honors it with `use_random_seed=false`). |
| `created_at` | int | Unix seconds. |

Samples (in `samples/manifest.json`) store the same record minus
`audio_url`/`cover_url` — those are derived: `/samples/<id>/audio.mp3`,
`/samples/<id>/cover.png`.

## 2. Library

- In memory on the server, mirrored to `runtime/library.json`
  (git-ignored). Loaded at startup together with `samples/manifest.json`.
- Generated songs stay available for the whole server session and are
  re-loaded from the mirror on the next boot.
- `GET /api/library` → `{"songs": [ …records… ]}`, newest first.

## 3. Jobs

`GET /api/jobs/{id}` returns:

```json
{
  "id": "…", "type": "song",
  "status": "queued | running | succeeded | failed",
  "stage": "Queued | Writing lyrics | Planning the track | Composing music | Finishing up | …",
  "note": "short progress detail",
  "error": {"code": "…", "user_message": "…", "retryable": true} | null,
  "result": {"song_id": "…", "title": "…", "url": "/media/…"} | null,
  "created_at": 0, "started_at": 0, "finished_at": 0,
  "attempts": 1
}
```

Rules:

- **At most one music job runs at a time** (shared class GPU). Extra jobs
  wait in the queue with status `queued`. Do not raise
  `MAX_CONCURRENT_MUSIC_JOBS` casually.
- `POST /api/jobs/{id}/retry` re-queues a **failed** job with its
  original params and bumps `attempts`. 404 unknown; 409 not failed.
- `error` payloads never contain credentials or internal detail — the
  browser only ever sees `code`, `user_message`, `retryable`.

## 4. API surface

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | GET | Alias of services/status (tooling compat). |
| `/api/services/status` | GET | `{"services": {"qwen": {"name", "ok"}, …}}` — ports 9001/9006/9007/9008, no secrets. |
| `/api/library` | GET | `{"songs": […]}`. |
| `/api/songs` | POST | Validate + create a job. Body: `{style*, mood*, duration_s, vocal, title, theme, seed}` (duration_s 30–180; style/mood required). → `202 {"job_id"}`; `400 {"error": {code:"validation_error", …}}`. |
| `/api/songs/{id}` | DELETE | Area 4 — remove a generated song (curated samples protected → 400). |
| `/api/jobs/{id}` | GET | Job object (above). |
| `/api/jobs/{id}/retry` | POST | `202 {"job_id","status"}` \| 404 \| 409. |
| `/media/<path>` | GET | Runtime media (generated songs, DJ clips). |
| `/samples/<path>` | GET | Sample media. |
| `/api/dj/script` | POST | Area 4 — `{song_id}` → `{script, url, cached, note?}`; generates/returns the DJ intro clip. |
| `/api/dj/script/<song_id>/audio` | GET | The DJ intro clip audio. |
| `/api/dj/voice` | GET | Area 4 — `{mode: "default" \| "custom"}`; active session voice. |
| `/api/songs/{id}/audio` | GET | Legacy alias for audio (use `audio_url`). |
| `/api/songs/{id}/cover` | GET | Legacy alias for cover (use `cover_url`). |
| `/api/songs/{id}/cover/regenerate` | POST | Area 3 — re-run only the cover → `202 {cover_status: "pending"}`; 409 in progress; 400 samples. |

Error envelope everywhere: `{"error": {"code", "user_message", "retryable"}}`.

**Stubs (owner areas fill them in):** none remaining.

**Test-only** (server started with `ENABLE_TEST_HOOKS=1`):
`POST /api/test/jobs/failing` — fake job that fails on attempt 1 and
succeeds on retry; used by `scripts/smoke_test.py`.

## 5. Error codes (error.code values)

`validation_error`, `not_found`, `not_retryable`, `service_timeout`,
`service_unreachable`, `request_failed`, `rate_limited`, `service_error`,
`request_rejected`, `invalid_response`, `empty_response`, `task_failed`,
`invalid_plan`, `invalid_audio` (Area 2), `internal_error`,
`not_implemented`.

## 6. Frontend rules

- The browser never receives credentials and never calls class endpoints.
- Retry must go through `POST /api/jobs/{id}/retry`, not a re-submit of
  the create form.
