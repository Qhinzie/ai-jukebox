#!/usr/bin/env python3
"""Lesson 2 gate — fresh-eyes end-to-end checks (start from empty state).

API-level automation that runs anywhere Python + requests exist; the
browser-only observations are printed as a scripted manual checklist.

Expected setup (what "fresh" means):
  - a checkout with NO runtime/ dir (git archive or the extracted ZIP),
    a local .env, server started with ENABLE_TEST_HOOKS=1
  - a brand-new browser profile (no cache/localStorage)

Usage:
    python3 scripts/e2e_fresh_eyes.py [--base http://127.0.0.1:5000]
    python3 scripts/e2e_fresh_eyes.py --base ... --manual   # print manual checklist only

Exit 1 on any failed automated check; prints PASS/FAIL per check and the
manual checklist for the parts that need a human browser (real click
gestures for autoplay, listening to DJ sequencing).
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import requests

MIN_SAMPLES = 3
TIME_S = "2026-10-29"

MANUAL_STEPS = f"""Manual browser checklist (fresh profile, empty runtime, {TIME_S}):
1. Open the app: the library shows exactly the sample songs, each with a
   title, mood, and cover image; no generated songs, no error panels.
2. Add songs to the queue and press "Play queue" with a REAL click: the DJ
   intro clip plays FIRST, then the song; no audio overlap; npTitle cycles
   "DJ intro — X" → "X". (Headless/synthetic clicks are blocked by Chrome
   autoplay policy — use a real browser gesture.)
3. Generate a song, then reload the page WHILE it is running: note whether
   the job progress panel returns; note that a reload is required to see
   finished jobs (known gap — see update log).
4. Upload a 1-60 s voice clip and generate a new intro: the next intro uses
   the new voice; reset returns to the default voice.
5. For each action, confirm old UI state does not linger: after a Retry
   succeeds the error panel clears; after deleting a generated song the
   now-playing bar does not keep stale info; after a cover Regenerate the
   "Painting cover…" overlay clears and the new cover appears."""


def check(label: str, ok: bool, detail: str = "") -> int:
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:5000")
    ap.add_argument("--manual", action="store_true")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    fails = 0

    if args.manual:
        print(MANUAL_STEPS)
        return 0

    print(f"Fresh-eyes automated checks against {base} ({TIME_S})")
    try:
        lib = requests.get(f"{base}/api/library", timeout=15).json().get("songs", [])
    except Exception as e:  # noqa: BLE001
        print(f"  [FAIL] server reachable — {e}")
        return 1
    fails += check("server reachable", True)
    fails += check("only the samples, nothing generated",
                   all(s.get("source") == "sample" for s in lib) and len(lib) >= MIN_SAMPLES,
                   f"{len(lib)} songs")
    fails += check(f"at least {MIN_SAMPLES} samples in the library", len(lib) >= MIN_SAMPLES)
    for s in lib[:MIN_SAMPLES]:
        sid = s.get("id")
        audio = requests.get(f"{base}{s.get('audio_url')}", timeout=20)
        cover = s.get("cover_url")
        cover_ok = True
        if cover:
            try:
                cover_ok = requests.get(f"{base}{cover}", timeout=20).status_code == 200
            except Exception:  # noqa: BLE001
                cover_ok = False
        fails += check(f"sample '{s.get('title')}': audio playable + cover served",
                       audio.status_code == 200 and audio.headers.get("Content-Type", "").startswith("audio")
                       and cover_ok and s.get("cover_status") == "ready",
                       f"audio {audio.status_code}, cover_status {s.get('cover_status')}")
        # DJ commentary is class-service dependent: report, don't fail
        try:
            r = requests.post(f"{base}/api/dj/script", json={"song_id": sid}, timeout=120)
            if r.status_code == 200:
                body = r.json()
                note = (body.get("note") or "")[:60]
                print(f"  note dj/script {sid}: {'cached' if body.get('cached') else 'fresh'} {note}")
            else:
                print(f"  note dj/script {sid}: HTTP {r.status_code}")
        except Exception as e:  # noqa: BLE001
            print(f"  note dj/script {sid}: class service unavailable: {e}")

    # job lifecycle from empty state (fake failing job needs ENABLE_TEST_HOOKS=1)
    try:
        r = requests.post(f"{base}/api/test/jobs/failing", json={}, timeout=15)
        hj = r.json()
        fails += check("test hook available (ENABLE_TEST_HOOKS=1)", r.status_code == 202, "")
        jid = hj.get("job_id") or hj.get("id") or hj.get("job", {}).get("id")
        if jid:
            job = requests.get(f"{base}/api/jobs/{jid}", timeout=15).json()
            while job.get("status") in ("queued", "running"):
                time.sleep(1)
                job = requests.get(f"{base}/api/jobs/{jid}", timeout=15).json()
            fails += check("fake job fails retryable", job.get("status") == "failed"
                           and (job.get("error") or {}).get("retryable") is True,
                           str((job.get("error") or {}).get("code")))
            rr = requests.post(f"{base}/api/jobs/{jid}/retry", timeout=15)
            job = requests.get(f"{base}/api/jobs/{jid}", timeout=15).json()
            while job.get("status") in ("queued", "running"):
                time.sleep(1)
                job = requests.get(f"{base}/api/jobs/{jid}", timeout=15).json()
            fails += check("retry re-runs and succeeds", job.get("status") == "succeeded"
                           and job.get("attempts", 1) >= 2, f"attempts={job.get('attempts')}")
    except Exception as e:  # noqa: BLE001
        fails += check("test hook available (ENABLE_TEST_HOOKS=1)", False, repr(e))

    print()
    print(MANUAL_STEPS)
    print("FRESH-EYES:", "FAIL" if fails else "PASS (automated part)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
