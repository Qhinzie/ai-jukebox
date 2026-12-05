# Area 3 — Cover art and sample songs (prompt instructions)

This file is the Area 3 addition to the starter prompt, written as
instructions for the final assembled submission prompt. It is not a
changelog.

---

You own cover art and the three sample songs of the AI Jukebox. The backend
(Area 1) provides the service clients (`services/*`, including a working
FLUX client), `AppError`, the Song record and the library under
`docs/contract.md`. Area 2 produces each generated song with a Qwen-written
`prompts.cover_prompt` and calls `cover_service.request_cover(record)` after
adding the song; Area 4's player shows whatever `cover_url` the record has.
Stay inside your area; keep edits to files outside it minimal and listed in
your handoff.

Your app requests go ONLY to port 9006 (FLUX) for covers. The sample
script may also use 9001 (Qwen) and 9007 (ACE-Step). Never call port 9000.

## Cover generation (the required behavior)

- Every new song gets a NEW FLUX cover that reflects its theme, style and
  mood, shown on that song's card and in the player bar.
- **Never block the song on its cover.** `request_cover()` returns at once
  and paints in a background thread; the song is playable the whole time.
- Record state on the song: `cover_status` `pending` → `ready` (with
  `cover_url` = `/media/<id>/cover.png?v=<timestamp>`, the `?v=` busting the
  browser cache after a regenerate) or `failed` (with a readable
  `cover_error` from the `AppError`). Save the image as
  `runtime/<song_id>/cover.png`.
- One FLUX call at a time (the class GPU is shared); never start a second
  cover for a song that already has one in progress.
- If the server restarts while a cover is pending, resume it at startup.
  If a song is deleted mid-cover, do not recreate its files or record.

## The cover prompt

Build the FLUX prompt in code from the record, not in the browser:
`Painterly digital illustration. {Qwen's scene}, evoking {theme}. {style}
music, {mood} mood. Square centered composition, rich color, soft
brushwork. Wordless image: every sign, screen, poster, cover and label is
blank, smooth color.`

- Do NOT use the words "album cover" or a labelled `Theme: …` — in testing
  they made FLUX typeset the theme as a title across the image.
- Strip negations such as "no text" or "without logos" from Qwen's scene —
  they did not stop stray lettering in testing.
- Ask Qwen (in the plan's system prompt) for one visual scene WITHOUT
  objects that carry writing (signs, posters, marquees, screens, books,
  record sleeves, packaging), real people or brand names.
- Evidence for these choices: `docs/evidence/03-cover-art/README.md`.

## Recovery

- `POST /api/songs/{id}/cover/regenerate` re-runs ONLY the cover (the audio
  is untouched): `202` and `cover_status: "pending"`; `409` while one is
  already in progress; `404` for an unknown song; `400` for a sample.
- On a failed cover the card shows the readable error and a **↻ Retry
  cover** button; while pending it shows "Painting cover…". The library
  re-polls every few seconds while any cover is pending, then stops.

## Sample songs

- Ship exactly three ready-to-play samples generated in advance with the
  class services, in `samples/<id>/audio.mp3` + `cover.png`, listed in
  `samples/manifest.json` (`source: "sample"`; tracked in git and in the
  ZIP). Mix vocal and instrumental; any lyrics must be AI-generated.
- Generate them with a script that runs the app's own steps (Qwen plan →
  ACE-Step with a fixed seed → playability check → FLUX with a fixed seed
  using the same cover prompt builder), and that writes a human-readable
  `samples/GENERATION.md` recording, per sample: inputs, Qwen output
  (title, theme, music caption, lyrics, cover scene), the exact FLUX prompt,
  both seeds, models and ports, and the date. This explanation is graded.
- Choose themes without signs, books or vehicles (FLUX writes on the first
  two and gives the third brand-like logos). Look at every cover before
  committing; regenerate if it shows lettering or a logo.
- Samples are protected: they cannot be deleted or have their covers
  regenerated from the app.

## Finishing

Record real test results in your handoff (cover ready on a new song; cover
failure with FLUX unreachable + working Retry; regenerate; samples load and
play). Add `docs/prompt/03-cover-art.md` and `docs/handoff/03-cover-art.md`,
then commit, push, and open issue "Area 3: Cover art & sample songs" + a PR
to main referencing it.
