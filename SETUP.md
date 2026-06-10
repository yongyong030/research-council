# Setup — a verified reference configuration

This is the **actual setup the author runs**, with the engineering lessons learned getting
there. It is meant to be read by *your* Claude Code: point it at this file and it can
reproduce a working environment. Replace the `<...>` placeholders with your paths/keys.

Platform notes are Windows (PowerShell + `py` launcher); adapt commands for macOS/Linux.

---

## 1. Python deps
```
pip install requests pyyaml sentence-transformers qdrant-client fastmcp defusedxml
# physics domain pack:
pip install pymatgen mp-api spglib numpy scipy sympy
```
Verified versions (not required, just what's known-good): qdrant-client 1.18, fastmcp 3.2,
sentence-transformers 5.x, pymatgen 2026.x, spglib 2.7, Python 3.14.

## 2. Vector DB — Qdrant in **server mode** (important)
**Lesson learned the hard way:** the embedded/local Qdrant (`qdrant_path`) takes a single
process lock. The moment the RAG MCP server holds it, concurrent ingestion fails — which
breaks the autonomous loop (search + index happen together). **Use server mode.**

1. Install the Qdrant binary (`qdrant.exe` on Windows). Put a server config next to it:
   ```yaml
   # qdrant-server.yaml
   storage:   { storage_path: "<DATA_DIR>", snapshots_path: "<SNAP_DIR>" }
   service:   { host: 127.0.0.1, http_port: 6333, grpc_port: 6334, enable_cors: true }
   telemetry_disabled: true
   ```
2. Start it (idempotent helper): `scripts/qdrant_serve.ps1` — checks `:6333`, starts hidden if down.
3. If you already built data in **embedded** mode and switch to server mode, the on-disk
   formats differ (`collection/` singular vs `collections/` plural). Migrate without
   re-embedding (copies vectors): `scripts/migrate_to_server.py "<EMBEDDED_PATH>" "http://127.0.0.1:6333"`.

## 3. RAG config
Copy `rc_config.yaml.example` → `rc_config.yaml` at the project root:
```yaml
rag:
  qdrant_url: "http://127.0.0.1:6333"
  embedding_model: "intfloat/multilingual-e5-large-instruct"   # known-good, 1024-dim, multilingual
  reranker_model:  "Alibaba-NLP/gte-reranker-modernbert-base"  # known-good
  vector_size: 1024
  collection: "papers_kb"
```

## 4. MCP servers (in your Claude Code config)
Register the bundled RAG server so literature agents can query:
```json
{ "mcpServers": {
    "research_rag": { "type": "stdio", "command": "py",
                      "args": ["-u", "<PROJECT>/scripts/rag_mcp_server.py"] }
}}
```
**Lesson:** if `research_rag` is registered **globally**, every Claude session spawns its own
MCP process; abnormally-closed sessions leave orphans that pile up (each loads the embedding
model → RAM bloat). Two mitigations, both used here:
- Server-mode Qdrant means concurrent MCP instances are *fine* (no lock fight).
- A logon task cleans orphaned MCP processes + starts Qdrant. See `scripts/boot_rag.ps1`;
  on Windows without admin rights, drop a `.vbs` in the Startup folder that runs it hidden
  (Task Scheduler needs admin; Startup folder doesn't).

## 5. Secrets / env (never commit)
- `MP_API_KEY` — Materials Project (physics pack). Read from env only; never hardcode.
  Set per-machine: `setx MP_API_KEY "<your-key>"` (new shells), or your shell profile.
- `RC_PAPERS_DIR` — where PDFs download (default: `~/research_papers`).
- `RC_ARXIV_CATS` — comma-separated arXiv categories for discovery (default: cond-mat + comp-ph).

## 6. Cost / model tiering (lesson from real runs)
A full `/council` once blew through the usage limit. Two root causes, both fixed in the shipped
config; keep them:
- **Tiered models** (set in each agent's `model:` frontmatter): reasoning/synthesis/judgment
  → `opus`; mechanical/structural roles (skeptic, logic-auditor, method, document, numerical,
  compute-runner) → `sonnet`; trivial structuring (slide) → `haiku`. Roughly opus≈8 / sonnet≈11
  / haiku≈1 across the 20 agents.
- **Cost guards in `/council`**: each agent dispatched exactly once; only the selected 4 domain
  experts + skeptic + logic-auditor (widen only via the chair's specialist call); bounded tool
  use (≤3 calls, RAG `top_k≤3`); **no drive-wide globs** (`**/*.pdf` over a synced-drive path
  stalled a run). With tiering on, one full council fit comfortably in a usage window (a heavy
  run with real numerics ≈ a third of a 5-hour budget; the cost is the *computation*, not the
  base agents — so don't shrink the council to save tokens, tier it).

## 7. First run
```
./install.ps1 -Target "<PROJECT>" -Domains physics   # merge core + physics into <PROJECT>/.claude
# in <PROJECT>, with Claude Code:
/council "<a paper, arXiv id, or research question>"
```
Every run is recorded under `runs/<id>/` (manifest = models, inputs, RAG state, verdicts) and
papers are cross-linked in `catalog.json` — so `provenance.py find "<topic>"` dedups future
runs and the autonomous `/research` loop won't repeat itself.
