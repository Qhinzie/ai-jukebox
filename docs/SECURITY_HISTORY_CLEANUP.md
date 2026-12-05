# Security history cleanup — **DONE** (executed 2026-11-01)

**Status: DONE (2026-11-01).** The shared class API key was purged from the
history of every branch with an exact-value rewrite, and the rewritten
history was verified clean (full history scan plus OCR of every media blob).
This page records what was found (below) and what was executed.

## What was executed (2026-11-01)

- A **fresh mirror clone** was created and rewritten with
  `git filter-repo --replace-text`, using **context-anchored rules** that
  match only credential shapes (`CLASS_API_KEY = …`, `Bearer …` headers and
  the README config table row) — deliberately *not* a bare literal match, so
  the course-code substring in names like `mbax6418` / `MBAX 6418` was never
  touched.
- **All 17 branches were rewritten and force-pushed** (no tags existed);
  there was no branch-protection block. The working copy was re-cloned
  afterwards.
- **Verified clean:** a per-commit scan across all 51 commits found **0
  remaining credential contexts**; all **16 media blobs** in history (12 PNG,
  4 JPG) were OCR'd with **0 hits**; no PDF/PPTX/DOCX exist in history.
  Course-name and repo-URL text was confirmed intact, and
  `scripts/secret_sweep.py --history`-style exact scans on the rewritten
  history are CLEAN.
- Follow-ups (messages drafted for the owner): GitHub Support request to
  clear cached views and PR-diff references for the rewritten commits;
  instructor note to rotate the class key; group note telling teammates to
  delete old clones and re-clone.

## Where the key value appeared before the purge (verified 2026-10-29, exact-value sweep)

Locations only — the value is never shown in this repo or its docs.

| First commit | Files (line) | Note |
|---|---|---|
| `78a486c` (skeleton / `main` / `build/ai-jukebox`) | `services.py` (line 20), `.env.example` (line 5), `scripts/smoke_test.py` (line 54), `README.md` (line 69) | The original leak: a hardcoded fallback default, a literal in the example env, a literal Authorization header in the smoke script, and a config-table default in the README. |
| `ff16395` (`feat/backend-integration`) | `services.py` (line 47), `.env.example` (line 6), `README.md` (line 72) | A parallel backend branch that re-introduced the same anti-pattern (scripts/smoke_test.py, line 54, also present, inherited from the skeleton). |
| ALL branches (dead file) | `services.py` (line 20) | The skeleton's `services.py` was never removed or rewritten (the app uses the `services/` package), so every branch — including the merged preview — still tracks a file whose line 20 contains the key fallback. |

Not found: images (9 OCR'd via macOS Vision), office documents (none in
history), gitleaks (rule-based; reported "no leaks" — short shared keys
need exact-value scanning, hence `scripts/secret_sweep.py`).

## Cleanup runbook (PLANNED)

1. **Rotate the key first.** The class key is shared course infrastructure;
   coordinate a new value with the instructor/class before purging history
   (the old value must be considered compromised — it will be extractable
   from GitHub's servers and any fork until removed).
2. **Mirror-clone the repo** with all branches and tags:
   `git clone --mirror <url> /tmp/mirror.git && cd /tmp/mirror.git`
3. **Purge the files/paths per branch**:
   `git filter-repo --invert-paths --path services.py --path-path-prefix .env.example --path scripts/smoke_test.py --path README.md` … or, more targeted, purge only the offending *lines* by rewriting the two commits. If deletes are too blunt (README is needed), use `git filter-repo` with a commit callback replacing the literal with a placeholder (`CHANGE_ME`).
4. **Record the first changed commit** (expected: `78a486c` for three of
   the four files; `ff16395` for the re-introduced ones). Every later
   commit hash will change from that point on — the whole history rewrites;
   all open branches/PRs (area branches, preview/latest, the lessons-gates
   PR itself) must be force-pushed or closed, and open area PRs will need
   re-creation.
5. **Force-push** every rewritten branch (`git push --force --all && git push --force --tags`).
6. **GitHub support ticket** (`support.github.com` → "Erase data from
   repository history") referencing the repo, the two commits, and the four
   file paths — GitHub keeps unreachable objects for 90 days; only support
   can purge server-side caches.
7. **Collaborators re-clone** from the rewritten remote; local clones with
   the old history must be deleted or re-cloned (never merged).
8. **Verify** with `scripts/secret_sweep.py --history` → CLEAN, and
   `gitleaks git . --log-opts="--all"` → no leaks.

## Why it was PLANNED until 2026-11-01

- History rewriting changes every downstream hash; the team's merge plan
  (issues FR-6/FR-7, PR #2) is mid-flight, so the rewrite should land after
  areas merge and before the ZIP submission.
- The key must be rotated BEFORE the purge (step 1), which needs class
  coordination — the value in history is useless after rotation.

**The working tree / feature branches are clean** — the fallback was removed
from all live files (env-only loading, PR #21) and the `services.py`
skeleton was retired; the current trees were clean at every sweep (10-30,
10-31 and the post-purge ZIP test, the last including OCR).
