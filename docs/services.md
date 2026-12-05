# Class service notes (verified live, credentials redacted)

All four services live on `dobolyi.com` (see `class-endpoints.txt`, git-ignored).
Every client authenticates with `Authorization: Bearer <class key>` where the
key comes from `CLASS_API_KEY` in `.env` — never hardcoded, never logged.

Recorded on 2026-10-27 with real requests from this repo's clients. Latencies
are from the smoke-test run; the class GPU is shared, so they vary.

---

## 1. Qwen 3.6-35B-A3B — port 9001 (text)

- Base: `http://dobolyi.com:9001/v1` (OpenAI-compatible, vLLM).
- Probe: `POST /chat/completions` with a tiny prompt → 200, `content` = `OK` in **0.4 s**.
- Model id used: `cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit` (from class-endpoints.txt).
- Request shape (this app sends):
  ```json
  {
    "model": "<QWEN_MODEL_ID>",
    "messages": [{"role": "system", "content": "…"}, {"role": "user", "content": "…"}],
    "max_tokens": 2000,
    "temperature": 0.8,
    "chat_template_kwargs": {"enable_thinking": false}
  }
  ```
- Thinking: `enable_thinking: false` is accepted (verified). If a server ever
  rejects the kwarg, the client retries with a plain payload, and **always**
  strips `＜thinking＞…＜/thinking＞` / `<thinking>…</thinking>` blocks from the
  returned text (see `services/qwen.py:strip_thinking`).
- Health probe: `GET /models` (200 or 401 both mean "up").

## 2. FLUX.2 klein 4B — port 9006 (images)

- Base: `http://dobolyi.com:9006/v1` (vLLM-Omni, OpenAI images API).
- Probe: `POST /images/generations` (512×512) → 200, `b64_json` payload, **1.1 s**, 787 KB decoded PNG.
- Model id used: `black-forest-labs/FLUX.2-klein-4B`.
- Request shape:
  ```json
  {"model": "<FLUX_MODEL_ID>", "prompt": "…", "size": "1024x1024", "response_format": "b64_json"}
  ```
- Response: `{"data": [{"b64_json": "…"}]}`; the client decodes and returns raw PNG bytes.
- Health probe: `GET /models`.

## 3. ACE-Step 1.5 XL Turbo — port 9007 (music, async task API)

- Base: `http://dobolyi.com:9007`. Official doc: ACE-Step 1.5 `docs/en/API.md`.
- Flow (verified): `POST /release_task` → `data.task_id`; poll
  `POST /query_result` with `{"task_id_list": [id]}` until `data[0].status`
  is `1` (succeeded) or `2` (failed); then `GET <result[0].file>` for the audio.
- Probe: 10-second ambient track → task finished in **5.3 s**, 160,940 bytes MP3.
- Request shape:
  ```json
  {
    "prompt": "…", "lyrics": "…", "audio_duration": 30, "audio_format": "mp3",
    "inference_steps": 8,
    "use_random_seed": false, "seed": 777
  }
  ```
- Seed semantics (from the API doc): a seed only takes effect with
  `use_random_seed: false`. This app always passes its own seed so the
  record's `seed` field is truthful.
- Duration range documented as 10–600 s; this app's UI/API accepts
  30–180 s (Area 2 create panel).
- **Caption semantics (Area 2, verified live):** the `prompt` field should
  carry the *music description* (the song record's `music_tags` — genre,
  instruments, tempo, energy), not lyrics or artist names. **Instrumental
  tracks:** pass an empty `lyrics` string and describe the instrumental
  nature in the caption (e.g. "laid-back lo-fi instrumental with vinyl
  crackle"); the API has no dedicated instrumental flag. Area-2 runs
  landed exactly on target durations (30.0 / 60.0 / 180.0 s vs requested
  30 / 60 / 180) at 180 s in ~20 s wall time on a shared GPU.
- Playability is verified with **mutagen** (`MP3(...).info.length`) and a
  duration tolerance of ±max(15 s, 25%) — `AppError("invalid_audio", …)`
  otherwise.
- Errors come back as `{"detail": "…"}`; 429 = server busy (retryable).
- Health probe: `GET /health`.

## 4. Chatterbox Multilingual V3 — port 9008 (speech)

- Base: `http://dobolyi.com:9008` (FastAPI wrapper; `/openapi.json` checked).
- Probe: `POST /v1/audio/speech` → 200, **1.1 s**, 33,836 bytes MP3.
- Request shape:
  ```json
  {
    "model": "chatterbox-v3",
    "input": "…", "voice": "default", "language_id": "en",
    "response_format": "mp3"
  }
  ```
- Voice cloning: add `"ref_audio": "<base64>"` with `voice: "default"`; the
  reference is held in **server memory only** (never written to disk). Saved
  voices are available via `/v1/voices`; multipart uploads via
  `/v1/audio/speech/upload`.
- Health probe: `GET /health` (with auth header).

---

## Retry policy (all clients, `services/base.py`)

- Up to **2 retries** with exponential backoff (1.5 s, 3 s).
- Retried: request timeouts, connection errors, HTTP 429, HTTP 5xx.
- Never retried: other 4xx.
- Every failure is an `AppError(code, user_message, retryable, detail)` —
  `user_message` is plain language for the UI; `detail` is redacted and
  log-only.
