"""
arxiv.py — self-contained arXiv collection backend (no external project deps).

Replaces the author's paper_collector/trend_scanner/ingest_paper for the PUBLIC build.
arXiv-first by design: downloads .tex source (best for equations) → normalized markdown.
Dropped (vs the private backend): markitdown PDF extraction, Zotero registration, LLM
equation cleanup. Physics/CS/math arXiv coverage is high, so the loss is small.

Deps: requests, pyyaml (stdlib otherwise).

API (imported by intake.py / discover.py / index_papers.py):
    search(query, n)            -> list[dict]   arXiv metadata
    recent(categories, n)       -> list[dict]   recent submissions (for discovery)
    fetch_abstract(arxiv_id)    -> (title, abstract)
    download_pdf(paper, dir)    -> Path|None
    to_markdown(arxiv_id, ...)  -> (doc_id, md_text)   normalized MD for RAG ingest
"""
from __future__ import annotations

import re
import tarfile
import time
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

# Prefer defusedxml (hardens against XXE / billion-laughs); fall back to stdlib.
# arXiv's API is a trusted endpoint, but this is published code — default to safe.
try:
    import defusedxml.ElementTree as ET  # type: ignore
except ImportError:  # pragma: no cover
    import xml.etree.ElementTree as ET

ATOM = "http://www.w3.org/2005/Atom"
API = "https://export.arxiv.org/api/query"
SRC = "https://arxiv.org/src/{aid}"
ABS = "https://arxiv.org/abs/{aid}"
_UA = {"User-Agent": "research-council/arxiv-backend"}

DEFAULT_CATEGORIES = ["cond-mat.mes-hall", "cond-mat.str-el",
                      "cond-mat.mtrl-sci", "physics.comp-ph"]


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _query(params: dict, timeout: int = 30) -> list[ET.Element]:
    url = API + "?" + urllib.parse.urlencode(params)
    root = ET.fromstring(_get(url, timeout))
    return root.findall(f"{{{ATOM}}}entry")


def _parse_entry(e: ET.Element) -> dict:
    def txt(tag):
        el = e.find(f"{{{ATOM}}}{tag}")
        return (el.text or "").strip() if el is not None else ""
    aid = txt("id").split("/abs/")[-1]
    authors = [a.find(f"{{{ATOM}}}name").text
               for a in e.findall(f"{{{ATOM}}}author")
               if a.find(f"{{{ATOM}}}name") is not None]
    return {
        "arxiv_id": aid,
        "title": txt("title").replace("\n", " ").strip(),
        "abstract": txt("summary").replace("\n", " ").strip(),
        "authors": authors,
        "year": txt("published")[:4],
        "pdf_url": f"https://arxiv.org/pdf/{aid}.pdf",
    }


def search(query: str, n: int = 5) -> list[dict]:
    entries = _query({"search_query": f"all:{query}", "sortBy": "relevance",
                      "sortOrder": "descending", "start": 0, "max_results": n})
    return [_parse_entry(e) for e in entries]


def recent(categories: list[str] | None = None, n: int = 80, per_cat: int = 80) -> list[dict]:
    cats = categories or DEFAULT_CATEGORIES
    seen, out = set(), []
    for cat in cats:
        for e in _query({"search_query": f"cat:{cat}", "sortBy": "submittedDate",
                         "sortOrder": "descending", "start": 0, "max_results": per_cat}):
            p = _parse_entry(e)
            if p["arxiv_id"] and p["arxiv_id"] not in seen:
                seen.add(p["arxiv_id"])
                out.append(p)
        time.sleep(0.5)
    return out[:n]


def fetch_abstract(arxiv_id: str) -> tuple[str, str]:
    entries = _query({"id_list": arxiv_id, "max_results": 1}, timeout=15)
    if not entries:
        return "", ""
    p = _parse_entry(entries[0])
    return p["title"], p["abstract"]


def download_pdf(paper: dict, papers_dir: Path) -> Path | None:
    safe = "".join(c for c in paper["title"][:60] if c.isalnum() or c in " -_").strip()
    dest = papers_dir / f"{paper.get('year', '')}_{safe}.pdf"
    if dest.exists():
        return dest
    try:
        papers_dir.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(_get(paper["pdf_url"], timeout=60))
        time.sleep(2)
        return dest
    except Exception:  # noqa: BLE001
        return None


# ── .tex source → normalized markdown ────────────────────────────────────────

def _extract_tex(arxiv_id: str) -> str | None:
    try:
        raw = _get(SRC.format(aid=arxiv_id), timeout=30)
    except Exception:  # noqa: BLE001
        return None
    if raw[:2] != b"\x1f\x8b":          # not gzip → single tex
        try:
            return raw.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
    try:
        with tarfile.open(fileobj=BytesIO(raw), mode="r:*") as tar:
            texs = [m for m in tar.getmembers() if m.name.endswith(".tex")]
            if not texs:
                return None
            main = next((f for f in texs if "main" in f.name.lower()), None) \
                or max(texs, key=lambda m: m.size)
            f = tar.extractfile(main)
            return f.read().decode("utf-8", "replace") if f else None
    except Exception:  # noqa: BLE001
        return None


def _parse_tex(tex: str) -> dict:
    title = ""
    m = re.search(r'\\title\s*(?:\[.*?\])?\s*\{([^}]+)\}', tex, re.DOTALL)
    if m:
        title = re.sub(r'\s+', ' ', re.sub(r'\\[a-zA-Z]+\{?', '', m.group(1))).strip()
    abm = re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', tex, re.DOTALL)
    abstract = abm.group(1).strip() if abm else ""
    dm = re.search(r'\\begin\{document\}(.*?)(?:\\end\{document\}|$)', tex, re.DOTALL)
    body = dm.group(1).strip() if dm else tex
    return {"title": title, "abstract": abstract, "body": body}


def to_markdown(arxiv_id: str, project: str = "") -> tuple[str, str] | None:
    """Return (doc_id, markdown) for RAG ingest, or None if source unavailable."""
    meta = {"arxiv_id": arxiv_id}
    title, abstract = fetch_abstract(arxiv_id)
    meta["title"], meta["abstract"] = title, abstract

    tex = _extract_tex(arxiv_id)
    if tex:
        p = _parse_tex(tex)
        meta["title"] = p["title"] or title or arxiv_id
        meta["abstract"] = abstract or p["abstract"]
        content, src_type = p["body"], "arxiv_tex"
    else:
        if not title:
            return None
        content, src_type = abstract or "(abstract only)", "abstract_only"

    doc_id = f"paper_{arxiv_id.replace('.', '_').replace('/', '_')}"
    import yaml
    from datetime import datetime
    fm = {
        "doc_id": doc_id, "title": meta["title"], "doc_type": "external_literature",
        "source_type": src_type, "arxiv_id": arxiv_id,
        "arxiv_url": ABS.format(aid=arxiv_id), "project": project,
        "privacy_level": "runtime_context_allowed",
        "created_at": datetime.now().strftime("%Y-%m-%d"),
    }
    fm_str = yaml.dump(fm, allow_unicode=True, default_flow_style=False)
    md = (f"---\n{fm_str}---\n\n# Abstract\n\n{meta['abstract'] or '(see paper)'}\n\n"
          f"# Content\n\n{content[:8000]}{'...' if len(content) > 8000 else ''}\n\n"
          f"# Retrieval keywords\n\n{meta['title']}\n")
    return doc_id, md
