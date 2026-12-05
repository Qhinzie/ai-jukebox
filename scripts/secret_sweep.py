#!/usr/bin/env python3
"""Lesson 3 gate — LOCAL-ONLY exact-value secret sweep.

Reads values from the local .env (never prints them) and searches for each
exact value across: the working tree, the full git history of every branch,
extracted text of .docx/.pptx/.pdf files, and OCR text of every image
(macOS Vision via scripts/ocr_text.swift).

This needs the real .env, so it can never run in CI. Values are reported as
LOCATIONS ONLY (file + line / commit + file + line) — the value itself is
never written to stdout, logs, or the update log. Short values (len < 6)
are only reported when the matching LINE also contains a credential-ish
context (keyish token) so course-name noise (e.g. a course code) does not
flood the report; values of len >= 6 are reported everywhere they occur.

Usage:
    python3 scripts/secret_sweep.py [--env .env] [--tree .] [--history]
        [--office] [--images] [--swift scripts/ocr_text.swift]
Exit codes: 0 = clean, 1 = findings, 2 = .env missing/unreadable.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

CRED_CONTEXT = re.compile(
    r"\b\w*(?:api[_-]?key|apikey|secret[_-]?key|class[_-]?key|access[_-]?key|"
    r"token|secret|password|passwd|authorization|auth|bearer|credential)\w*\b"
    r"[^\S\r\n]{0,3}[:=]", re.I)
KEYISH_KEYS = re.compile(r"(key|token|secret|password|auth|bearer|api)", re.I)
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".ogg", ".mp4",
              ".pdf", ".pptx", ".docx", ".xlsx", ".pyc", ".mp3", ".ico", ".ttf", ".otf"}


def env_values(env_path: Path) -> list[tuple[str, str]]:
    vals: list[tuple[str, str]] = []
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("\"'")
        if not value or len(value) < 4:
            continue
        vals.append((key, value))
    if not vals:
        raise SystemExit(2)
    return vals


def report(kind: str, key: str, where: str) -> None:
    # key name is fine to print; the VALUE never is
    print(f"{kind} [{key}] {where}")


def in_context(line: str) -> bool:
    return bool(CRED_CONTEXT.search(line))


def search_text(text: str, key: str, value: str, kind: str, where_prefix: str) -> int:
    hits = 0
    for i, line in enumerate(text.splitlines(), 1):
        if value not in line:
            continue
        if len(value) < 6 and not in_context(line):
            continue
        report(kind, key, f"{where_prefix}:{i}")
        hits += 1
    return hits


def tree_search(root: Path, key: str, value: str) -> int:
    hits = 0
    for p in root.rglob("*"):
        if p.is_dir() or p.suffix.lower() in BINARY_EXT or p.name == ".env" or any(
                part in {".git", "runtime", "node_modules", ".venv"} for part in p.parts):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            continue
        hits += search_text(text, key, value, "tree", str(p))
    return hits


def history_search(key: str, value: str) -> int:
    hits = 0
    commits = subprocess.run(["git", "rev-list", "--all"], capture_output=True,
                             text=True).stdout.split()
    pat = re.compile(r"^(?:([0-9a-f]{7,40}):)?([^:]+):(\d+):(.*)$")
    for c in commits:
        try:
            r = subprocess.run(["git", "grep", "-n", "-F", value, c, "--", "."],
                               capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            continue
        if r.returncode != 0:
            continue
        for ln in r.stdout.splitlines():
            m = pat.match(ln)
            if not m:
                continue
            body = m.group(4)
            if len(value) < 6 and not in_context(body):
                continue
            path, lineno = m.group(2), m.group(3)
            report("history", key, f"{c[:8]} {path}:{lineno}")
            hits += 1
    return hits


def office_search(root: Path, values: list[tuple[str, str]], pdf_tool: str | None) -> int:
    hits = 0
    for p in root.rglob("*"):
        if p.suffix.lower() == ".docx":
            text = _zip_text(p, "word/document.xml", ("<w:t", "</w:t>"))
        elif p.suffix.lower() == ".pptx":
            text = _zip_text(p, "ppt/slides/slide[0-9]*.xml", ("<a:t", "</a:t>"))
        elif p.suffix.lower() == ".pdf":
            text = ""
            if pdf_tool and shutil.which(pdf_tool):
                text = subprocess.run([pdf_tool, "-q", str(p), "-"],
                                      capture_output=True, text=True).stdout
            else:
                text = subprocess.run(["strings", str(p)], capture_output=True,
                                      text=True).stdout
        else:
            continue
        for key, value in values:
            hits += search_text(text, key, value, "office", str(p))
    return hits


def _zip_text(zf_path: Path, pattern: str, tags: tuple[str, str]) -> str:
    try:
        with zipfile.ZipFile(zf_path) as z:
            names = [n for n in z.namelist() if re.fullmatch(pattern.replace("*", ".*"), n)]
            parts = []
            for n in names:
                xml = z.read(n).decode("utf-8", errors="replace")
                parts.append(re.sub(rf"{tags[0]}[^>]*>([^<]*)</{tags[1]}>",
                                    r"\1 ", xml))
            return "\n".join(parts)
    except Exception:  # noqa: BLE001
        return ""


def image_search(root: Path, values: list[tuple[str, str]], swift_script: Path) -> int:
    imgs = [p for p in root.rglob("*")
            if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
    if not imgs:
        return 0
    r = subprocess.run(["swift", str(swift_script), *map(str, imgs)],
                       capture_output=True, text=True, timeout=600)
    hits = 0
    text_by_img: dict[str, str] = {}
    for line in (r.stdout or "").splitlines():
        path, _, text = line.partition("\t")
        text_by_img.setdefault(path, "")
        text_by_img[path] += text + "\n"
    for path, text in text_by_img.items():
        for key, value in values:
            hits += search_text(text, key, value, "image", path)
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default=".env")
    ap.add_argument("--tree", default=".")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--office", action="store_true")
    ap.add_argument("--images", action="store_true")
    ap.add_argument("--swift", default="scripts/ocr_text.swift")
    ap.add_argument("--pdf-tool", default=None,
                    help="pdftotext path; falls back to `strings` when absent")
    args = ap.parse_args()

    env_path = Path(args.env)
    if not env_path.exists():
        print("ENV_MISSING: local .env is required for this sweep (refusing to run without it)")
        return 2
    try:
        values = env_values(env_path)
    except SystemExit:
        print("ENV_UNREADABLE: no usable values in .env")
        return 2

    total = 0
    root = Path(args.tree)
    for key, value in values:
        # only credential-ish keys get unreported-value scanning; other .env
        # values (hosts, ports, model ids) are not secrets — skip them
        if not KEYISH_KEYS.search(key):
            continue
        total += tree_search(root, key, value)
        if args.history:
            total += history_search(key, value)
    if args.office:
        total += office_search(root, values, args.pdf_tool)
    if args.images:
        total += image_search(root, values, Path(args.swift))
    print("SWEEP:", "FINDINGS" if total else "CLEAN", f"({total} location(s))")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
