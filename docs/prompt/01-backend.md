# 01 — Backend and Integration (Area 1)

Build the backend and integration layer of the AI Jukebox. Other areas
(song generation, cover art, AI DJ, samples/docs) build on top of it, so
stable interfaces matter more than features.

## Stack
- Python 3.11+ with Flask and Uvicorn-free plain threading, and a plain
  HTML/CSS/JavaScript frontend served by the backend with no build step.

## Secrets and configuration
- Credentials live only in `.env` and the local `class-endpoints.txt`.
  Both are git-ignored. Never print, log, or commit credential values;
  refer to them by variable name only.
- `.env.example` covers every variable the app needs (base URLs, model
  IDs, timeouts, ports) with placeholder values — no real values.
- A config module loads `.env` at startup, validates required variables,
  and fails with a clear message naming missing variables (never values).
- Logging redacts Authorization headers and credential-like fields.

## Service clients
- One client per service (qwen, flux, acestep, chatterbox), all
  server-side, built on one shared base with:
  - per-service timeouts (generous for music, ACE-Step is slow);
  - up to 2 retries with backoff, only for timeouts, connection errors,
    429 and 5xx — never retry other 4xx;
  - every failure mapped to an AppError with code, user_message
    (plain language), retryable, and a redacted technical detail for
    logs.
- The Qwen client disables thinking when the server supports it and
  always strips any thinking block from returned text.

## Shared contract (documented in docs/contract.md)
- Song record: id, title, style, mood, duration_s, vocal, lyrics (null
  for instrumental), theme, audio_url, cover_url (nullable),
  cover_status (pending|ready|failed), source (sample|generated),
  prompts {music_tags, lyrics_prompt, cover_prompt}, seed, created_at.
- Library in memory, mirrored to runtime/library.json, loaded at startup
  together with samples/manifest.json; generated songs stay available
  for the whole server session.
- Job system: background jobs with id, type, status (queued|running|
  succeeded|failed), stage (short user-facing label), progress note,
  error {code, user_message, retryable}, result, timestamps. At most 1
  music job runs at a time (shared class GPU); the rest queue.
- API: GET /api/health; GET /api/services/status (checks ports 9001,
  9006, 9007, 9008 without exposing secrets); GET /api/library;
  POST /api/songs (creates a job); GET /api/jobs/{id};
  POST /api/jobs/{id}/retry; static media served from /media
  (runtime files) and /samples (sample files). Clearly marked stubs for
  /api/dj/* (Area 4) and cover generation hooks (Area 3).

## Frontend shell
- A single page with: a services status bar (green/red per service), a
  library list, a create-song panel, a player bar, and a reusable
  status/error component showing job stage, plain-language errors, and a
  Retry button wired to /api/jobs/{id}/retry. The browser never receives
  credentials and never calls class endpoints directly.

## Verification
- scripts/smoke_test.py: for each of the four services, make the
  smallest real request the docs allow; print PASS/FAIL with latency;
  never print secrets. Confirm the status bar, library endpoint, and the
  job retry flow with a fake failing job (ENABLE_TEST_HOOKS=1).
- Run `git log -p --all | grep -nEi "(api[_-]?key|token|secret|password|bearer)"`
  and report any hits.
