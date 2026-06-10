"""
intake.py — research council input collection (self-contained, LLM-free).

Uses the bundled arXiv backend (scripts/backend/arxiv.py) — no external project deps.

Usage:
    py scripts/intake.py search "<query>" [n]     # arXiv search → candidate metadata JSON
    py scripts/intake.py fetch <arxiv_id>          # download PDF + abstract → JSON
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

PAPERS_DIR = Path(os.environ.get("RC_PAPERS_DIR", str(Path.home() / "research_papers")))


def cmd_search(query: str, n: int = 5) -> dict:
    papers = arxiv.search(query, n)
    return {"ok": True, "query": query, "count": len(papers), "papers": papers}


def cmd_fetch(arxiv_id: str) -> dict:
    title, abstract = arxiv.fetch_abstract(arxiv_id)
    if not title:
        return {"ok": False, "error": f"arXiv id {arxiv_id} not found"}
    paper = {"arxiv_id": arxiv_id, "title": title, "abstract": abstract,
             "year": "", "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}.pdf"}
    dest = arxiv.download_pdf(paper, PAPERS_DIR)
    return {"ok": True, "arxiv_id": arxiv_id, "title": title,
            "abstract": abstract, "local_pdf": str(dest) if dest else None}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "error": "usage: search <query> [n] | fetch <arxiv_id>"}))
        return 1
    action = argv[1]
    if action == "search":
        if len(argv) < 3:
            print(json.dumps({"ok": False, "error": "search needs <query>"}))
            return 1
        out = cmd_search(argv[2], int(argv[3]) if len(argv) > 3 else 5)
    elif action == "fetch":
        if len(argv) < 3:
            print(json.dumps({"ok": False, "error": "fetch needs <arxiv_id>"}))
            return 1
        out = cmd_fetch(argv[2])
    else:
        out = {"ok": False, "error": f"unknown action: {action}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
