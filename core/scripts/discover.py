"""
discover.py — recent arXiv abstract corpus puller (self-contained, LLM-free).

Pulls raw recent abstracts (no fixed keyword list); council-trend-scout extracts emergent
themes semantically. Set arXiv categories for your field via RC_ARXIV_CATS (comma-separated)
or edit backend/arxiv.py DEFAULT_CATEGORIES.

Usage:
    py scripts/discover.py recent [n]
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend import arxiv  # noqa: E402


def cmd_recent(n: int = 80) -> dict:
    cats = None
    if os.environ.get("RC_ARXIV_CATS"):
        cats = [c.strip() for c in os.environ["RC_ARXIV_CATS"].split(",") if c.strip()]
    cats = cats or arxiv.DEFAULT_CATEGORIES
    papers = arxiv.recent(cats, n=n)
    return {"ok": True, "categories": cats, "count": len(papers),
            "papers": [{"arxiv_id": p["arxiv_id"], "title": p["title"],
                        "abstract": p["abstract"]} for p in papers]}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] != "recent":
        print(json.dumps({"ok": False, "error": "usage: recent [n]"}))
        return 1
    n = int(argv[2]) if len(argv) > 2 else 80
    try:
        out = cmd_recent(n)
    except Exception as e:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
