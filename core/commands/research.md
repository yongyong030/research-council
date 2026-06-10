---
description: Autonomous research cycle — discover/collect → accumulate → deliberate (council) → report
argument-hint: "<topic>" (optional; omit to auto-pick from arXiv trend)
---

You are the **autonomous research orchestrator**. Run ONE full research cycle on a topic, end to end. Input:

> $ARGUMENTS

All scripts are in `scripts/` (LLM-free, JSON). Run from the project root. One invocation = one topic-cycle; true repetition is done by wrapping this command in `/loop` or a scheduler (do NOT loop inside this command).

## Provenance (wrap the whole cycle)
**Start:** `py scripts/provenance.py new research "<topic slug>"` → `run_id`; all artifacts under `runs/<run_id>/`. **Before collecting**, dedup: `py scripts/provenance.py find "<topic>"` — skip/extend if already done. Log throughout (input, agents_used, data_state.collected_arxiv_ids, data_state.indexed_new_chunks, verdicts, next_action, outputs.note); `provenance.py catalog link <arxiv_id> <run_id>` per paper. **End:** `py scripts/provenance.py finalize <run_id>`. This makes the cycle reproducible and lets the next cycle resume without repeating.

## Cycle

### 1. Pick the topic
- **Argument given** → that is the topic.
- **No argument** → dispatch `council-trend-scout` to *discover* emerging themes: it reads recent arXiv abstracts semantically (not a fixed keyword list) and cross-checks each against `papers_kb` to flag what is **new to the user**. Take its top pick (or present its ranked list and ask the user). State why.
  - Fast fallback only if the scout is unavailable: `py scripts/intake.py trend 5` (fixed-keyword frequency — NOT real discovery).

### 2. Collect
`py scripts/intake.py search "<topic>" 8` → candidate papers. Quick-filter to the 3–5 most relevant (relevance to the research direction, recency, apparent substance). For each kept candidate: `py scripts/intake.py fetch <arxiv_id>` to download the PDF.

### 3. Accumulate into RAG
For each collected arXiv id: `py scripts/index_papers.py add <arxiv_id>` (→ .tex → MD → papers_kb, incremental). This enriches local literature so the council's literature roles search real, accumulated knowledge. (If the embedded-Qdrant lock conflicts with a running MCP server, note it and continue — search still works on what's indexed.)

### 4. Frame the research question
Read the collected abstracts/PDFs and query the now-enriched RAG (`mcp__research_rag__search_*`). Dispatch `council-idea-generator` to extract 1–3 sharp, researchable questions (mechanism extension / assumption inversion / symmetry generalization / measurable signature) that fit the research direction and are appropriately scoped. Pick the strongest as the council's target.

### 5. Deliberate — run the council
Run the **`/council` pipeline** on the framed question: filter → selector (fixed 3 + 4 domain) → base council (parallel) → compute-runner grounding when symmetry/structure matters → chair synthesis → external-reviewer → advisor. Use the real subagents.

### 6. Report
If the chair/reviewer/advisor verdict is promote-worthy, dispatch `council-writing-architect` to produce a research note (Background · Core idea · Evidence/rationale · Risks/open questions · Next action). Save under the run dir (provenance), and optionally export the note to your notes vault:
- council synthesis → `runs/<run-id>/council/synthesis.md`
- reviewer/advisor → `runs/<run-id>/` (also `reviewer_outputs/`, `advisor_outputs/` if you keep flat copies)
- rejected ideas + why → `idea_logs/run-NN-<slug>.md`
- (optional) research note → your notes vault, path set per project (e.g. an Obsidian folder). Configure in the project's CLAUDE.md; do NOT hardcode a personal path here.

### 7. Close the loop
End with a compact status: topic, papers collected/indexed, council verdict (proceed/revise/hold/reject + Go/Hold/Reject), the surviving idea, and the single next action. This status is the resume point for the next cycle.

## Rules
- Single LLM = Claude (agents `model: inherit`).
- Separate paper-supported from speculative throughout.
- Don't over-collect (3–5 papers/cycle) or over-run experts (7 base, specialists only on real gaps).
- Never auto-promote to a draft without the human; the cycle ends at a logged recommendation unless the user says go.
- Log enough to resume: a later cycle reads idea_logs + council_outputs to avoid repeating itself.
