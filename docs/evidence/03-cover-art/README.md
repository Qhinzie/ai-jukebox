# Area 3 evidence — stopping stray text in FLUX covers

**Problem.** The first live cover (synthwave / dreamy / "city lights after
midnight") had made-up lettering on its neon signs, even though the prompt
ended with "No text, no letters, no words, no logos". Covers with fake text
look broken, so we tested prompt wordings before choosing one.

**Method.** All images below came from the class FLUX service
(`black-forest-labs/FLUX.2-klein-4B`, port 9006) on 10/28, at 512×512.
Each row uses one fixed `seed` (11 or 22) for every column, so within a row
only the wording changes. We first checked that the same prompt + seed returns
byte-identical images (it does), so the comparison is fair.

Test songs (picked because they invite text: signs, a marquee, posters, sleeves):

| Key | Style / mood | Theme | Original scene (Qwen-style) |
|---|---|---|---|
| neon | synthwave / dreamy | city lights after midnight | A glowing city skyline reflected in rain puddles, purple and teal neon |
| jazz | jazz / smoky | late night at an old jazz club | A dim jazz club stage with a saxophone under a spotlight, marquee outside |
| vinyl | indie rock / nostalgic | digging for records on a Saturday | A cozy record store aisle with crates of vinyl records and posters on the wall |

Rows in every sheet: neon 11, neon 22, jazz 11, jazz 22, vinyl 11, vinyl 22.

## 1. Negations vs. "blank signs" — [sheet](1-wording-negations-vs-blank-signs.jpg)

- **A_negations** (the original wording): `{scene}. Theme: {theme}. Music style: {style}. Mood: {mood}. Square album cover artwork, centered composition, rich color, high detail. No text, no letters, no words, no logos, no watermarks, no real people.`
- **B_positive**: same, but the negations are replaced by `Wordless image: every sign, screen, poster and label is blank, smooth glowing color.`
- **C_painterly**: B plus `Painterly digital illustration, album cover art.` at the start and `soft brushwork`.

**Result.** Wording alone barely mattered: all three put lettering on the
jazz marquee and the record-store posters. C left the neon signs and one jazz
marquee blank. The objects in the scene, not the wording, drove most of the text.

## 2. Removing text-bearing objects — [sheet](2-album-cover-framing-typesets-theme.jpg)

Scenes rewritten without signs/posters/marquee (e.g. jazz: *A golden saxophone
under a single spotlight on a dim, smoky club stage*; vinyl: *A spinning vinyl
record on a turntable in warm afternoon light*), and **without** the
wordless line:

- **D_photo_clean_scene**: `{clean scene}. Theme: {theme}. Music style: {style}. Mood: {mood}. Square album cover artwork, centered composition, rich color, high detail.`
- **E_painterly_clean_scene**: the painterly version of D.

**Result — the key finding.** With nothing telling it to stay wordless, FLUX
*typeset the theme as a title* across the image ("DIGGING FOR RECORDS ON A
SATURDAY", "After Midnight"). The words "album cover" plus a labelled
`Theme: …` read to the model as "design a record sleeve with its title on it".

## 3. Final wording — [sheet](3-final-wording-clean-scenes.jpg)

No "album cover", the theme woven into the sentence instead of labelled, and
the wordless line kept:

- **F (painterly)**: `Painterly digital illustration. {scene}, evoking {theme}. {style} music, {mood} mood. Square centered composition, rich color, soft brushwork. Wordless image: every sign, screen, poster, cover and label is blank, smooth color.`
- **G (photo)**: same with `Cinematic photograph.` and `high detail`.

| Column | Scene | Images with lettering |
|---|---|---|
| F_paint_orig_scene | original (signs, marquee, posters) | 4 of 6 — the jazz marquee and the record-store posters still get text |
| F_paint_clean_scene | clean | **0 of 6** |
| G_photo_clean_scene | clean | 0 of 6 legible; neon sign shapes look closer to lettering than in F |

**Decision.** Use wording F (painterly) in `cover_service.build_cover_prompt`,
strip "no text"-style phrases from Qwen's scene, and tell Qwen (in
`pipeline.SYSTEM_PLAN_PROMPT`) to describe scenes without objects that carry
writing.

## 4. Live check through the app — [sheet](4-live-app-songs-after-fix.jpg)

Three real 30 s instrumentals generated end to end in the app after the
change (Qwen plan → ACE-Step → FLUX cover), with text-prone themes:

| Song | Style / mood | Theme typed in | Lettering |
|---|---|---|---|
| Midnight Smoke | jazz / smoky | late night at an old jazz club downtown | None |
| Vinyl Dust | indie rock / nostalgic | digging through a record store on a Saturday | Faint marks on the crate |
| Midnight Neon Drift | synthwave / dreamy | neon signs and city lights after midnight | Yes — glyphs on the signs |

**Remaining limitation.** When the user's own theme asks for signs, Qwen
still includes them (here it wrote "distant billboards" despite the
instruction) and FLUX writes on them. Prompt wording reduces the problem but does not
remove it; we did not test other request parameters (e.g. a negative prompt).
The sample songs avoid sign-heavy themes for this reason.

## 5. Sample songs — one run discarded

The first full run of `scripts/generate_samples.py` (10/28) was thrown away
before committing: the pop sample's theme ("a summer road trip ... windows
down") produced a convertible whose grille carried a brand-like logo, and the
lo-fi sample's cover ("a cup of tea by the window") included an open book with
text-like scribbles — Qwen added the book despite the instruction. We changed
those two themes (beach at sunset; raindrops on a window with tea) and reran
with `--force`. All three committed covers have no lettering or logos. The
final inputs, prompts and seeds are in `samples/GENERATION.md`.
