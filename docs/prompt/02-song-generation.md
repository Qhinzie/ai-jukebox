# Area 2 — Custom song generation (prompt instructions)

This file is the Area 2 addition to the starter prompt, written as
instructions for the final assembled submission prompt. It is not a
changelog.

---

You own the custom song-generation flow of the AI Jukebox. The backend
(Area 1, merged) provides the service clients (`services/*`), `AppError`,
the job system (`jobs.py` — one music job at a time, `POST /api/jobs/{id}/
retry` for failed jobs), the Song record, and the library, all under
`docs/contract.md`. Area 3 (cover art) and Area 4 (AI DJ) are built in
parallel on other branches — stay inside your area, and keep edits to files
outside it minimal and listed in your handoff.

## Create song panel

- **Style**: preset dropdown (pop, rock, lo-fi hip hop, jazz, folk,
  electronic, orchestral, R&B) plus an optional custom text field.
- **Mood**: preset dropdown (happy, melancholy, energetic, calm, romantic,
  dark, nostalgic) plus an optional custom text field.
- **Duration**: slider, 30–180 s, default 60 s (inside ACE-Step's documented
  10–600 s range, tuned for a shared GPU). Show the expected wait.
- **Vocal / Instrumental** toggle.
- Optional **theme** field ("what is the song about?"), max 200 characters.
- Validate everything server-side too; reject out-of-range values with a
  readable message.
- Never call port 9000. This area's app requests go only to 9001 (Qwen)
  and 9007 (ACE-Step).

## The Qwen step (port 9001)

Ask Qwen for **strict JSON** with exactly: `title`, `theme`, `music_tags`
(the style/caption text ACE-Step expects), `lyrics` (vocal songs only),
`cover_prompt` (a visual description for Area 3: no text, letters, logos,
real people or brand names). Lyrics rules: original, no real artist or song
names, no quoting existing songs, no hateful or explicit content, section
tags ([verse], [chorus], [bridge]), sized to the duration so the song is
neither rushed nor padded. Disable or strip thinking output. Parse and
validate the JSON; if malformed, retry once with a repair instruction. If
it still fails, end the job with a readable, retryable error.

## The ACE-Step step (port 9007)

Build the request exactly as documented (see `docs/services.md`):
`prompt` = the plan's `music_tags`, `lyrics` (empty for instrumental —
that is the documented way to request one; the API has no dedicated flag),
`audio_duration`, `audio_format`, `inference_steps`, and always
`use_random_seed: false` with an explicit random `seed` that you record.
Save the audio as `runtime/<song_id>/audio.mp3` (the contract layout;
`runtime/media/songs/…` may be mentioned elsewhere but the `/media` mount
and library `audio_url` expect this path). Verify playability with mutagen:
file exists, non-zero size, duration within a reasonable tolerance of the
request. Add mutagen to the dependencies.

Job stages the user sees: **"Writing lyrics"** (vocal) or **"Planning the
track"** (instrumental), **"Composing music"**, **"Finishing up"**. Show
elapsed time while composing (client-side, from the job's `started_at`).

## Library

On success create the Song record (`source: "generated"`, `prompts` and
`seed` stored) and add it to the library — immediately playable, stays for
the session. Then call the cover hook: `cover_service.request_cover(record)`.
Until Area 3 merges, the hook is a no-op and the song shows a placeholder
cover — never block the song on the cover. The record starts with
`cover_status: "pending"`, `cover_url: null`; Area 3 flips both.

## Errors and recovery

Use `AppError` messages for: Qwen unreachable or bad JSON, ACE-Step
timeout, ACE-Step error, invalid audio file. **Retry must rerun only the
failed stage when possible** — cache the Qwen plan (in the job's in-memory
params, never exposed through the API) so a music-stage failure keeps the
lyrics on retry. Show the lyrics in the UI for vocal songs.

## Finishing

Record real test results in your handoff (vocal pop 60 s; instrumental
lo-fi 30 s; longest duration; ACE failure with closed port + working Retry
after restore; two songs back to back). Add `docs/prompt/02-song-generation.md`
and `docs/handoff/02-song-generation.md`, then commit, push, and open issue
"Area 2: Song generation" + a PR to main referencing it.
