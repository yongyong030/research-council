"""
provenance.py — run provenance + paper catalog (데이터 수집·정리·관리 코어, LLM-free).

설계: 파일=진실원천, 인덱스=파생.
  runs/<run-id>/manifest.json   한 실행의 전체 출처: 모델·입력·arXiv날짜·RAG상태·에이전트·verdict·env
  runs/index.jsonl              run당 1줄 (manifest에서 파생) — dedup/resume/검색
  catalog.json                  논문 마스터: arxiv_id → {pdf, md, indexed, chunks, 쓰인 run들}

흩어진 데이터(Papers PDF / inbox MD / qdrant 벡터 / council 출력 / Obsidian 노트)를
두 레저로 묶어 "이 결론이 뭘로 나왔나"(run→papers) ↔ "이 논문이 어디 쓰였나"(paper→runs)를 추적.

Usage:
    py scripts/provenance.py new <kind> "<slug>"          # 새 run 생성 → run_id + 경로 (JSON)
    py scripts/provenance.py log <run-id> <key> <jsonval> # manifest 필드 설정 (점 표기: verdicts.reviewer)
    py scripts/provenance.py finalize <run-id>            # index.jsonl에 반영 (status=finalized)
    py scripts/provenance.py index                        # 모든 manifest → index.jsonl 재생성
    py scripts/provenance.py find "<query>"               # 과거 run 검색 (dedup/resume)
    py scripts/provenance.py env                           # 환경 스냅샷 JSON
    py scripts/provenance.py catalog build                 # 논문 catalog 재생성
    py scripts/provenance.py catalog get <arxiv_id>        # 논문 1건 조회
    py scripts/provenance.py catalog link <arxiv_id> <run-id>  # 논문↔run 연결 기록
"""
from __future__ import annotations

import contextlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8")

import os
ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
INDEX = RUNS / "index.jsonl"
CATALOG = ROOT / "catalog.json"
# Optional inbox of ingested markdown (legacy/private backends export one here).
# The self-contained backend embeds arXiv .tex directly, so INBOX may not exist — handled gracefully.
INBOX = Path(os.environ["RC_INBOX"]) if os.environ.get("RC_INBOX") else (ROOT / "inbox")
PAPERS_DIR = Path(os.environ.get("RC_PAPERS_DIR", str(Path.home() / "research_papers")))
_RC_CONFIG = Path(os.environ.get("RC_CONFIG", str(ROOT / "rc_config.yaml")))

_PKGS = ["pymatgen", "mp_api", "spglib", "sympy", "numpy", "scipy",
         "qdrant_client", "sentence_transformers", "fastmcp"]


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _slugify(text: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50]


# ── environment snapshot ────────────────────────────────────────────────────

def capture_env() -> dict:
    import importlib.metadata as md
    pkgs = {}
    for p in _PKGS:
        try:
            pkgs[p] = md.version(p)
        except Exception:  # noqa: BLE001
            pkgs[p] = None
    env = {
        "captured_at": _now(),
        "python": sys.version.split()[0],
        "packages": pkgs,
        "arxiv_snapshot_date": _today(),
        "llm_model": "claude (model: inherit)",
    }
    # best-effort qdrant collection counts (embedded — may be locked by MCP server)
    with contextlib.suppress(Exception):
        import yaml
        from qdrant_client import QdrantClient
        cfg = yaml.safe_load(_RC_CONFIG.read_text(encoding="utf-8"))["rag"]
        client = QdrantClient(path=cfg["qdrant_path"]) if "qdrant_path" in cfg \
            else QdrantClient(url=cfg["qdrant_url"])
        counts = {}
        for c in client.get_collections().collections:
            with contextlib.suppress(Exception):
                counts[c.name] = client.count(c.name).count
        env["qdrant_counts"] = counts
    return env


# ── runs ────────────────────────────────────────────────────────────────────

def _manifest_path(run_id: str) -> Path:
    return RUNS / run_id / "manifest.json"


def _read_manifest(run_id: str) -> dict:
    return json.loads(_manifest_path(run_id).read_text(encoding="utf-8"))


def _write_manifest(run_id: str, m: dict) -> None:
    _manifest_path(run_id).write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd_new(kind: str, slug: str) -> dict:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    sl = _slugify(slug)
    run_id = f"{ts}-{sl}" if sl else ts
    rdir = RUNS / run_id
    for sub in ("inputs", "council", "compute"):
        (rdir / sub).mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "kind": kind,
        "slug": sl,
        "created_at": _now(),
        "status": "open",
        "input": {},
        "llm": {"model": "claude (model: inherit)", "policy": "single-llm-inherit"},
        "agents_used": [],
        "data_state": {
            "arxiv_snapshot_date": _today(),
            "collected_arxiv_ids": [],
            "indexed_new_chunks": 0,
        },
        "env": capture_env(),
        "outputs": {},
        "verdicts": {},
        "next_action": "",
        "related_runs": [],
    }
    _write_manifest(run_id, manifest)
    return {"ok": True, "run_id": run_id, "dir": str(rdir),
            "manifest": str(_manifest_path(run_id))}


def _set_dotted(d: dict, key: str, value) -> None:
    parts = key.split(".")
    for p in parts[:-1]:
        d = d.setdefault(p, {})
    d[parts[-1]] = value


def cmd_log(run_id: str, key: str, raw_value: str) -> dict:
    try:
        value = json.loads(raw_value)
    except json.JSONDecodeError:
        value = raw_value  # treat as plain string
    m = _read_manifest(run_id)
    _set_dotted(m, key, value)
    m["updated_at"] = _now()
    _write_manifest(run_id, m)
    return {"ok": True, "run_id": run_id, "set": {key: value}}


def _index_line(m: dict) -> dict:
    return {
        "run_id": m["run_id"],
        "kind": m.get("kind"),
        "slug": m.get("slug"),
        "created_at": m.get("created_at"),
        "status": m.get("status"),
        "input": m.get("input", {}).get("value", ""),
        "topic": m.get("input", {}).get("topic", ""),
        "verdicts": m.get("verdicts", {}),
        "next_action": m.get("next_action", ""),
        "collected_arxiv_ids": m.get("data_state", {}).get("collected_arxiv_ids", []),
        "note": m.get("outputs", {}).get("note", ""),
    }


def cmd_finalize(run_id: str) -> dict:
    m = _read_manifest(run_id)
    m["status"] = "finalized"
    m["finalized_at"] = _now()
    _write_manifest(run_id, m)
    cmd_index()  # rebuild index to include this
    return {"ok": True, "run_id": run_id, "status": "finalized"}


def cmd_index() -> dict:
    RUNS.mkdir(exist_ok=True)
    lines = []
    for mf in sorted(RUNS.glob("*/manifest.json")):
        with contextlib.suppress(Exception):
            lines.append(_index_line(json.loads(mf.read_text(encoding="utf-8"))))
    INDEX.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + ("\n" if lines else ""),
                     encoding="utf-8")
    return {"ok": True, "runs_indexed": len(lines), "index": str(INDEX)}


def cmd_find(query: str) -> dict:
    q = query.lower()
    hits = []
    if INDEX.exists():
        for line in INDEX.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            hay = f"{rec.get('slug','')} {rec.get('input','')} {rec.get('topic','')}".lower()
            if q in hay:
                hits.append(rec)
    return {"ok": True, "query": query, "count": len(hits), "runs": hits}


# ── paper catalog ─────────────────────────────────────────────────────────────

def _parse_frontmatter(path: Path) -> dict:
    import yaml
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    try:
        end = text.index("---", 3)
        return yaml.safe_load(text[3:end]) or {}
    except Exception:  # noqa: BLE001
        return {}


def cmd_catalog_build() -> dict:
    papers: dict[str, dict] = {}

    # 1) indexed MDs (inbox) = source of "what is in the knowledge base"
    indexed_doc_ids: set[str] = set()
    with contextlib.suppress(Exception):
        import yaml
        from qdrant_client import QdrantClient
        cfg = yaml.safe_load(_RC_CONFIG.read_text(encoding="utf-8"))["rag"]
        client = QdrantClient(path=cfg["qdrant_path"]) if "qdrant_path" in cfg \
            else QdrantClient(url=cfg["qdrant_url"])
        res = client.scroll(collection_name="papers_kb", limit=20000, with_payload=["doc_id"])
        indexed_doc_ids = {p.payload.get("doc_id") for p in res[0] if p.payload.get("doc_id")}

    if INBOX.is_dir():
        for md in INBOX.glob("*.md"):
            fm = _parse_frontmatter(md)
            aid = str(fm.get("arxiv_id") or "").strip()
            doc_id = fm.get("doc_id") or md.stem
            key = aid or doc_id
            papers[key] = {
                "arxiv_id": aid,
                "doc_id": doc_id,
                "title": fm.get("title", ""),
                "md_path": str(md),
                "source_pdf": fm.get("source_pdf", ""),
                "source_type": fm.get("source_type", ""),
                "indexed": doc_id in indexed_doc_ids,
                "runs_referenced": [],
            }

    # 2) PDFs present but not yet ingested (gap detection)
    pdfs_total = 0
    if PAPERS_DIR.is_dir():
        ingested_pdfs = {p.get("source_pdf", "") for p in papers.values()}
        for pdf in PAPERS_DIR.glob("*.pdf"):
            pdfs_total += 1
            if str(pdf) not in ingested_pdfs:
                papers[f"pdf::{pdf.stem}"] = {
                    "arxiv_id": "", "doc_id": "", "title": pdf.stem,
                    "md_path": "", "source_pdf": str(pdf),
                    "source_type": "", "indexed": False,
                    "runs_referenced": [], "status": "pdf_not_ingested",
                }

    # 3) preserve existing runs_referenced links if catalog already exists
    if CATALOG.exists():
        with contextlib.suppress(Exception):
            old = json.loads(CATALOG.read_text(encoding="utf-8")).get("papers", {})
            for k, v in papers.items():
                if k in old and old[k].get("runs_referenced"):
                    v["runs_referenced"] = old[k]["runs_referenced"]

    catalog = {
        "generated_at": _now(),
        "counts": {
            "total_records": len(papers),
            "indexed": sum(1 for p in papers.values() if p.get("indexed")),
            "pdfs_in_papers_dir": pdfs_total,
            "pdfs_not_ingested": sum(1 for p in papers.values() if p.get("status") == "pdf_not_ingested"),
        },
        "papers": papers,
    }
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, **catalog["counts"], "catalog": str(CATALOG)}


def cmd_catalog_get(arxiv_id: str) -> dict:
    if not CATALOG.exists():
        return {"ok": False, "error": "catalog not built — run: catalog build"}
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))["papers"]
    rec = cat.get(arxiv_id) or next((v for v in cat.values() if v.get("arxiv_id") == arxiv_id), None)
    return {"ok": bool(rec), "paper": rec} if rec else {"ok": False, "error": "not found"}


def cmd_catalog_link(arxiv_id: str, run_id: str) -> dict:
    if not CATALOG.exists():
        cmd_catalog_build()
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    papers = cat["papers"]
    key = arxiv_id if arxiv_id in papers else next(
        (k for k, v in papers.items() if v.get("arxiv_id") == arxiv_id), None)
    if key is None:
        return {"ok": False, "error": f"{arxiv_id} not in catalog"}
    refs = papers[key].setdefault("runs_referenced", [])
    if run_id not in refs:
        refs.append(run_id)
    CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "arxiv_id": arxiv_id, "runs_referenced": refs}


# ── CLI ─────────────────────────────────────────────────────────────────────

def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "error": "see module docstring for usage"}))
        return 1
    a = argv[1]
    try:
        if a == "new":
            out = cmd_new(argv[2], argv[3] if len(argv) > 3 else "")
        elif a == "log":
            out = cmd_log(argv[2], argv[3], argv[4])
        elif a == "finalize":
            out = cmd_finalize(argv[2])
        elif a == "index":
            out = cmd_index()
        elif a == "find":
            out = cmd_find(argv[2])
        elif a == "env":
            out = {"ok": True, "env": capture_env()}
        elif a == "catalog":
            sub = argv[2] if len(argv) > 2 else ""
            if sub == "build":
                out = cmd_catalog_build()
            elif sub == "get":
                out = cmd_catalog_get(argv[3])
            elif sub == "link":
                out = cmd_catalog_link(argv[3], argv[4])
            else:
                out = {"ok": False, "error": "catalog: build | get <id> | link <id> <run-id>"}
        else:
            out = {"ok": False, "error": f"unknown action: {a}"}
    except Exception as e:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
