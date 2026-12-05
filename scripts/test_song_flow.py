"""Area 2 song-flow test harness (API-level, no credentials ever).

Usage (server running with ENABLE_TEST_HOOKS=1 on the default port):
    .venv/bin/python scripts/test_song_flow.py            # vocal 30 s happy pop
    .venv/bin/python scripts/test_song_flow.py longest     # instrumental 180 s
    .venv/bin/python scripts/test_song_flow.py queue       # two back-to-back

The closed-port failure case needs a second server, e.g.:
    ACESTEP_BASE_URL=http://127.0.0.1:9 JUKEBOX_PORT=5001 .venv/bin/python app.py
    .venv/bin/python scripts/test_song_flow.py http://127.0.0.1:5001 fail
Then verify: job fails with code service_unreachable and retryable true;
POST /api/jobs/<id>/retry re-runs only the music stage.
"""
import json
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("http") else "http://127.0.0.1:5000"

VALID_CASES = {
    "slow": {"title": "Verified Flow", "style": "pop", "mood": "happy",
             "theme": "a short proof that the pipeline works",
             "duration_s": 30, "vocal": True},
    "longest": {"title": "Deep Field II", "style": "electronic", "mood": "dark",
                "duration_s": 180, "vocal": False},
    "fail": {"title": "Doomed Flow", "style": "pop", "mood": "happy",
             "duration_s": 30, "vocal": True},
}

if len(sys.argv) > 2:
    MODE = sys.argv[2]
elif len(sys.argv) > 1 and not sys.argv[1].startswith("http"):
    MODE = sys.argv[1] if sys.argv[1] in VALID_CASES else "slow"
else:
    MODE = "slow"


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    return json.load(urllib.request.urlopen(req, timeout=30))


def get(path):
    return json.load(urllib.request.urlopen(BASE + path, timeout=30))


def wait(job_id, timeout=420):
    stages, t0 = [], time.time()
    while time.time() - t0 < timeout:
        j = get(f"/api/jobs/{job_id}")
        if not stages or stages[-1] != (j["status"], j.get("stage")):
            stages.append((j["status"], j.get("stage")))
        if j["status"] in ("succeeded", "failed"):
            return j, stages
        time.sleep(2)
    return {"status": "timeout", "error": None}, stages


def main():
    payload = dict(VALID_CASES[MODE]) if MODE in VALID_CASES else {}
    if MODE == "latest":
        songs = get("/api/library")["songs"]
        print("latest library songs:", [(s["title"], s["duration_s"], s["vocal"]) for s in songs[:3]])
        return
    if MODE == "default":
        payload["seed"] = 4242
    job, stages = wait(post("/api/songs", payload)["job_id"])
    print(f"{MODE}: {job['status']} | stages: {stages}")
    if job["status"] == "failed":
        print("error:", json.dumps(job["error"]))
        sys.exit(1)
    print("result:", json.dumps(job["result"]))


if __name__ == "__main__":
    main()
