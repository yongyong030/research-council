"""
rag_mcp_server.py — research_rag MCP server (self-contained).

Exposes the bundled rag_store.search to the council's literature agents via MCP.
Register in the project's .mcp.json / .claude config as `research_rag`.

Deps: fastmcp (+ rag_store deps: sentence-transformers, qdrant-client, pyyaml).

    py scripts/rag_mcp_server.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend import rag_store  # noqa: E402

from fastmcp import FastMCP  # noqa: E402

mcp = FastMCP("research_rag")


@mcp.tool()
def search_papers(query: str, top_k: int = 3) -> list[dict]:
    """Search indexed research papers for relevant passages."""
    return rag_store.search(query, top_k=top_k)


@mcp.tool()
def search_all(query: str, top_k: int = 5) -> list[dict]:
    """Search the knowledge base for relevant passages."""
    return rag_store.search(query, top_k=top_k)


# alias kept for parity with the council agents' tool list
@mcp.tool()
def search_notes(query: str, top_k: int = 3) -> list[dict]:
    """Search indexed notes/literature for relevant passages."""
    return rag_store.search(query, top_k=top_k)


if __name__ == "__main__":
    mcp.run()
