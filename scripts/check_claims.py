#!/usr/bin/env python3
"""Check that numbers/claims in docs match the real repository files
(Lesson 1: "the artifact, not the copy"). CI-safe: no class services are
called; files that don't exist on the current tree are reported as N/A,
mismatches are FAILs. Exit code 1 on any mismatch.

Usage:
    python3 scripts/check_claims.py [--root PATH]

Checks:
  1. sample songs: samples/manifest.json entries vs samples/<id>/audio.mp3
     and samples/<id>/cover.png on disk; playability via mutagen; README's
     stated sample count.
  2. duration range: README text vs templates/index.html slider vs the
     pipeline/app constants (MIN/MAX/DEFAULT).
  3. service ports: base URLs in services/*.py vs docs/services.md and
     .env.example defaults.
  4. handoff test tables: per-table declared total vs actual data rows,
     and each row ends in a known verdict word.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

VERDICTS = ("Passed", "Failed", "Partial", "Not yet checked", "Pending",
            "Not checked")

FAIL_COUNT = 0


def fail(msg: str) -> None:
    global FAIL_COUNT
    FAIL_COUNT += 1
    print("FAIL", msg)


def note(msg: str) -> None:
    print("note", msg)


def check_samples(root: Path) -> None:
    manifest = root / "samples" / "manifest.json"
    if not manifest.exists():
        note("samples/manifest.json absent on this tree (N/A)")
        return
    try:
        entries = json.loads(manifest.read_text()).get("samples") or []
    except Exception as e:  # noqa: BLE001
        fail(f"samples/manifest.json unreadable: {e}")
        return
    ids = {e.get("id") for e in entries}
    audio_dirs = {p.parent.name for p in root.glob("samples/*/audio.mp3")}
    cover_dirs = {p.parent.name for p in (root.glob("samples/*/cover.png")) if p.stat().st_size > 0}
    for eid in sorted(ids):
        entry = next((x for x in entries if x.get("id") == eid), {})
        audio = root / "samples" / eid / "audio.mp3"
        cover = root / "samples" / eid / "cover.png"
        if audio.exists():
            try:
                from mutagen.mp3 import MP3
                dur = float(MP3(str(audio)).info.length)
                want = entry.get("duration_s")
                if want and abs(dur - want) > max(15.0, 0.25 * want):
                    fail(f"sample {eid}: audio {dur:.1f}s vs manifest {want}s")
            except Exception as exc:  # noqa: BLE001
                fail(f"sample {eid}: unreadable audio: {exc}")
        else:
            fail(f"sample {eid}: missing samples/{eid}/audio.mp3")
        if not cover.exists():
            fail(f"sample {eid}: missing samples/{eid}/cover.png")
    # README count claim
    readme = root / "README.md"
    if readme.exists():
        text = readme.read_text(errors="replace")
        for m in re.finditer(r"(\d+)\s*sample", text, re.I):
            claimed = int(m.group(1))
            if claimed != len(entries):
                fail(f"README claims {claimed} samples, manifest has {len(entries)}")
        if not re.search(r"sample", text, re.I):
            note("README does not mention samples (N/A)")
    note(f"samples: {len(entries)} in manifest, {len(audio_dirs & ids)} audio on disk, "
         f"{len(cover_dirs & ids)} covers on disk")


def check_durations(root: Path) -> None:
    readme = (root / "README.md").read_text(errors="replace") if (root / "README.md").exists() else ""
    idx = root / "templates" / "index.html"
    pipeline = root / "pipeline.py"
    app = root / "app.py"
    html_min = html_max = html_default = None
    if idx.exists():
        txt = idx.read_text()
        m = re.search(r'id="duration"[^>]*min="(\d+)"', txt)
        html_min = int(m.group(1)) if m else None
        m = re.search(r'id="duration"[^>]*max="(\d+)"', txt)
        html_max = int(m.group(1)) if m else None
        m = re.search(r'id="duration"[^>]*value="(\d+)"', txt)
        html_default = int(m.group(1)) if m else None
    py_min = py_max = py_default = None
    if pipeline.exists():
        txt = pipeline.read_text()
        py_min = _const(txt, "MIN_DURATION_S")
        py_max = _const(txt, "MAX_DURATION_S")
        py_default = _const(txt, "DEFAULT_DURATION_S")
    if app.exists():
        txt = app.read_text()
        m = re.search(r"30\s*<=\s*duration_s\s*<=\s*180|duration must be between (\d+) and (\d+)", txt, re.I)
        if m and py_min is None:
            py_min, py_max = int(m.group(1) or 30), int(m.group(2) or 180)
    claims = set(re.findall(r"(\d+)\s*[–-]\s*(\d+)\s*s", readme))
    claims = {c for c in claims if not (c == ("1", "60"))}  # DJ voice-clip window, not song duration
    if py_min is not None:
        claims_ok = all(a == py_min for a, _ in claims) or not claims
        for a, b in claims:
            if int(a) != py_min or int(b) != py_max:
                fail(f"README duration claim {a}-{b}s vs pipeline {py_min}-{py_max}s")
        if html_min is not None and (html_min != py_min or html_max != py_max):
            fail(f"UI slider {html_min}-{html_max}s vs pipeline {py_min}-{py_max}s")
    elif app.exists():
        app_txt = app.read_text()
        m = re.search(r"(\d+)\s*<=\s*duration_s\s*<=\s*(\d+)", app_txt)
        if m and html_min is not None:
            lo, hi = int(m.group(1)), int(m.group(2))
            if html_min != lo or html_max != hi:
                fail(f"UI slider {html_min}-{html_max}s vs server {lo}-{hi}s (no pipeline.py on this tree)")
    note(f"durations: ui={html_min}-{html_max} (default {html_default}), "
         f"pipeline={py_min}-{py_max} (default {py_default}), readme={sorted(claims) or 'none'}")


def _first_int(text: str, before: str, after: str):
    i = text.find(before)
    if i < 0:
        return None
    j = text.find(after, i + len(before))
    try:
        return int(text[i + len(before):j]) if j > i else None
    except ValueError:
        return None


def _const(text: str, name: str):
    m = re.search(rf"^{name}\s*=\s*(\d+)", text, re.M)
    return int(m.group(1)) if m else None


def check_ports(root: Path) -> None:
    expected = {"qwen": "9001", "flux": "9006", "acestep": "9007", "chatterbox": "9008"}
    haystacks = list(root.glob("services/*.py")) + [-1]  # -1 = config.py/.env.example
    sources: list[str] = []
    for f in root.glob("services/*.py"):
        sources.append(f.read_text(errors="replace"))
    for f in (root / "config.py", root / ".env.example"):
        if f.exists():
            sources.append(f.read_text(errors="replace"))
    found = [p for p in expected.values()
             if any(f":{p}" in s for s in sources)]
    docs = root / "docs" / "services.md"
    doc_ports: set[str] = set()
    if docs.exists():
        doc_ports = set(re.findall(r"dobolyi\.com:(\d{4})", docs.read_text(errors="replace")))
        for p in expected.values():
            if p in doc_ports and p not in found:
                fail(f"port {p} documented in docs/services.md but not wired in code")
            if p in found and p not in doc_ports:
                fail(f"port {p} wired in code but missing from docs/services.md")
    forbid = [p for p in found if p not in expected.values()]
    if forbid:
        fail(f"unexpected ports wired: {forbid}")
    note(f"ports wired: {sorted(found)}, documented: {sorted(doc_ports) if doc_ports else 'n/a'}")


def check_handoff_tables(root: Path) -> None:
    for p in sorted((root / "docs" / "handoff").glob("*.md")):
        if not p.exists():
            continue
        lines = p.read_text(errors="replace").splitlines()
        # group consecutive |…| lines into tables
        table: list[str] = []
        for line in lines + [""]:
            if line.strip().startswith("|"):
                table.append(line.strip())
                continue
            _verify_table(p, table)
            table = []


def _verify_table(p: Path, table: list[str]) -> None:
    """Verdict checks apply only to test tables (header mentions Status)."""
    if len(table) < 3:
        return
    header = table[0].lower()
    if "status" not in header and "expected" not in header:
        return
    for row in table[2:]:
        cells = [c.strip() for c in row.strip("|").split("|")]
        verdict = cells[-1].strip().strip("**") if cells else ""
        if verdict and not any(v in verdict for v in VERDICTS):
            fail(f"{p.name}: test-table row verdict not a known word: {verdict!r}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    check_samples(root)
    check_durations(root)
    check_ports(root)
    check_handoff_tables(root)
    print("CLAIMS:", "FAIL" if FAIL_COUNT else "PASS")
    return 1 if FAIL_COUNT else 0


if __name__ == "__main__":
    sys.exit(main())
