"""
index_papers.py — accumulate papers into the RAG store (self-contained, LLM-free).

arXiv id → .tex source → normalized markdown (backend/arxiv.py) → chunk+embed+Qdrant
(backend/rag_store.py). Incremental by doc_id. No external project deps.

Usage:
    py scripts/index_papers.py add <arxiv_id>            # one paper: markdown → embed
    py scripts/index_papers.py add-many <id1> <id2> ...
"""
from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend import arxiv, rag_store  # noqa: E402


def cmd_add(arxiv_id: str) -> dict:
    res = arxiv.to_markdown(arxiv_id)
    if res is None:
        return {"ok": False, "error": f"could not build markdown for {arxiv_id}"}
    doc_id, md = res
    new_chunks = rag_store.index_markdown(doc_id, md)
    return {"ok": True, "arxiv_id": arxiv_id, "doc_id": doc_id, "new_chunks": new_chunks}


def cmd_add_many(ids: list[str]) -> dict:
    results, total = [], 0
    for aid in ids:
        r = cmd_add(aid)
        results.append(r)
        total += r.get("new_chunks", 0)
    return {"ok": True, "added": len(ids), "total_new_chunks": total, "results": results}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "error": "usage: add <arxiv_id> | add-many <ids...>"}))
        return 1
    action = argv[1]
    try:
        if action == "add":
            out = cmd_add(argv[2]) if len(argv) > 2 else {"ok": False, "error": "add needs <arxiv_id>"}
        elif action == "add-many":
            out = cmd_add_many(argv[2:]) if len(argv) > 2 else {"ok": False, "error": "needs ids"}
        else:
            out = {"ok": False, "error": f"unknown action: {action}"}
    except Exception as e:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
