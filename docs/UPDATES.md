# AI Jukebox — update log

Dated entries only; earlier entries are never edited. Appended by whoever
lands significant checks, gates, or cross-area work.

---

## 2026-10-31 — Final close-out: fixes, Area-5 docs merged, R16 shipped, CI fixed

Final close-out on the merged app. All A-group issues either fixed on
`release/final-submission` (PR #25: #16 title override, #17 reload job
re-attach + Refresh) or fixed per **the player lead's design from #23** (PR #26:
#23 pulse + end-state CTA, no auto-promotion; #10 ⏮/↺ in-show only; #9
full-detour guard; #11 decision recorded) — playback FRs re-verified
live with queue-state snapshots (intro-first navigation, queue-count
invariants, boundary behavior).

- **Area 5 merged** — PR #24 (the QA reviewer): README with screenshots, test
  results, design judgment + limitations (resolves #15). All 5
  screenshots verified loadable; the README's claims re-verified
  against evidence files (check_claims).
- **R16 shipped** — `assemble_prompt.py` assembled the area prompts into
  a single final prompt (the original assignment brief was verified
  verbatim before it was excluded from this portfolio copy — assignment
  brief not included).
- **CI fixed** — the gitleaks-action step crashed at startup for lack
  of a `checks` permission and with an unsupported input;
  `.github/workflows/checks.yml` fixed on both open PRs (gates now
  green).
- Still scheduled: **#14 history purge** (after PRs #24/#25/#26 are in
  main and the team has pulled), final ZIP test, default-branch switch
  to `main` (the owner), branch cleanup, and the release PR.

---

## 2026-10-30 — Lessons gates (Assign-2 mistakes, issue "Apply lessons gates to Assignment 3")

What was checked and added: `chore/lessons-gates` (from `main`).

### 1. Results table

| Lesson | Check | Result | Issue |
|---|---|---|---|
| 1. Validate the artifact, not the copy | XML/SVG + JSON well-formedness on the merged tree (2 JSON, 0 XML/SVG present) | **Passed** | — |
| 1 | Markdown fence pairing, README + docs render via GitHub `/markdown` (no raw text, no tagged closers) | **Passed** | — |
| 1 | Local references in README.md + docs/ resolve (183 refs; 19 git-ignored-ref warnings, expected) | **Passed** | #17 |
| 1 | `scripts/check_claims.py`: samples vs manifest vs README, durations (UI/pipeline/README all 30–180/60), ports (9001/9006/9007/9008 wired + documented), handoff test-table verdicts | **Passed** | — |
| 1 | Sample songs playable (mutagen) + matching covers: 3/3 | **Passed** | — |
| 2. Test the fresh-eyes path | `git archive` build, empty `runtime/`, brand-new browser profile: exactly 3 samples, titles + covers shown | **Passed** | — |
| 2 | DJ show from fresh state (queue 2, play: intro metadata → song, no overlap) | **Passed** (audio needs a real browser gesture — headless autoplay policy) | — |
| 2 | Job progress after page RELOAD mid-generation; library update without reload; a lightweight refresh control | **Failed** — job panel does not resume after reload, finished songs need a reload to appear, no refresh control exists | #18 |
| 2 | `scripts/e2e_fresh_eyes.py` automated gate from empty state | **Passed** (10/10 automated checks; manual browser checklist printed) | — |
| 3. Secrets scope means everything in the repo, in every format | gitleaks, full history, all branches | **Passed** (no leaks found; rule scanners cannot see short shared keys — see next row) | — |
| 3 | Exact-value sweep (`scripts/secret_sweep.py`) over working trees + full history + office text + OCR of all 9 images (macOS Vision) | **Failed** — class key found (locations only): original leak `78a486c` (services.py, line 20; .env.example, line 5; scripts/smoke_test.py, line 54; README.md, line 69); re-introduced `ff16395` (services.py, line 47; .env.example, line 6; README.md, line 72); dead tracked services.py line 20 on every branch incl. the merged preview. Images/office: clean | #3 (comment), #14 |
| 3 | Course materials (slides/PDFs/endpoint files) in the repo | **Passed** — none in any commit | — |

### 2. Files added

- `.github/workflows/checks.yml` — free GitHub Actions gate on every PR:
  checkout with `fetch-depth: 0` → `validate_artifacts.py` → `check_claims.py`
  → gitleaks over full history (redacted). No secrets required; gitleaks
  intentionally never runs in CI with the .env.
- `scripts/validate_artifacts.py` — XML/SVG (ElementTree) + JSON parse,
  code-fence pairing with tagged-closer detection, and local-reference
  resolution for README.md + docs/ (doc-dir → repo-root → known top dirs;
  git-ignored and upstream refs become WARN, not FAIL).
- `scripts/check_claims.py` — numbers in docs vs real files: sample count
  and playability (mutagen) + covers, duration ranges (README vs UI slider
  vs pipeline/server constants — skips the 1–60 s DJ voice-clip claim),
  service ports wired vs documented, handoff test-table verdict words.
- `scripts/secret_sweep.py` — LOCAL-ONLY exact-value sweep (needs `.env`,
  never prints values): working tree, full history (`git grep` per commit),
  office text (docx/pptx via zipfile, pdf via pdftotext/strings), image OCR
  via `scripts/ocr_text.swift` (macOS Vision). Short values only reported
  with a credential-ish context on the line; keyish `.env` keys get full
  reporting; `.env` itself and non-credential keys are skipped.
- `scripts/ocr_text.swift` — Vision OCR per image, prints `path\tline`.
- `scripts/e2e_fresh_eyes.py` — fresh-eyes gate: server from empty state,
  exactly-the-samples assertion, playable audio + covers served, DJ script
  generation, fake-job fail→retry→succeed lifecycle (needs
  `ENABLE_TEST_HOOKS=1`), plus a printed manual browser checklist for the
  autoplay/audio parts that need real gestures.
- `docs/UPDATES.md` — this log (new).
- `docs/SECURITY_HISTORY_CLEANUP.md` — PLANNED cleanup runbook (mirror
  clone → filter-repo → first-changed-commit record → force-push →
  GitHub support ticket → collaborators re-clone → rotate key first).
- `docs/handoff/05-samples-docs-qa.md` — points the Area 5 owner at this
  entry.

### 3. Pre-submission gates (run before the final ZIP)

1. **CI green** on the merged `main` after the area PRs merge:
   `validate_artifacts`, `check_claims`, gitleaks.
2. **`secret_sweep.py` clean** (fresh `.env`, `--history --office --images`)
   after the history decision (issue #14) — planned rotation + purge per
   `docs/SECURITY_HISTORY_CLEANUP.md`; at minimum the dead `services.py`
   must be deleted and `main`'s `.env.example` fixed.
3. **Fresh-eyes test passed** on the extracted GitHub ZIP: rebuild with
   `git archive` → empty `runtime/` → `e2e_fresh_eyes.py` green → the
   manual browser checklist done in a real browser with a real click.
4. **README rendered on GitHub** (no raw text, no broken fences).
5. **Claims check clean** on the ZIP itself (`check_claims.py --root <zip>`).
6. Known-issue regression list from this entry: reload/refresh gap (#18),
   docs referencing git-ignored files (#17), vocal clarity (Area 2 handoff),
   cover lettering on neon-style themes (Area 3 handoff).

### 4. Reusable checklist for other teams' agents

Paste into your own agent before submission. Rule: never include your own
key values, hosts, ports, or file names in the checked-in version of this
list.

- Validate the artifact, not the copy: parse every structured file (XML,
  JSON, SVG); pair up every markdown code fence and check that closing
  fences carry no language tag; render README through the host's markdown
  renderer and confirm no raw text leaks; resolve every local link, image,
  and bare path in docs against the repo; write a claims checker that
  re-derives every number the docs state (counts, ranges, ports, test
  totals) from the real files; verify media files are playable and each
  item has its declared sidecar.
- Test the fresh-eyes path: build from a clean archive (no local state,
  no pre-loaded data), start the service, open a brand-new browser profile;
  check the first-run UI, that progress survives a reload or that its loss
  is a known, logged limitation, that there is a manual refresh affordance,
  and that old UI state never outlives the content it belongs to; codify
  it as an end-to-end script plus a written manual checklist for anything
  that needs a real user gesture (audio autoplay).
- Secrets scope means everything in the repo, in every format: run a rule
  scanner (which misses short shared keys), then an exact-value sweep that
  reads the real credentials from the local env file and searches every
  working-tree file, the full history (every commit, every branch),
  extracted office-document text, OCR of every image, and terminal/screenshot
  captures — reporting only locations, never values; verify course/
  vendor materials with keys are not committed; if anything is in history,
  draft a planned cleanup runbook (mirror clone, history filter, first
  changed commit, force-push, host support ticket, collaborators re-clone,
  rotate the credential first) and do not rewrite history from a working
  branch.
- Make the checks automatic: a CI workflow on every PR running the artifact
  validation, the claims check, and the history scan — free runners, no
  secrets; keep the exact-value sweep local-only because it needs the real
  credentials.
- Log everything: one dated entry per gate run in the repo update log —
  results table with issue numbers, what was added, the pre-submission
  gates, and this generic checklist.

## 2026-10-31 — Final README pass, final-verification record, BUGS.md final statuses

- **PR #25 and #26 both merged to main** (the QA reviewer; conflict resolution kept
  the player lead's player design) — main `11cae41` is the final build.
- **Full live verification on main `11cae41`** (2026-10-31, 23 checks):
  #23 standalone-ends-with-queue → pulse shows, no auto-promotion; ▶ Play
  queue starts intro-first and clears the pulse; ⏮ dimmed at boot/show
  end/standalone end, enabled in-show; Skip = exactly one unit; #16 user
  title kept ("Verification Song"); #17 reload re-attaches the job panel
  and Refresh works; R3/R6 sequence verified via instrumented call trace
  (intro → track → intro → track, advancing automatically, single audio
  element, intros at queue head = "DJ intro — <upcoming>"; sequence
  integrity driven via the platform `ended` event because headless audio
  is autoplay-blocked); voice lifecycle: default, WAV clone, MP3 clone,
  reset — all work.
- **Final-README pass (PR #27)** — branch with the final-README work; README now tells
  the user to press **▶ Play queue** to start the DJ show and explains
  the standalone detour + pulse; area-5 "still unchecked" #23 bullet
  replaced by the verified outcome; player-bar screenshot 03 retaken on
  the final build; new screenshot 07 (queue pulsing, "▶ Play queue (2)")
  added; BUGS.md rows moved to final statuses (incl. new #22 row and the
  #2 duplicate row); all gates green (validate, claims, sweep incl. OCR
  of the two new images, py_compile).
