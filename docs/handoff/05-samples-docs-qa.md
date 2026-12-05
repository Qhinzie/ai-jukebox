# Area 5 — samples, docs & QA: handoff from lessons gates (2026-10-30)

Everything for this area now lives in `docs/UPDATES.md` (entry
"2026-10-30 — Lessons gates"):

- gates + scripts added (artifact validation, claims check, fresh-eyes e2e,
  local exact-value secret sweep, CI workflow) — run them before the ZIP;
- open findings needing your fixes: #17 (docs reference git-ignored files
  that will not be in the ZIP) and #18 (no refresh control; job progress
  and finished songs are lost on reload);
- #3 changed after 2026-10-29: comment by the QA lead with the exact-value
  sweep evidence (class key locations across history — see
  `docs/SECURITY_HISTORY_CLEANUP.md`, PLANNED);
- sample songs: 3/3 playable with covers; regenerate the combined starter
  prompt file (via the Area-1 assembler script, which lands with the Area 1
  merge) after every contract bump — it ships only in the final ZIP, never
  in git.
