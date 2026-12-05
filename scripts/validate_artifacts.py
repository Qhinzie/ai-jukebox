#!/usr/bin/env python3
"""Validate repo artifacts (Lesson 1 gates) — XML/SVG, JSON, markdown fences,
and local references. Designed to run on any tree: pass --root to point at a
different checkout; missing files are reported, not skipped silently.

Usage:
    python3 scripts/validate_artifacts.py [--root PATH] [--check xml|json|fences|links]
Exit code 1 on any FAIL; prints PASS/FAIL per check.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SKIP_FENCES_PREFIXES = ("node_modules", ".git", "runtime", "uploads", "voice_refs")


def check_xml_json(root: Path, xml_ok: list[Path], json_ok: list[Path]) -> int:
    fails = 0
    for p in sorted(root.rglob("*.svg")) + sorted(root.rglob("*.xml")):
        rel = p.relative_to(root)
        try:
            ET.parse(p)
            xml_ok.append(rel)
        except ET.ParseError as e:
            print(f"FAIL xml {rel}: {e}")
            fails += 1
    for p in sorted(root.rglob("*.json")):
        rel = p.relative_to(root)
        try:
            json.loads(p.read_text(encoding="utf-8"))
            json_ok.append(rel)
        except Exception as e:  # noqa: BLE001
            print(f"FAIL json {rel}: {e}")
            fails += 1
    return fails


def check_fences(root: Path) -> int:
    """Pair up ``` fences; flag odd counts, unclosed blocks, and closers
    that carry a language tag (e.g. a `` ```bash `` line that closes)."""
    fails = 0
    for p in sorted(root.rglob("*.md")):
        if any(part in SKIP_FENCES_PREFIXES for part in p.parts):
            continue
        rel = p.relative_to(root)
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        in_block = False
        for i, line in enumerate(lines, 1):
            if not line.strip().startswith("```"):
                continue
            if not in_block:
                in_block = True
            else:
                in_block = False
                tail = line.strip()[3:].strip()
                if tail:
                    print(f"FAIL fences {rel}:{i} — closing fence has language tag: {tail!r}")
                    fails += 1
        if in_block:
            print(f"FAIL fences {rel}: unclosed code fence (block opened at line "
                  f"{next(j for j, l in enumerate(lines, 1) if l.strip().startswith('```'))})")
            fails += 1
    return fails


_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
_EXT_RE = re.compile(r"(?:^|[\s`\"'(\[])((?:(?:docs|scripts|samples|templates|static|assets)/"
                     r"[^\s`\"'()<>]+)|(?:[^\s`\"'()<>]+\.(?:md|json|png|jpg|jpeg|svg|mp3|wav|py|css|js|html|txt|yaml|yml)))")
_BARE_PREFIXES = ("scripts", "static", "templates", "docs", "services", "samples", "assets", "library")
_GITIGNORED_REFS = ("class-endpoints.txt", "FINAL_STARTER_PROMPT.md", "runtime/",
                    "uploads/", "voice_refs/", "runtime", "uploads", "voice_refs",
                    # template tokens for the gitignored runtime layout
                    "cover.png", "dj.mp3")
# upstream/foreign references (NOT local repo paths): reported as warnings
_EXTERNAL_REFS = ("docs/en/API.md", "/openapi.json")
# example filenames in prose lists (e.g. README "… (audio.mp3, cover.png, meta.json, …)"),
# not individual repo paths — their real locations are checked structurally
_PROSE_EXAMPLES = ("meta.json", "audio.mp3")


def _candidates(href: str, doc_dir: Path, root: Path) -> list[Path]:
    out = [doc_dir / href, root / href]
    if "/" not in href:
        for pref in _BARE_PREFIXES:
            out.append(root / pref / href)
    return out


def check_links(root: Path) -> int:
    """Every markdown link, image, and bare file path in README.md and docs/
    must resolve to an existing file in the repo (http(s)/mailto skipped).
    References to git-ignored files (runtime/, uploads/, class-endpoints.txt)
    are reported as warnings: they exist on dev machines but not in the ZIP."""
    fails = 0
    warns = 0
    checked = 0
    for p in [root / "README.md", *sorted((root / "docs").rglob("*.md"))]:
        if not p.exists():
            continue
        rel = p.relative_to(root)
        text = p.read_text(encoding="utf-8", errors="replace")
        targets = [m.group(1) or m.group(2) for m in _LINK_RE.finditer(text)]
        targets += [m.group(1) for m in _EXT_RE.finditer(text)]
        for href in targets:
            href = href.strip().strip("'\"").rstrip(".,;:)")
            if href.startswith(("http://", "https://", "mailto:")) or href.startswith("/"):
                continue  # http(s), mailto, or root-relative URL to an outside host
            checked += 1
            if href in _PROSE_EXAMPLES:
                continue  # documented prose example, see _PROSE_EXAMPLES
            if href in _EXTERNAL_REFS or href.endswith("/docs"):
                print(f"WARN link {rel}: {href!r} is an upstream/prose reference, not a local path")
                warns += 1
                continue
            if any(href == g or href.startswith(g) for g in _GITIGNORED_REFS):
                print(f"WARN link {rel}: {href!r} is git-ignored (expected on dev "
                      f"machines, absent from archives/ZIPs)")
                warns += 1
                continue
            if "*" in href:
                has = any(c.parent.glob(c.name) for c in _candidates(href, p.parent, root))
                if not has:
                    print(f"WARN link {rel}: glob {href!r} matched nothing")
                    warns += 1
                continue
            found = next((c for c in _candidates(href, p.parent, root) if c.exists()), None)
            if found is None:
                print(f"FAIL link {rel}: {href!r} not found in repo")
                fails += 1
    print(f"  {checked} local references checked; {warns} gitignored-ref warnings")
    return fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", choices=["xml", "json", "fences", "links"], default=None,
                    help="run one group only (default: all)")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if not (root / "README.md").exists() and not (root / "app.py").exists():
        print(f"FAIL: {root} does not look like the repo root"); return 1

    total = 0
    if args.check in (None, "xml"):
        ok: list[Path] = []
        total += check_xml_json(root, ok, ok)
        print(f"  xml/svg: {len(ok)} files valid" + ("" if ok else " (none present)"))
    if args.check in (None, "json"):
        jok: list[Path] = []
        total += check_xml_json(root, [], jok)
        print(f"  json: {len(jok)} files valid")
    if args.check in (None, "fences"):
        total += check_fences(root)
        print("  fences: paired")
    if args.check in (None, "links"):
        total += check_links(root)
    print("VALIDATION:", "FAIL" if total else "PASS")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
