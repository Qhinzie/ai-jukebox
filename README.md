# AI Jukebox

A team course project (MBAX 6418, Assignment 3). An app that generates
customizable songs with matching AI cover art, and plays them with spoken
AI DJ commentary between tracks — every feature runs on the class services,
no paid APIs.

## My contributions

- **Backend & generation pipeline:** song generation end-to-end — style,
  mood and duration controls, AI-written lyrics, ACE-Step music composition
  (submit → poll → download), FLUX cover generation, and the jobs engine
  with live status and retryable failure recovery.
- **Player and DJ fixes:** user-entered titles are always respected over
  auto-generated ones; reloading re-attaches to running generations; the
  queue start flow and intro-first skip semantics; and the DJ-intro
  watchdog predicate fix (a deferred `play()` must not count as playback
  progress — it would have masked the silent deadlock). The player
  UI rework followed the player lead's approved design; my role was
  implementation and the follow-up fix.
- **Security & engineering gates:** env-only configuration with no key
  defaults in code; artifact validation, claim checks and secret sweeps
  (including OCR) plus gitleaks in CI; and the full rewrite of the git
  history to purge a class credential — verified with a per-commit scan of
  every commit and OCR of every image, executed last with the team's
  sign-off. The exact split of the earlier gate scripts between myself
  and teammates is deliberately left open in this portfolio.
- **Docs & QA:** final README pass (fresh-install flow, inline screenshots),
  final bug-status records, the end-to-end verification suites (23-point
  live checks, DJ-watchdog coverage) and the submission ZIP re-test.

## How it works

| Feature | Class service | Port |
|---|---|---|
| Song planning + lyrics | Qwen 3.6-35B (vLLM) | 9001 |
| Cover art | FLUX.2 klein 4B | 9006 |
| Music generation | ACE-Step 1.5 XL Turbo (async task API) | 9007 |
| DJ speech (+ voice cloning) | Chatterbox Multilingual V3 | 9008 |

Creating a song runs: **Qwen** writes original lyrics and a cover-art prompt →
**FLUX** paints the cover → **ACE-Step** composes the audio (submit → poll →
download) → the song joins the playable library. When a track starts, the DJ
introduces it first: **Qwen** writes a short intro about that song and
**Chatterbox** speaks it, then the track plays and the queue auto-advances.
Music and speech are played through one audio element in strict sequence, so
they never overlap.

## Developer setup

**Requires Python 3.10 or newer.** macOS's built-in `python3` is 3.9 and
crashes at startup (`TypeError: unsupported operand type(s) for |`); check
with `python3 --version` and install a newer Python if needed (e.g. from
python.org or `brew install python@3.11`).

```bash
# 1. Get the code — EITHER download the ZIP from GitHub and extract it, then
#    cd into the extracted folder (named ai-jukebox-<commit>):
cd ai-jukebox-*
#    OR clone the repo:
#    git clone https://github.com/the QA lead/ai-jukebox.git && cd mbax6418-ai-jukebox

# 2. Create a virtual environment with Python 3.10+ (here 3.11)
python3.11 -m venv .venv

# 3. Install dependencies (Windows: use .venv\Scripts\python)
.venv/bin/python -m pip install -r requirements.txt

# 4. Configure — copy the template, then replace CHANGE_ME with the class key
cp .env.example .env
#    Only CLASS_API_KEY needs editing (value from the class endpoints handout).
#    The model ids and service URLs are already filled in. Never commit .env.

# 5. Run
.venv/bin/python app.py
```

Open **http://127.0.0.1:5000**. If port 5000 is taken (on macOS, often by
AirPlay Receiver), set `JUKEBOX_PORT=5001` in `.env` and open that port.

Verify the four class services and the app with the smoke test (needs the
server running with test hooks for the retry check):

```bash
ENABLE_TEST_HOOKS=1 .venv/bin/python app.py &   # in one terminal
.venv/bin/python scripts/smoke_test.py          # in another
```

## Using the three features

1. **Generate a song** — pick a **style** and **mood** from the presets (or
   type your own), choose a duration (30–180 s, default 60 — the expected
   wait is shown), an optional theme ("what is the song about?"), and
   whether it's vocal or instrumental. Vocal tracks get AI-written lyrics
   (see 📝 on the card); instrumental tracks reuse your theme for the plan.
   Progress, live elapsed time, and failure reasons with a **Retry** button
   show on the card while the job runs.
2. **Cover art** — every new song gets its own FLUX cover, painted from the
   song's theme, style and mood. The song is playable right away; its card
   shows "Painting cover…" and the cover appears a few seconds later on the
   card and in the player bar. If a cover fails, the card shows why and a
   **↻ Retry cover** button that re-paints only the cover. The three sample
   songs ship with their covers (how they were made: `samples/GENERATION.md`).
3. **AI DJ** — add songs to the **queue** (Queue panel), pick the **DJ voice**
   right there — Default, or upload a 1–60s MP3/WAV/M4A sample to clone the
   DJ's voice (kept in server memory only — never saved, never uploaded) —
   then press **▶ Play queue** to start the DJ show. Each song is introduced
   by the DJ *before* it plays and the queue advances automatically:
   `DJ intro → song → DJ intro → song …` with no overlap.

   **▶ Play** on a song card plays just that one song with no commentary,
   DJ, or queue changes (a "standalone" detour). When it ends, the bar
   shows **"N songs are queued — ▶ Play queue"** — press it to start the
   show; nothing ever auto-promotes. While songs are waiting in the queue
   and no show is running, the **▶ Play queue** button pulses so the show
   is always one obvious press away. Generated songs can be removed with 🗑
   (the sample songs are fixed).

Controls (one press, one action, always): **⏮** previous track (intro-first,
in-show only) · **⏸** play/pause · **⏭** next track (intro + song = one
unit) · **↺** restart. Outside a running show, ⏮/↺ are dimmed — there is
nothing to step back inside.

## Screenshots

**The create panel** — style and mood presets (or type your own), duration
with the expected GPU-wait note, optional theme, vocal/instrumental, and the
Generate button.

![Create panel](screenshots/01-create-song-form.png)

**Song cards** — every song ships its own FLUX cover; vocal tracks include
AI-written lyrics (📝 panel expanded here on *Golden Hour Groove*).

![Song card with lyrics](screenshots/02-song-card-lyrics.png)

**The DJ show** — on the player bar, the song now playing (*Amber Path*)
with its `Up next` chain (Steamed Glass → …) and the transport controls;
outside a running show ⏮/↺ are dimmed.

![Player bar and DJ show](screenshots/03-player-bar-dj-show.png)

**The queue waits for the show** — while songs are queued and no show is
running, **▶ Play queue** pulses (here: "▶ Play queue (2)") so the DJ show
is one obvious press away; a standalone song ends with a **"N songs are
queued — ▶ Play queue"** prompt in the bar, never auto-promoting.

![Queue waiting for the show](screenshots/07-queue-pulse.png)

**Generation in progress** — live step status on the card (here Qwen is
writing the lyrics and planning the song), with the elapsed progress shown.

![Generation in progress](screenshots/04-generation-in-progress.png)

**DJ voice** — Default, or upload a 1–60 s reference to clone a custom voice
(kept in server memory for the session only).

![DJ voice selector](screenshots/06-dj-voice-selector.png)

## Configuration

All secrets are read server-side. Set them in a `.env` file (see
`.env.example` for placeholders) — never commit the real `.env`:

| Variable | Notes |
|---|---|
| `CLASS_API_KEY` | Required — the class key from `the class-supplied endpoints handout` (never committed). |
| `QWEN_BASE_URL` | `http://dobolyi.com:9001/v1` |
| `FLUX_BASE_URL` | `http://dobolyi.com:9006/v1` |
| `ACESTEP_BASE_URL` | `http://dobolyi.com:9007` |
| `TTS_BASE_URL` | `http://dobolyi.com:9008` |
| `QWEN_MODEL_ID` | Required — `cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit` (preset in `.env.example`). |
| `FLUX_MODEL_ID` | Required — `black-forest-labs/FLUX.2-klein-4B` (preset in `.env.example`). |
| `TTS_MODEL_ID` | Required — `chatterbox-v3` (preset). Use this request id, not the handout's display name "Chatterbox Multilingual V3", which the speech service rejects. |
| timeouts / ports / jobs | Optional, see `.env.example` for defaults. |

Endpoint details are provided in the class-supplied endpoints handout.

DJ tuning (Area 4): `DJ_MAX_TOKENS`, `DJ_TEMPERATURE`, `DJ_MAX_WORDS`
(commentary length/shape).

## Test results

Environment: the merged app at commit `ff9a78d` (11/01, final submission —
history purged per #14, same code as `041ee55`) talking to the four
class endpoints (Qwen 9001 · FLUX 9006 · ACE-Step 9007 · Chatterbox 9008) with
the shared class key from the endpoints handout. Method: the automated
end-to-end suite `scripts/smoke_test.py` (parts A–C, run twice — 10/29 on the
integrated preview and 10/30 on the merged commit — both fully green), plus
manual browser checks (Chrome, 10/29–30). Failure cases were exercised with
the built-in test hooks; no credentials appear in this document.

### Core features

| Feature | Inputs | Expected | Actual | Result |
|---|---|---|---|---|
| Song generation (vocal) | style/mood preset, 60 s, vocal, optional theme | Job completes; Qwen plan + original lyrics, ACE-Step audio, FLUX cover; song joins the library | Verified end-to-end in suite parts A–B and live browser runs (10/29–30) | ✅ |
| Song generation (instrumental) | preset style/mood, 45 s, instrumental | As above with **no** lyrics field | Instrumental path verified (Steamed Glass sample + pipeline runs) | ✅ |
| Cover art (FLUX) | per-song prompt built from theme/style/mood | Each song's own cover, shown on card + player bar | Covers generated per song; 3/3 samples playable with matching covers (mutagen check); covers unique | ✅ |
| AI DJ — intro-first show | songs queued, ▶ Play queue | DJ intro for the next song, then the song; queue auto-advances; speech/music never overlap | Verified in browser (intro metadata → song, no overlap) + suite part C | ✅ |
| DJ script quality | post-queue script generation | Song-specific commentary, ≤45 words, cached per song | 181 chars / 35 words, names the song; repeat call cached identical; audio served (142 KB) | ✅ |
| Voice cloning | MP3/WAV 1–60 s reference | DJ speaks in cloned voice; session-only, never written to disk | 2 s accepted → mode custom; 61 s rejected; non-audio rejected; reset works | ✅ |

### Failure handling (≥1 required)

| Inputs | Expected | Actual | Result |
|---|---|---|---|
| Missing mood (API) | Readable 400, no crash | 400 + error envelope | ✅ |
| Unknown job id | 404 + envelope | 404 returned | ✅ |
| Failing generation job (hook) | Readable retryable error, recovery path | Fake job fails → **↻ Retry** re-queues → succeeds (attempts=2); retry on a completed job refused (409) | ✅ |
| DJ service failure (hook) | Readable error; next attempt recovers | Injected failure → 502 `service_unreachable` → next call 200 | ✅ |
| Deleting a sample song | Samples protected | 400 validation error; unknown songs → 404 | ✅ |

### Checked vs. unchecked

Verified above: generation (both track types), covers, DJ show + script quality,
voice cloning, validation/failure envelopes, failure-and-recovery paths,
library state (exactly the 3 samples from a fresh start).

**Still unchecked / pending — not claimed as tested:**
- None in the merged build: the standalone card-Play + queue case (issue #23)
  is fixed and verified 2026-10-31 (pulse affordance + end-state CTA; no
  auto-promotion), as are the #16 title override and the #17 reload
  re-attach. The one environment-limited check is audible multi-track
  sequencing, which needs a real browser click (headless autoplay policy
  blocks audio); the app-level order is verified by instrumented runs.
- Retry button click-through in the UI (the retry lifecycle above is verified
  end-to-end at the API level; the button's live click is on the final manual pass)
- Voice-clone audio quality by ear
- Long-duration tracks played fully through (minute-long test songs)
- Fresh install from the GitHub ZIP using only this README: the 11/1 run
  (extract, install, boot, 3 samples, live generation + title kept, DJ script
  all green) used a pre-filled `.env`. A strict README-only re-run on 11/2
  (`60834de`) failed at setup — missing model ids in `.env.example`, no Python
  version stated, DJ model name (#34). Fixed in the setup docs; the
  README-only re-run on the fix commit is the final pre-submission check.
- README rendering on GitHub (scheduled for submission time)

### Known issues

All submission-relevant bugs found during QA are fixed and merged as of commit
`11cae41` (11/1): **#16** (user-entered title is now kept), **#17** (reload no
longer loses the job panel; a refresh button was added), **#23** (standalone
card-Play no longer dead-ends — the queued show is surfaced with a pulse and
an end-state CTA; deliberately no auto-promotion, per the team's recorded
design decision). One non-blocking item remains open as a team decision, not
a code bug: the class key historically present in the repo (issue #14 —
history cleanup is optional while the repository stays private).

## Design judgment

The app plays music and DJ speech through **one shared `<audio>` element in a
strict, intro-first sequence** — DJ intro, then the song, then the next intro —
rather than parallel players or a mixer. This meets the hard requirement of
"DJ speech and music playing in sequence without overlap" *structurally*: with
only one player there is nothing to desynchronize, no lock to coordinate, and
the whole playback life cycle is a single state machine (one press, one
action: ⏮ previous with intro · ⏸ play/pause · ⏭ next with intro · ↺
restart). The trade-off is that parallel audio — layering speech under music
or crossfades — is impossible by design, and the app never pretends otherwise.

The choice proved itself in testing: the intro-first show ran without overlap
in every browser pass and in the automated suite, and the defects we found
(#23, standalone-play mode mixing) stayed localized to queue state rather
than playback coordination — exactly the property you want from the
architecture.

## Limitations and lessons

- **Reference-based TTS validates speech content, not just format.** Chatterbox
  rejects a silent or synthetic reference clip; only genuine speech passes.
  Lesson: automated voice-clone tests must use realistic audio — the suite
  synthesizes its own fixture with the default voice. In the UI the failure is
  a clear error, and the 1–60 s MP3/WAV guidance is shown on the control.
- **Browsers gate audio behind a real gesture.** Headless automation can drive
  the DJ show's state, but audible playback needs a real click; the final
  audio pass is therefore a short manual checklist in a real browser, not an
  automated gate.
- **Image models add lettering on sign-heavy scenes.** Our first sample run
  produced a brand-like logo and text-like scribbles on covers; the fix was
  prompt wording plus choosing themes that avoid signage, then re-running
  (see `docs/evidence/03-cover-art` for the discarded run and the
  behind-the-scenes).
- **Reload mid-generation loses the job panel, with no refresh control.** Fixed
  in PR #25: reload re-attaches running jobs (GET /api/jobs + polling) and the
  Library has a ↻ Refresh control; verified 2026-10-31 mid-generation reload.

## Files

```
app.py          Flask server: routes, job wiring, DJ clips (Area 4)
config.py       .env loading + validation, credential redaction helper
logging_conf.py Logging with redacting filter
services/       One client per class service on a shared retrying base
library.py      Song library + runtime/library.json mirror + samples manifest
jobs.py         Background job queue (1 music job at a time) + retry
pipeline.py     Song-generation pipeline (Qwen -> FLUX -> ACE-Step)
templates/      index.html — the jukebox page
static/         style.css + app.js (player, queue, job progress, retry)
samples/        Curated sample songs (manifest.json, git-tracked)
runtime/        Generated media + library mirror (git-ignored)
scripts/        smoke_test.py, assemble_prompt.py
docs/           contract.md, services.md, prompt/, handoff/
```

## Safeguards

Credentials live only server-side (env vars loaded from `.env`) and never in
the browser, logs, or docs. The app refuses to start when the class key is
missing or still a placeholder. Uploaded voice references stay in server
memory for the session and are never written to disk, committed, or included
in any archive. All songs, lyrics, covers, and DJ audio are generated by the
class services at request time — nothing third-party is bundled.
