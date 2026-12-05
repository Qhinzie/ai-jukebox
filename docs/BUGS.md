# Bug & task tracker

## How this list works

- **GitHub Issues are the source of truth.** This table mirrors them; every
  bug/task has an issue, and every row links to it.
- **To report a bug:** 1) open a GitHub issue (repro steps + expected vs
  actual), 2) then add a row here. Never the reverse.
- **Raw secret values never appear here.** Credential findings are
  referenced by file + commit hash only (see `docs/SECURITY_HISTORY_CLEANUP.md`).
- **Status values:** `Open` · `In progress` · `Fixed on branch` · `Merged` ·
  `Needs team decision` · `Owned by teammate` · `Won't fix`.
- `fix commit` is filled when the fixing commit lands on the
  `fix/issues-and-lessons` branch; `test result` when the repro has been run
  against the fix and the outcome recorded (`Passed` / `Failed` /
  `Not yet checked`). No issue is closed by hand — PRs close them when merged.

## Table (one row per issue; open issues, plus recently closed as they happen)

| Issue | Title | Area | Group | Status | Repro (one line) | Fix commit | Test result | Owner |
|---|---|---|---|---|---|---|---|---|
| [#16](https://github.com/the QA lead/ai-jukebox/issues/16) | User-entered song title is replaced by a generated title | song-generation | A | Fixed (merged, PR #25) | Fill Title "Smooth Jazz" + Jazz/Romantic/90 s instrumental → library shows "Velvet Midnight" | PR #25 (merged): the requested title overrides the generated one (pipeline.fetch_plan) — the plan's title is only used when the user left the field empty | Passed 2026-10-31 (API run: title "Smooth Jazz" kept; re-verified "Verification Song" on final main) | the QA lead (fix) |
| [#8](https://github.com/the QA lead/ai-jukebox/issues/8) | FR-1: DJ intro describes the song that just played, not the next | dj-playback | A | Merged | Let two queued tracks play; after track 1 ends the intro describes track 1 | Area 4 (main): playIntro(songId) — intros describe the UPCOMING song | Passed 2026-10-31 (intro at queue head = "🎙️ DJ intro — Amber Path"; after skip = "…— Steamed Glass") | the QA lead (fix, for the player lead) |
| [#9](https://github.com/the QA lead/ai-jukebox/issues/9) | FR-2: Play button re-queues the current song (self-replay) | dj-playback | A | Fixed (merged, PR #26) | Click Play on the playing track → it reappears at head of "Up next" and replays after its end | Area 4 split (playStandalone/playQueue, merged) + PR #26's guard (the player lead's #23 isolation design): playStandalone drops any in-flight show intro (introToken) so the detour can never half-resume the show, and never touches the queue array | Passed 2026-10-31 (queue "2 tracks" unchanged across standalone plays; pulse persists through the detour) | player-DJ lead (design) · the QA lead (build) |
| [#10](https://github.com/the QA lead/ai-jukebox/issues/10) | FR-3: ⏮ never plays the previous song | dj-playback | A | Fixed (merged, PR #26) | Press ⏮ mid-track → restarts the same track, never the previous one | Area 4 (intro-first ⏮, merged) + PR #26 (the player lead's resolution from #23): ⏮/↺ are disabled whenever no show runs (boot, standalone, show end, queue cleared), so the old idle "replay the last song" fallback is gone — end copy is the "N songs are queued" CTA or "Playback ended" | Passed 2026-10-31 (disabled at boot/end/clear; enabled mid-show; ⏮ mid-show → previous track's intro; at the top = restart) | player-DJ lead (design) · the QA lead (build) |
| [#17](https://github.com/the QA lead/ai-jukebox/issues/17) | Reload during a generation loses the job panel; no refresh control | frontend | A | Fixed (merged, PR #25) | Start a 30 s song, reload mid-run → no job panel, finished song absent until another reload | PR #25 (merged): GET /api/jobs + boot-time re-attach of running jobs (panel + polling return after a reload); ↻ Refresh button next to the Library heading (addresses #22's acceptance) | Passed 2026-10-31 (reload mid-generation → panel re-appeared "Composing music…", finished song appeared without another reload, refresh button clicks; re-verified on final main) | the QA lead |
| [#23](https://github.com/the QA lead/ai-jukebox/issues/23) | Standalone card play stops the queued show (Skip/auto-advance stop after it) | dj-playback | A | Fixed (merged, PR #26) | Card ▶ a song with songs queued → song ends or Skip stops the player; the queue never resumes | the player lead's design (PR #26, merged): the standalone detour stays isolated by design — the Play-queue button pulses while songs wait (in-show = off until a queue change), and when a standalone song ends the bar shows "N songs are queued — start the show:" with a live ▶ Play queue button | Passed 2026-10-31 (pulse on during standalone + after enqueue; end → CTA, no auto-promotion; CTA click starts the show; pulse stays off after a show ends; re-verified on final main) | player-DJ lead (design) · the QA lead (build) |
| [#18](https://github.com/the QA lead/ai-jukebox/issues/18) | Docs reference gitignored files absent from the ZIP | docs | A | Fixed on branch | Fresh ZIP install: README pointed at the endpoints handout, the starter-prompt file, and runtime-only media that are not (and cannot be) in the ZIP | See PR #21 (README/handoff reworded; runtime media explicitly labeled not-in-ZIP) | Passed (validate_artifacts green after reword) | the QA lead (with the QA reviewer) |
| [#11](https://github.com/the QA lead/ai-jukebox/issues/11) | FR-4: should Skip (⏭) trigger the DJ intro? | dj-playback | B | Merged | Skip → advances silently today | the player lead's decision (recorded on the issue): in the queued show, Skip plays the upcoming song's intro first — intro + song are one unit; ⏮ likewise intro-first; ↺ is the separate restart. Implemented on main (Area 4); re-verified on this branch incl. the boundary: skipping past the last track shows the end-state CTA, queue intact | Passed 2026-10-31 (skip → "🎙️ DJ intro — Steamed Glass"; skip past last → end state with CTA, "2 tracks" kept) | player-DJ lead (design) · the QA lead (build) |

| [#14](https://github.com/the QA lead/ai-jukebox/issues/14) | FR-7: Merge heads-up + class-key-in-history decision | security | B | **Resolved — history purged (2026-11-01)** | Key value existed in history (`78a486c…`, `ff16395…` and the dead `services.py` fallback on every branch) | Option A executed: fresh mirror clone → `git filter-repo --replace-text` with context-anchored rules (the env/`Bearer`/README-table shapes of the key) → **0 credential contexts remain across all 51 commits × 17 branches** (verified per commit tree + OCR of all 16 media blobs; course-name contexts like `mbax6418`/`MBAX 6418` intact) → all 17 branches force-pushed (`main` now `ff9a78d`); working copy re-cloned | Sweep CLEAN on the new history; follow-ups: GitHub Support cache-clear request + instructor key rotation (messages drafted for the owner to send) | the QA lead (runbook in docs/SECURITY_HISTORY_CLEANUP.md) |
| [#4](https://github.com/the QA lead/ai-jukebox/issues/4) | Critical path: three sample songs must ship in the ZIP | samples | C | Merged | Fresh checkout of main → zero playable songs | the cover-art lead's feat/03 merged to main (3 sample dirs + audio + covers + manifest + GENERATION.md) | Passed 2026-10-31 (live library shows the 3 samples; ZIP check at Step 5) | the cover-art lead (#7 branch carries 3 sample dirs + media) |
| [#5](https://github.com/the QA lead/ai-jukebox/issues/5) | Critical path: cover-art feature unbuilt (hook was a no-op) | cover-art | C | Merged | Generate a song → cover stays `pending` with placeholder SVG forever | the cover-art lead's FLUX hook merged to main; every song gets a cover at request time | Passed 2026-10-31 (15/15 covers ready on the live app) | the cover-art lead (FLUX hook landed on `feat/03-cover-art`) |
| [#7](https://github.com/the QA lead/ai-jukebox/issues/7) | Area 3: cover art & sample songs (tracking; resolves #4, #5) | cover-art | C | Merged | — | feat/03-cover-art merged to main | Passed 2026-10-31 (ship evidence above) | the cover-art lead |
| [#12](https://github.com/the QA lead/ai-jukebox/issues/12) | FR-5: third sample + sample media files + generation docs (Role 3) | samples | C | Merged | 3rd sample song exists on the 03 branch; media files must be in the ZIP | 3rd sample + media on main via feat/03; generation docs in samples/GENERATION.md | Passed 2026-10-31 (3 samples live; ZIP presence re-checked at Step 5) | the cover-art lead |
| [#15](https://github.com/the QA lead/ai-jukebox/issues/15) | Area 5: QA, deployment & documentation (tracking) | docs | C | Merged (PR #24) | — | the QA reviewer's docs branch merged via PR #24: README (usage, architecture, endpoints, .env story), screenshots, test-results table, design judgment & limitations | Passed 2026-10-31 (README renders, 5 screenshots verified, table claims checked; final screenshots 03/07 retaken on the final build) | the QA reviewer |
| [#3](https://github.com/the QA lead/ai-jukebox/issues/3) | Security: class API key hardcoded as default in services.py | security | D | Fixed on branch | `services.py` had a literal key fallback default (line 20 on every branch — dead file, app uses `services/` package) | See PR #21 (default removed; env-only) | Passed (secret sweep tree-clean 2026-10-30) | the QA lead (current files only) |
| [#13](https://github.com/the QA lead/ai-jukebox/issues/13) | FR-6: backend merge pre-checks — key purge + .env loading | backend | D | Fixed on branch | Skeleton files carried the key (services.py, smoke_test script, .env.example, README table); .env loading pending Area 1 merge | See PR #21 (no key default anywhere in current files) | Passed (py_compile + sweep; .env story confirmed by comment) | the QA lead (confirm on merged tree) |
| [#1](https://github.com/the QA lead/ai-jukebox/issues/1) | Area 2: song generation (tracking) | song-generation | E | Done (merged via PR #2) | Closes when PR #2 (feat/02) merges | feat/02 merged; generation pipeline live (Qwen plan → FLUX cover → ACE music; job store + retry) | Passed 2026-10-31 (live generation end-to-end; 20-song library) | the QA lead |
| [#6](https://github.com/the QA lead/ai-jukebox/issues/6) | Merge discipline: Area 4 branch base / merge order (heads-up, no action) | meta | E | Done | Closes when the areas merge in the documented order (01 → 02 → 04 → 03) | Order executed: feat/01 → feat/02 → feat/04 → feat/03 all merged to main | Passed 2026-10-31 (main integration runs; final history check at Step 6) | the player lead |
| [#22](https://github.com/the QA lead/ai-jukebox/issues/22) | Library refresh / reload parity (acceptance for #17) | frontend | A | Fixed (merged with #17, PR #25) | Stale library view until a manual reload | ↻ Refresh button (PR #25) reloads the library + job panel in place | Passed 2026-10-31 (button re-fetches; counts update without reload) | the QA lead |
| [#28](https://github.com/the QA lead/ai-jukebox/issues/28) | DJ show deadlocks on intro: no DJ audio, Skip appears dead (deferred play() never settles) | dj-playback | A | Fixed (merged, PR #30 + PR #31) | Queue songs, press ▶ Play queue, intro never plays; Skip looks dead | PR #30 (the player lead): optimistic play + watchdog (4 s wait state + "▶ Start the music now" + 30 s auto-advance). PR #31: `djProgress()` no longer counts a DEFERRED play (`paused=false` at readyState 0) as progress — without this the watchdog saw "playing" instantly and the stall silently persisted | Passed live 2026-11-01 (wait UI at 4 s, Start click starts the song, 30 s ceiling auto-advances with toast, Skip advances through a 3-song queue; audio-driven flows re-checked in the final ZIP test) | player-DJ lead (PR #30) · the QA lead (PR #31) |
| [#2](https://github.com/the QA lead/ai-jukebox/issues/2) | Duplicate of #1 (Area 2 tracking) | meta | E | Not planned — duplicate | — | Superseded by the #1 row; feat/01 + feat/02 merged either way | Closed as duplicate of #1 (comment drafted; Step 6) | None — closed without code |

Groups: **A** fix now on this branch · **B** team decision needed · **C** owned by a teammate with active work · **D** security/history — current files only, no history rewrite · **E** tracking/meta — closes when its work merges.

## Decisions waiting on the team (group B)

- **#11 — should Skip (⏭) trigger the DJ intro?** Options: (a) keep skip
  silent (current behavior, QA documents it), or (b) play the intro for the
  upcoming song on skip. *Recommendation: (b)* — the assignment says "the
  queue must advance automatically, with DJ speech and music playing in
  sequence"; skipping is an advance, and silence on skip feels like a
  missed beat to a listener. Implementing (b) is a one-line change in the
  same skip path. QA will document whichever the team picks.
- **#14 — class key in history.** Options: (i) purge history after the area
  PRs merge (rewrite invalidates every open PR; runbook is ready in
  `docs/SECURITY_HISTORY_CLEANUP.md`; requires a GitHub support ticket and
  every collaborator re-clone), (ii) purge + key rotation first (instructor
  coordination; the leaked value is only neutralized after rotation),
  (iii) ship as-is with the leak documented. *Recommendation: (i)+(ii)*:
  rotate with the instructor, purge AFTER merges, BEFORE the ZIP; until
  then fix only current files (this branch deletes the dead `services.py`).
  Never rewrite history from a working branch.

## Known limitations (accepted, not bug-tracked)

- **Cover lettering on photoreal signed/neon themes** — negations are
  stripped before FLUX (A/B-tested), so "no text on the sign" can still
  leave garbled sign lettering on some themes. Documented and accepted
  for Area 3 (#7 comment; handoff).
- **Queue is session-scoped** — reloading the page empties the queue by
  design (Area 4 handoff). Job progress and finished-song refresh are
  covered by #17.
- **Voice-clip cache purges on boot or voice change** — uploaded DJ voice
  clips are runtime-only by design (#8 onward unaffected).
- **Headless/automation browsers cannot hear audio** — Chrome autoplay
  policy blocks programmatic playback; manual QA must use a real click
  (documented in every e2e runbook).
