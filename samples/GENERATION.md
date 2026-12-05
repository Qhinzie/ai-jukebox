# How the sample songs were generated

All three samples were generated in advance with the class services only, by
`scripts/generate_samples.py` — the same steps the app runs for a new song.
Nothing third-party is included: titles, lyrics, music and covers are all
AI-generated. The full machine-readable record is `generation_log.json`.

Steps for each sample:

1. **Qwen** (port 9001) receives the style, mood, duration, vocal flag and theme
   below, and returns a title, a one-sentence theme, a music caption
   (`music_tags`), original lyrics for vocal songs, and a cover scene
   (prompt: `pipeline.SYSTEM_PLAN_PROMPT`).
2. **ACE-Step** (port 9007) composes the audio from `music_tags` + lyrics with
   the fixed seed shown; the file is checked for playability and duration.
3. **FLUX** (port 9006) paints the cover from the exact prompt shown, built by
   `cover_service.build_cover_prompt`, with the fixed seed shown.

To regenerate: fill in `.env`, then run
`.venv/bin/python scripts/generate_samples.py --force`. Qwen output can
differ between runs, so a rerun gives new songs; the FLUX seed reproduces a
cover exactly for the same prompt.

## 1. Golden Hour Groove

- **Folder:** `samples/golden-hour-groove-305f18/`
- **Generated:** 2026-10-29T03:39:23+00:00 (UTC)
- **Inputs:** style `pop`, mood `happy`, 60 s, vocal
- **Theme given to Qwen:** a summer day at the beach with friends, dancing in the waves at sunset
- **Qwen theme:** A joyful celebration of friendship and movement as the sun sets over the ocean
- **Music caption (`music_tags`):** upbeat modern pop with shimmering synths, warm acoustic guitar strumming, crisp drum machine beat, 120 BPM, bright and airy production
- **ACE-Step:** seed `2024101`, 8 steps, requested 60 s, got 60.0 s
- **FLUX:** seed `31`, 1024x1024
- **FLUX prompt:** Painterly digital illustration. A vibrant beach scene at sunset with three young friends silhouetted against a glowing orange and pink sky, jumping joyfully into turquoise ocean waves, golden sunlight reflecting off the water, high contrast, vivid colors, evoking a joyful celebration of friendship and movement as the sun sets over the ocean. pop music, happy mood. Square centered composition, rich color, soft brushwork. Wordless image: every sign, screen, poster, cover and label is blank, smooth color.

<details><summary>AI-generated lyrics (Qwen)</summary>

```
[verse]
Salt on our skin, the sky turns gold
Stories we’re told, more than we hold
Footprints behind us in the sand
Letting go of every demand
[chorus]
Dancing in the waves at sunset light
Chasing away the fading night
Laughter rising with the tide
Nowhere to be, nowhere to hide
```

</details>

## 2. Steamed Glass

- **Folder:** `samples/steamed-glass-3e8405/`
- **Generated:** 2026-10-29T03:39:37+00:00 (UTC)
- **Inputs:** style `lo-fi`, mood `calm`, 45 s, instrumental
- **Theme given to Qwen:** a quiet rainy morning, raindrops running down a window and a warm cup of tea
- **Qwen theme:** a quiet rainy morning, raindrops running down a window and a warm cup of tea
- **Music caption (`music_tags`):** lo-fi hip hop with soft vinyl crackle, gentle piano chords, muted jazz guitar, slow tempo 75 BPM, cozy and relaxed atmosphere
- **ACE-Step:** seed `2024102`, 8 steps, requested 45 s, got 45.0 s
- **FLUX:** seed `32`, 1024x1024
- **FLUX prompt:** Painterly digital illustration. a close-up view of a foggy window pane with streaks of rain droplets sliding down the glass, blurred in the background is a wooden table holding a steaming ceramic mug with warm orange tones contrasting against cool blue-grey daylight outside, soft diffused natural lighting, minimalist composition, evoking a quiet rainy morning, raindrops running down a window and a warm cup of tea. lo-fi music, calm mood. Square centered composition, rich color, soft brushwork. Wordless image: every sign, screen, poster, cover and label is blank, smooth color.

- **Lyrics:** none (instrumental)

## 3. Amber Path

- **Folder:** `samples/amber-path-83826a/`
- **Generated:** 2026-10-29T03:39:49+00:00 (UTC)
- **Inputs:** style `folk`, mood `hopeful`, 60 s, vocal
- **Theme given to Qwen:** walking home through a meadow as the sun comes up
- **Qwen theme:** A solitary walk through a dew-covered meadow at dawn, finding peace in the quiet beauty of the rising sun.
- **Music caption (`music_tags`):** gentle acoustic folk with fingerpicked nylon guitar and soft flute melody, warm and airy atmosphere, 90 BPM, mid-tempo strumming
- **ACE-Step:** seed `2024103`, 8 steps, requested 60 s, got 60.0 s
- **FLUX:** seed `33`, 1024x1024
- **FLUX prompt:** Painterly digital illustration. A lone figure walking away from the viewer along a dirt path through tall golden grasses, bathed in the warm orange and pink hues of a sunrise, soft lens flare, serene and peaceful atmosphere, natural lighting, evoking a solitary walk through a dew-covered meadow at dawn, finding peace in the quiet beauty of the rising sun. folk music, hopeful mood. Square centered composition, rich color, soft brushwork. Wordless image: every sign, screen, poster, cover and label is blank, smooth color.

<details><summary>AI-generated lyrics (Qwen)</summary>

```
[verse]
Dew on the grass, cool on my shoes
The world is waking, I’m walking loose
Gray turns to gold in the eastern sky
Stars fade away as the clouds drift by

[chorus]
Home is ahead where the light breaks through
Every step feels fresh and new
In the amber glow, the path is clear
Carrying hope, drawing near
```

</details>
