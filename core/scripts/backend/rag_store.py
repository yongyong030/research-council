"""
rag_store.py — self-contained RAG store: chunk → embed → Qdrant; and search (LLM-free).

Replaces the author's rag/ingest.py + rag/mcp_server.py for the PUBLIC build. Heading-aware
chunking with equation protection, e5-style embeddings, Qdrant upsert/search with reranking.
Incremental by doc_id. Server mode recommended (embedded single-locks under concurrency).

Deps: sentence-transformers, qdrant-client, pyyaml.

Config (rc_config.yaml at project root, or RC_CONFIG env):
    rag:
      qdrant_url: "http://127.0.0.1:6333"   # or qdrant_path for embedded
      embedding_model: "intfloat/multilingual-e5-large-instruct"
      reranker_model:  "Alibaba-NLP/gte-reranker-modernbert-base"
      vector_size: 1024
      collection: "papers_kb"

API:
    index_markdown(doc_id, md_text)  -> int   new chunks (0 if already indexed)
    search(query, top_k)             -> list[dict]
"""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Any

import yaml

_QUERY_INSTRUCTION = ("Instruct: Given a research question, retrieve relevant passages "
                      "that help answer the question\nQuery: ")
MAX_CHUNK = 1800
_embedder = _reranker = _client = _cfg = None


def _config() -> dict:
    global _cfg
    if _cfg is None:
        path = Path(os.environ.get("RC_CONFIG", "rc_config.yaml"))
        if not path.exists():
            path = Path(__file__).resolve().parent.parent.parent.parent / "rc_config.yaml"
        _cfg = yaml.safe_load(path.read_text(encoding="utf-8"))["rag"]
    return _cfg


def _models():
    global _embedder, _reranker, _client
    if _embedder is None:
        import contextlib
        import sys
        from sentence_transformers import SentenceTransformer, CrossEncoder
        from qdrant_client import QdrantClient
        cfg = _config()
        with contextlib.redirect_stdout(sys.stderr):
            _embedder = SentenceTransformer(cfg["embedding_model"])
            _reranker = CrossEncoder(cfg["reranker_model"]) if cfg.get("reranker_model") else None
        _client = (QdrantClient(url=cfg["qdrant_url"]) if cfg.get("qdrant_url")
                   else QdrantClient(path=cfg["qdrant_path"]))
    return _embedder, _reranker, _client


# ── chunking (heading-aware, equation-preserving) ────────────────────────────

def _protect_eq(text: str) -> tuple[str, list[str]]:
    eqs: list[str] = []
    def sub(m):
        eqs.append(m.group(0))
        return f"\x00EQ{len(eqs)-1}\x00"
    text = re.sub(r'\$\$[\s\S]*?\$\$', sub, text)
    text = re.sub(r'(?<!\$)\$[^$\n]+?\$(?!\$)', sub, text)
    return text, eqs


def _restore_eq(text: str, eqs: list[str]) -> str:
    for i, eq in enumerate(eqs):
        text = text.replace(f"\x00EQ{i}\x00", eq)
    return text


def _parse_md(md: str) -> tuple[dict, str]:
    if md.startswith("---"):
        end = md.index("---", 3)
        return yaml.safe_load(md[3:end]) or {}, md[end + 3:].strip()
    return {}, md


def _chunk(body: str, meta: dict) -> list[dict]:
    protected, eqs = _protect_eq(body)
    parts = re.split(r'\n(#{1,3} .+)', protected)
    chunks, heading, buf = [], "Introduction", ""

    def flush(h, t):
        t = _restore_eq(t.strip(), eqs)
        if not t:
            return
        title = meta.get("title", "")
        for seg in ([t] if len(t) <= MAX_CHUNK else _split(t)):
            chunks.append({
                "doc_id": meta.get("doc_id", ""), "title": title, "heading": h,
                "privacy_level": meta.get("privacy_level", "runtime_context_allowed"),
                "text": f"# {title}\n## {h}\n\n{seg}",
            })

    def _split(t):
        out, b = [], ""
        for para in t.split("\n\n"):
            if len(b) + len(para) > MAX_CHUNK and b:
                out.append(b.strip()); b = para + "\n\n"
            else:
                b += para + "\n\n"
        if b.strip():
            out.append(b.strip())
        return out

    for part in parts:
        if re.match(r'#{1,3} .+', part):
            flush(heading, buf); heading, buf = part.lstrip('#').strip(), ""
        else:
            buf += part
    flush(heading, buf)
    return chunks


# ── public API ────────────────────────────────────────────────────────────────

def _ensure_collection(client, name: str, size: int):
    from qdrant_client.models import Distance, VectorParams
    if name not in {c.name for c in client.get_collections().collections}:
        client.create_collection(name, vectors_config=VectorParams(size=size, distance=Distance.COSINE))


def _indexed_doc_ids(client, name: str) -> set:
    try:
        pts, _ = client.scroll(collection_name=name, limit=20000, with_payload=["doc_id"])
        return {p.payload.get("doc_id") for p in pts if p.payload.get("doc_id")}
    except Exception:  # noqa: BLE001
        return set()


def index_markdown(doc_id: str, md_text: str) -> int:
    from qdrant_client.models import PointStruct
    embedder, _, client = _models()
    cfg = _config()
    coll, size = cfg.get("collection", "papers_kb"), cfg.get("vector_size", 1024)
    _ensure_collection(client, coll, size)
    if doc_id in _indexed_doc_ids(client, coll):
        return 0
    meta, body = _parse_md(md_text)
    meta.setdefault("doc_id", doc_id)
    chunks = _chunk(body, meta)
    if not chunks:
        return 0
    vecs = embedder.encode([c["text"] for c in chunks], normalize_embeddings=True).tolist()
    client.upsert(collection_name=coll, points=[
        PointStruct(id=str(uuid.uuid4()), vector=v, payload=c) for c, v in zip(chunks, vecs)])
    return len(chunks)


def search(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    embedder, reranker, client = _models()
    cfg = _config()
    coll = cfg.get("collection", "papers_kb")
    if coll not in {c.name for c in client.get_collections().collections}:
        return []
    vec = embedder.encode([_QUERY_INSTRUCTION + query], normalize_embeddings=True).tolist()[0]
    pts = client.query_points(collection_name=coll, query=vec, limit=top_k * 2,
                              with_payload=True).points
    raw = [p for p in pts if p.payload.get("privacy_level") == "runtime_context_allowed"]
    if not raw:
        return []
    if reranker:
        scores = reranker.predict([(query, p.payload["text"]) for p in raw])
        raw = [p for _, p in sorted(zip(scores, raw), key=lambda x: x[0], reverse=True)]
        score_of = dict(zip([id(p) for p in raw], sorted(scores, reverse=True)))
    return [{"title": p.payload.get("title", ""), "heading": p.payload.get("heading", ""),
             "text": p.payload["text"],
             "score": float(score_of[id(p)]) if reranker else None}
            for p in raw[:top_k]]
