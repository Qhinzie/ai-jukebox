"""Assemble FINAL_STARTER_PROMPT.md from docs/prompt/NN-*.md files.

Concatenates the numbered prompt files in number order (00-, 01-, 02-, ...)
so area leads can drop in their own sections and the lead can regenerate
the final prompt with one command.

Usage:
    python scripts/assemble_prompt.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent.parent / "docs" / "prompt"
OUTPUT = PROMPT_DIR / "FINAL_STARTER_PROMPT.md"

_NUMBERED = re.compile(r"^\d\d-")


def numbered_files() -> list[Path]:
    files = [p for p in PROMPT_DIR.glob("*.md") if _NUMBERED.match(p.name)]
    return sorted(files, key=lambda p: p.name)


def main() -> int:
    files = numbered_files()
    if not files:
        print(f"error: no NN-*.md files found in {PROMPT_DIR}")
        return 1
    parts = []
    for path in files:
        parts.append(f"<!-- {path.name} -->\n" + path.read_text(encoding="utf-8").rstrip())
    OUTPUT.write_text("\n\n---\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"Assembled {len(files)} file(s) into {OUTPUT}:")
    for path in files:
        print(f"  - {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
