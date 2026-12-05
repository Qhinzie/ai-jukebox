# Area 3 handoff — Cover art and sample songs

Branch: `feat/03-cover-art` (cut from the Area 4 head `4df8d80`, which
contains Areas 1, 2 and 4). Owner: the cover-art lead. Status: implemented and verified
live against the real class services on 10/28.

## What was built

1. **Cover generation** (`cover_service.py`) — `request_cover(record)`
   returns immediately and paints the cover on a background thread: FLUX
   (port 9006) → `runtime/<id>/cover.png` → `cover_status: "ready"` with
   `cover_url: /media/<id>/cover.png?v=<ts>`, or `"failed"` with a readable
   `cover_error`. One FLUX call at a time (semaphore); a song can't have two
   covers in flight; pending covers resume at startup; a song deleted
   mid-cover leaves no files behind. Wired up in `app.py` with
   `cover_service.init(library, flux)`.
2. **Cover prompt** (`build_cover_prompt`) — Qwen's scene + theme + style +
   mood in a painterly, wordless template; "no text"-style phrases are
   stripped first. Wording chosen by a same-seed A/B test against live FLUX
   (`docs/evidence/03-cover-art/`).
3. **Regenerate** — `POST /api/songs/{id}/cover/regenerate` (was a 501
   stub): `202` pending; `409` in progress; `404` unknown; `400` sample.
4. **UI** — "Painting cover…" overlay while pending; readable error + **↻
   Retry cover** when failed; the library re-polls every 3 s while any cover
   is pending; the player bar uses the same cover logic (it previously
   showed a broken image for songs without a cover).
5. **Samples** — three AI-generated samples in `samples/` (Golden Hour
   Groove, Steamed Glass, Amber Path) made by `scripts/generate_samples.py`,
   with full provenance in `samples/GENERATION.md` and
   `samples/generation_log.json`.

## Files touched

In-area: `cover_service.py`, `scripts/generate_samples.py`,
`scripts/test_cover_flow.py`, `samples/*`, `docs/evidence/03-cover-art/*`,
`docs/prompt/03-cover-art.md`, this file.

Shared, minimal:
- `app.py` — `cover_service.init(...)` at startup; the regenerate route
  replaces the 501 stub.
- `library.py` — `Library.update()`; `cover_error` added to the record
  fields (default `null`).
- `static/app.js`, `static/style.css` — cover overlay, Retry, re-polling,
  shared `coverSrc()` for cards and player bar. Create panel and player
  logic untouched.
- `pipeline.py` (**Area 2 — please review**) — only the `cover_prompt` rule
  in `SYSTEM_PLAN_PROMPT` (ask for a scene without text-bearing objects)
  and three comments that referred to the old no-op hook.
- `services/flux.py` (**Area 1**) — optional `seed` argument; default
  behavior unchanged.
- `docs/contract.md` — v1.3 changelog, `cover_error` row, regenerate
  endpoint row (stub removed). `README.md` — cover-art usage paragraph.

## How to run and test

```bash
.venv/bin/python scripts/test_cover_flow.py              # offline, fake FLUX, no credentials
.venv/bin/python scripts/generate_samples.py --dry-run   # Qwen plans only (needs .env)
.venv/bin/python scripts/generate_samples.py --force     # regenerate all samples (needs .env)
```

Requires Python 3.10+ (the shared code uses `X | None` type hints; macOS's
built-in Python 3.9 fails at import).

## Test table (10/28)

| # | Input | Expected | Actual | Status |
|---|---|---|---|---|
| 1 | Offline suite `scripts/test_cover_flow.py` (fake FLUX) | All checks pass | 15/15 pass: ready + served, prompt contents, failure with readable error, song still playable, regenerate 202/409/404/400, retry recovers, serialized FLUX calls, delete mid-cover, resume at startup | **Passed** |
| 2 | Live FLUX request with a built prompt | Valid PNG matching the prompt | 1024×1024 PNG, 3 MB, 6.3 s, matched the prompt | **Passed** |
| 3 | New song in the app: lo-fi / calm / 30 s / instrumental / "a rainy afternoon in a quiet bookshop" | Song added; cover arrives without blocking it | "Shelf Dust & Rain": song in ~11 s, cover ready ~2 s later (book by a rainy window) | **Passed** |
| 4 | Card + player bar for that song (browser) | Correct cover on both | Both show it | **Passed** |
| 5 | Regenerate that cover, then again at once | 202, then 409; new image | 202; 409 "A cover is already being painted for this song."; new image ~2 s later, shown after reload (cache-busted URL) | **Passed** |
| 6 | FLUX unreachable (dead port) on a pending song (browser) | Readable error + Retry; Retry re-runs only the cover | "The cover art service is unreachable right now. Try again in a moment." + ↻ Retry cover; Retry → 202, failed again (port still dead) | **Passed** |
| 7 | Stray lettering: 3 text-prone themes, 2 seeds, several wordings | Final wording reduces lettering | Final wording + clean scene: 0 of 6 with lettering (was text on most) | **Passed** |
| 8 | Same, through the app after the fix (jazz club, record store, neon signs) | Few or no letters | 2 of 3 clean; the "neon signs" theme still got glyphs | **Partial** — see limitation |
| 9 | Samples in the app | 3 samples load, play, show covers; protected | All 3 serve audio + cover; delete → 400; cover regenerate → 400 | **Passed** |
| 10 | DJ intro for a sample (Area 4 endpoint) | Song-specific intro | 200 in 3 s, quoting Amber Path's lyrics | **Passed** |

Not tested: a live FLUX outage *during* a real song (row 6 used a dead
port); covers for vocal songs through the app UI (same code path; the vocal
samples' covers were made by the script).

## Notes and limitations

1. **Lettering is reduced, not eliminated.** When the user's own theme asks
   for signs, Qwen still includes them and FLUX writes on them (row 8).
   Users can press Retry for a new image; the sample themes avoid signs.
2. **A first sample run was discarded** (a brand-like car logo; text-like
   scribbles on a book). See `docs/evidence/03-cover-art/README.md` §5.
3. **Cover size**: FLUX returns uncompressed 1024×1024 PNGs (~3 MB each);
   `samples/` is ~12 MB in git. Acceptable, but worth knowing for the ZIP.
4. **Out-of-band regenerate**: an open page refreshes its covers only while
   it knows a cover is pending. The in-app Retry starts that; a regenerate
   triggered from outside the page needs a reload to show.
5. **Branch base**: cut from the Area 4 head, so open the PR after PR #2 and
   the Area 4 PR merge, then `git merge origin/main` (no force-pushes).

## What the other areas need from Area 3

- **Area 2**: review the one-rule change to `SYSTEM_PLAN_PROMPT`.
- **Area 4**: nothing — the player already reads `cover_url`; samples now
  exist for DJ testing (issue #4).
- **Area 5 (README/QA)**: samples are in place for the fresh-install test;
  mention Python 3.10+ in setup; `samples/GENERATION.md` answers the
  "sample generation" grading item.
