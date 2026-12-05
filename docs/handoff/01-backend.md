# Area 1 handoff — Backend and Integration

**Branch:** `feat/01-backend-integration` (based on `main`, created from
`origin/build/ai-jukebox`). **Owner:** Area 1. **Status:** ready for review.

## What was built

The repo already contained a working full-stack Flask skeleton (one commit on
`build/ai-jukebox`). Area 1 kept its stack and reworked it onto the stable
contract below:

| Piece | Files |
|---|---|
| Config + secret protection | `config.py`, `.env.example`, `.gitignore` |
| Redacting logging | `logging_conf.py` |
| Service clients (one per service, shared retrying base) | `services/` (`base.py`, `qwen.py`, `flux.py`, `acestep.py`, `chatterbox.py`, `errors.py`) |
| Library (in-memory + `runtime/library.json` mirror + `samples/manifest.json`) | `library.py` |
| Job system (queued/running/succeeded/failed, 1 music job at a time, retry) | `jobs.py` |
| Song pipeline (Qwen plan → FLUX cover → ACE-Step music → library) | `pipeline.py` |
| API + frontend shell | `app.py`, `templates/index.html`, `static/app.js` |
| Prompt files + assembler | `docs/prompt/` (00 verbatim starter, 01-backend, README), `scripts/assemble_prompt.py` |
| Contract + service docs | `docs/contract.md`, `docs/services.md` |
| Smoke test | `scripts/smoke_test.py` |

Key decisions:

- **Kept the working pipeline** (approved): `POST /api/songs` creates a real
  generation job instead of being an empty stub; the job system, contract
  schema, and error envelope are the stable surface Area 2 builds on.
- **Demo songs removed from git** (approved): the two class-generated songs now
  live in the git-ignored `runtime/` (library mirror re-seeded locally). Also
  deleted from the repo: the old `library/` tree.
- **Credential hygiene**: the class key is gone from all tracked files — it
  comes from `.env` only; `config.validate()` refuses to start with a missing
  or placeholder value; log records redact Authorization/credential fields.
- **Hardcoded defaults removed**: base URLs/model ids are required env vars
  (placeholders in `.env.example`); timeouts and ports are configurable.
- Duration floor raised 5 s → 10 s to match the ACE-Step documented range
  (10–600 s).

## How to run (exact commands)

```bash
python3.11 -m venv .venv      # Python 3.10+ required (macOS python3 is 3.9)
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env          # set CLASS_API_KEY; model IDs and base URLs are preset
ENABLE_TEST_HOOKS=1 .venv/bin/python app.py     # terminal 1
.venv/bin/python scripts/smoke_test.py          # terminal 2 (parts A + B)
```

(`ENABLE_TEST_HOOKS=1` is only needed for the retry-flow check; normal runs
leave it unset/0.)

## How the other areas should use this

- **Contract:** read `docs/contract.md` first — song record, job shape,
  endpoint table, error envelope, concurrency rule (max 1 music job).
- **Clients:** `from services import QwenClient, FluxClient, AceStepClient,
  ChatterboxClient` — all server-side; every failure is an `AppError` with
  `code`, `user_message` (safe to show), `retryable`, `detail` (log-only).
- **Jobs:** create work with `jobs.create(type, params, stage, note)`; the
  payload returned by the handler becomes `job.result`.
- **Media URLs** come from the song record (`audio_url`, `cover_url`) — do not
  hardcode `/api/songs/<id>/audio`.
- **Area 3:** cover hooks — stub `POST /api/songs/{id}/cover/regenerate`
  (501) + `cover_status` field on the record.
- **Area 4:** DJ routes are interim under `/api/dj/*`; `POST /api/dj/script`
  is the marked stub. Voice references stay in server memory only.
- **Samples:** put curated songs in `samples/` and list them in
  `samples/manifest.json` (record schema without the URL fields).

## Test table — verified live on 2026-10-27 (~00:05 local)

| # | Input | Expected | Actual | Status |
|---|---|---|---|---|
| 1 | Qwen probe: tiny chat (9001) | 200, non-empty text | `OK` in 0.4 s | Passed |
| 2 | FLUX probe: 512×512 image (9006) | PNG bytes > 1 KB | 787,271 B in 1.1 s | Passed |
| 3 | ACE-Step probe: 10 s song, seed 12345 (9007) | audio bytes > 1 KB | 160,940 B in 5.3 s | Passed |
| 4 | Chatterbox probe: short speech (9008) | audio bytes > 500 B | 33,836 B in 1.1 s | Passed |
| 5 | GET /api/services/status | 4 services ok | all true | Passed |
| 6 | GET /api/library | 200 + record list | 2 (demo) then 4 after tests | Passed |
| 7 | POST /api/songs, missing mood | 400 validation envelope | `validation_error` + message | Passed |
| 8 | GET /api/jobs/nonexistent | 404 envelope | `not_found` | Passed |
| 9 | POST /api/test/jobs/failing | job fails, retryable error | failed, `retryable: true`, user_message set | Passed |
| 10 | POST /api/jobs/{id}/retry (failed job) | 202, re-queued | attempts 1 → 2, then succeeded | Passed |
| 11 | POST /api/jobs/{id}/retry (succeeded job) | 409 | `not_retryable` | Passed |
| 12 | Two songs fired back-to-back | no concurrent running jobs | never two running (1 worker) | Passed |
| 13 | Vocal song generation (10 s, seed 777) | record in library w/ lyrics | `queue-test-one-54ab2f`, lyrics written | Passed |
| 14 | Instrumental song generation (10 s, seed 778) | record, lyrics null | `queue-test-two-741ff1`, lyrics null | Passed |
| 15 | GET /media/{id}/audio.mp3 | 200 audio/mpeg | 160,940 B | Passed |
| 16 | GET /media/{id}/cover.png | 200 image/png | 3,147,861 B | Passed |
| 17 | runtime/library.json mirror | grows with generated songs | 2 → 4 records | Passed |
| 18 | DJ intro for demo song | clip URL + audio | 145,964 B mp3 | Passed |
| 19 | Secret scan: `git log -p --all` anchored grep | no real values in new commits | clean (see known issues) | Passed |

## Credential audit (requested)

The class key value appears in exactly one commit:
`78a486c8c4b2147c1878e44cd277c5b5252db414` — the repo's only skeleton commit
(date: 2026-10-25, author the owner). Files in that commit:

- `.env.example` — `CLASS_API_KEY` literal
- `services.py` — hardcoded default in `os.environ.get(..., "…")`
- `scripts/smoke_test.py` — `Authorization: Bearer …` literal
- `README.md` — config table default value

Action taken: all four occurrences removed from working files (verified by
anchored grep of `git diff` and the new tree); history is **not** rewritten —
the value remains retrievable from commit `78a486c` (and the remote). The team
should rotate/replace the class key per the assignment's key-rotation plan.

## Known issues / notes

- **Key in history**: see audit above. Do not rewrite history without the
  whole team's sign-off; replace the class key at the source first.
- Verification songs (`queue-test-one-54ab2f`, `queue-test-two-741ff1`) and the
  two migrated demo songs live only in the local git-ignored `runtime/` — they
  are not part of the PR.
- `POST /api/songs` clamps duration to 10–180 s (docs-compliant); the UI slider
  is 10–120 s.
- The interim DJ clip generation (`/api/songs/{id}/dj`) is synchronous and can
  take ~30–60 s on first request; Area 4 should move it off the request path.
- FLUX 1024×1024 covers came back byte-identical in size across different
  prompts (3,147,861 B); md5 differs per song, so images are distinct — the
  size regularity appears to be a class-server quirk, not a bug here.

## Next steps

1. Review this PR (Area 1) — owner: the owner.
2. Area 2: full create-song form on top of `POST /api/songs` + job polling;
   sample curation via `samples/manifest.json`.
3. Area 3: cover hooks (replace the 501 stub) using `cover_status`.
4. Area 4: AI DJ on `/api/dj/*` (replace the interim routes).
5. Lead: `python scripts/assemble_prompt.py` re-assembles the area prompts (the original assignment brief is not included).
