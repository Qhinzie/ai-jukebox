"""Area 3 cover-flow test (offline: a fake FLUX, no credentials, no network).

Usage (no server needed):
    .venv/bin/python scripts/test_cover_flow.py

Checks: cover ready + served, prompt contents, readable failure with the song
still playable, regenerate (202 / 409 / 404 / sample 400), retry recovery,
one FLUX call at a time, deletion mid-cover, and resuming pending covers at
startup. Fake service URLs are set in the environment, which always wins over
.env, so the real class services are never called. Test songs are added to
and removed from the local runtime library.
"""
import os, sys, time, threading, shutil
for k in ["QWEN_BASE_URL", "FLUX_BASE_URL", "ACESTEP_BASE_URL", "TTS_BASE_URL"]:
    os.environ[k] = "http://127.0.0.1:9"
for k in ["CLASS_API_KEY", "QWEN_MODEL_ID", "FLUX_MODEL_ID", "TTS_MODEL_ID"]:
    os.environ[k] = "offline-test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as appmod  # noqa: E402
import cover_service  # noqa: E402
from library import RUNTIME_DIR  # noqa: E402
from services.errors import AppError  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfake"
results = []
def check(name, cond):
    results.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name)

class FakeFlux:
    def __init__(self): self.mode, self.prompts, self.active, self.max_active = "ok", [], 0, 0
    def generate(self, prompt, size="1024x1024"):
        self.prompts.append(prompt); self.active += 1
        self.max_active = max(self.max_active, self.active)
        time.sleep(0.3); self.active -= 1
        if self.mode == "fail":
            raise AppError("service_unreachable", "The cover art service is unreachable right now. Try again in a moment.", retryable=True)
        return PNG

flux = FakeFlux()
lib = appmod.library
cover_service.init(lib, flux)
client = appmod.app.test_client()

def make(song_id, **kw):
    (RUNTIME_DIR / song_id).mkdir(parents=True, exist_ok=True)
    rec = {"id": song_id, "title": "Neon Rain", "style": "synthwave", "mood": "dreamy",
           "theme": "city lights after midnight", "source": "generated", "cover_status": "pending",
           "cover_url": None, "audio_url": f"/media/{song_id}/audio.mp3",
           "prompts": {"cover_prompt": "A glowing city skyline reflected in rain puddles", "music_tags": "", "lyrics_prompt": ""},
           "created_at": int(time.time())}
    rec.update(kw); lib.add(rec); return lib.get(song_id)

def wait(song_id, timeout=5):
    end = time.time() + timeout
    while time.time() < end and cover_service.is_generating(song_id): time.sleep(0.05)

ids = [f"t-cover-{i}" for i in range(4)]
try:
    # 1. success path
    rec = make(ids[0]); cover_service.request_cover(rec); wait(ids[0])
    r = lib.get(ids[0])
    check("ready status + cover_url", r["cover_status"] == "ready" and r["cover_url"].startswith(f"/media/{ids[0]}/cover.png?v="))
    check("cover.png written", (RUNTIME_DIR / ids[0] / "cover.png").read_bytes() == PNG)
    p = flux.prompts[-1]
    check("prompt has scene+theme+style+mood+wordless", all(x in p for x in ["glowing city", "city lights after midnight", "synthwave", "dreamy", "Wordless"]) and "album cover" not in p.lower())
    resp = client.get(r["cover_url"]); check("cover served via /media", resp.status_code == 200 and resp.data == PNG)
    check("library API shows ready", any(s["id"] == ids[0] and s["cover_status"] == "ready" for s in client.get("/api/library").get_json()["songs"]))

    # 2. failure path -> readable error
    flux.mode = "fail"; rec = make(ids[1]); cover_service.request_cover(rec); wait(ids[1])
    r = lib.get(ids[1])
    check("failed status + readable error", r["cover_status"] == "failed" and "unreachable" in r["cover_error"])
    check("song still playable after cover failure", r["audio_url"] == f"/media/{ids[1]}/audio.mp3")

    # 3. retry via endpoint recovers
    flux.mode = "ok"
    resp = client.post(f"/api/songs/{ids[1]}/cover/regenerate")
    check("regenerate -> 202 pending", resp.status_code == 202 and lib.get(ids[1])["cover_status"] == "pending")
    resp2 = client.post(f"/api/songs/{ids[1]}/cover/regenerate")
    check("double regenerate -> 409", resp2.status_code == 409)
    wait(ids[1]); r = lib.get(ids[1])
    check("retry recovers to ready, error cleared", r["cover_status"] == "ready" and r["cover_error"] is None)

    # 4. endpoint guards
    check("regenerate unknown -> 404", client.post("/api/songs/nope/cover/regenerate").status_code == 404)
    lib._songs.append({"id": "t-sample", "title": "S", "source": "sample"})
    check("regenerate sample -> 400", client.post("/api/songs/t-sample/cover/regenerate").status_code == 400)
    lib._songs = [s for s in lib._songs if s["id"] != "t-sample"]

    # 5. one FLUX call at a time
    flux.max_active = 0
    a, b = make(ids[2]), make(ids[3])
    cover_service.request_cover(a); cover_service.request_cover(b); wait(ids[2]); wait(ids[3])
    check("serialized FLUX calls", flux.max_active == 1)

    # 6. removed while generating -> no resurrection
    rec = make(ids[0]); lib.update(ids[0], cover_status="pending")
    (RUNTIME_DIR / ids[0] / "cover.png").unlink()
    cover_service.request_cover(lib.get(ids[0])); time.sleep(0.05)
    client.delete(f"/api/songs/{ids[0]}"); wait(ids[0])
    check("deleted mid-cover: no files, no record", lib.get(ids[0]) is None and not (RUNTIME_DIR / ids[0]).exists())

    # 7. restart resumes pending covers
    rec = make(ids[2]); lib.update(ids[2], cover_status="pending")
    before = len(flux.prompts); cover_service.init(lib, flux); wait(ids[2])
    check("init resumes pending covers", len(flux.prompts) == before + 1 and lib.get(ids[2])["cover_status"] == "ready")
finally:
    for i in ids:
        lib.remove(i); shutil.rmtree(RUNTIME_DIR / i, ignore_errors=True)

print(f"\n{sum(ok for _, ok in results)}/{len(results)} passed")
sys.exit(0 if all(ok for _, ok in results) else 1)
