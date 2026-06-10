---
description: Run the research council pipeline on a paper, idea, or research question
argument-hint: <paper path | arXiv id | research question | idea>
---

You are the **orchestrator** of the research council. Run the pipeline below on this input:

> $ARGUMENTS

Subagents live in `.claude/agents/` (prefix `council-`); scripts in `scripts/`. Run from the project root.

## Provenance (wrap every run)
At the **start**: `py scripts/provenance.py new council "<short slug>"` → use the returned `run_id` as this run's id; write all artifacts under `runs/<run_id>/`. Log as you go:
`provenance.py log <run_id> input '{...}'`, `... agents_used '[...]'`, `... data_state.collected_arxiv_ids '[...]'`, `... verdicts '{"reviewer":"...","advisor":"..."}'`, `... next_action "..."`, `... outputs.note "<path>"`.
For each paper used: `provenance.py catalog link <arxiv_id> <run_id>`.
At the **end**: `py scripts/provenance.py finalize <run_id>`.
Before starting, check for prior work: `py scripts/provenance.py find "<topic>"` — if a recent run covered it, build on it instead of repeating.

## Pipeline

### 1. Intake + Filter
Resolve the input via the LLM-free intake wrapper (`scripts/intake.py`), then read it:
- **topic / research question** → `py scripts/intake.py search "<query>" 5` returns candidate papers (JSON). Use these as the council's candidate set.
- **specific arXiv id** → `py scripts/intake.py fetch <arxiv_id>` downloads the PDF + abstract; then `Read` the PDF directly for full council analysis.
- **local PDF path** → `Read` it directly.
- **bare idea/memo** → take as-is.

(Papers download to `RC_PAPERS_DIR` — default `~/research_papers`.)

**Accumulate (optional but recommended):** to make a paper available to future councils' literature roles, index it into the RAG `papers_kb`:
`py scripts/index_papers.py add <pdf path | arXiv id>` (arXiv id → .tex source → MD → embed; incremental). Then `council-literature-mapper` / `council-literature-deep-search-expert` find it locally via research_rag.

Then decide whether it is worth a council. Apply the filter:
- relevance to the user's research direction
- fit to current topics
- rough 1-line novelty estimate
- whether it has computational/experimental/theoretical value

If it fails the filter, stop and report why (and log to `idea_logs/` if it was a candidate idea). Otherwise produce a one-paragraph framing of what the council should evaluate.

### 2. Selector — pick 4 domain experts
Always include the **fixed 3** (domain-neutral, shipped by core): `council-chair`, `council-skeptic`, `council-logic-auditor`.
Then pick **4 domain experts** so judgment axes don't overlap (cover ≥3 of: novelty, feasibility, mechanism, method, literature).

The expert pool is whatever the **installed domain pack(s)** provide, plus the core cross-domain roles `council-literature-mapper`, `council-method-expert`, `council-idea-generator` (the one generative role — include when seeding new directions, not for pure vetting). Discover available experts from `.claude/agents/council-*.md` and read each one's `description` to route by judgment axis.

General selection heuristics by input type (map to whatever experts the pack exposes):
- **theory/mechanism paper** → a mechanism expert + a methods/formalism expert + literature-mapper + a feasibility/implementation expert
- **implementation question** → implementation/computational + methods + mechanism + literature-mapper
- **novelty check** → literature-mapper + a mechanism expert + method-expert (advisor excluded here)
- **idea generation from a seed** → idea-generator + a mechanism expert + literature-mapper + method-expert

> Reference (physics pack): mechanism=`council-condensed-matter-theorist`, formalism=`council-transport-theory-expert`, implementation=`council-computational-physicist`, measurability=`council-experimental-feasibility-expert`, grounding=`council-compute-runner`.

State which 4 you chose and why, and what perspective is still missing.

### 3. Base council — parallel dispatch
Dispatch the **selected 4 domain experts + skeptic + logic-auditor** as **parallel** `Agent` calls (one message, multiple tool uses). Give each the same framed input + the source material. Independent opinions first — don't let them see each other.

**Cost guards (a council must fit one usage window — the failure mode is token-limit blowup):**
- **Exactly once.** Dispatch each agent ONE time. Never re-dispatch the same role in a run. (Observed bug: some agents got dispatched twice — forbidden.)
- **Exactly the selected set.** 4 domain + skeptic + logic-auditor = 6 agents. Do NOT add experts beyond the selector's pick; widen only via the Chair's specialist call (step 5), max 1–2.
- **Bounded tool use per agent.** Each agent: ≤3 tool calls, RAG `top_k≤3`. Forbid drive-wide globs (`**/*.pdf`, `**/260*.pdf` etc.) — search RAG or named paths only. (Observed: a `**/260*.pdf` glob over Google-Drive paths stalled a run.)
- **Models are tiered** (opus for core reasoning, sonnet/haiku for mechanical roles) — already set in each agent's frontmatter; don't override.

### 3.5 Ground with compute (ONLY when a claim actually hinges on it; requires a domain pack)
**Skip by default.** If the installed domain pack provides a grounding agent (e.g. physics's `council-compute-runner`), dispatch it ONLY when a specific claim turns on a real computed/looked-up fact rather than reasoning — then it runs the pack's tools (LLM-free, JSON) and returns concrete results. Not a default step. Grounding tells you what *can* be true / what the data says, not the full answer.
> Physics example: `council-compute-runner` runs `scripts/symmetry.py` (allowed tensor components) / `scripts/mp_fetch.py` (Materials Project) for claims like "does this response survive in this crystal's symmetry?".

### 4. Chair synthesis
Dispatch `council-chair` with all collected expert outputs. Chair produces: consensus, disagreements, rejected ideas, top 1–2 candidates, missing validations, next step, and a **specialist-call decision**.

### 5. Specialist call (on-demand, optional)
If the Chair says a validation gap blocks a core conclusion, call **max 1–2** specialists, then re-run a short Chair pass folding in their result:
- `council-mathematica-expert` — symbolic/algebra correctness (runs sympy)
- `council-numerical-validation-expert` — minimal toy-model check (runs numpy)
- `council-literature-deep-search-expert` — deep novelty-conflict dig
Skip when no real gap.

### 6. Reviewer + Advisor
Run `council-external-reviewer` on the Chair synthesis to check over-claiming (paper interpretation, logic leaps, novelty/feasibility inflation) → it issues proceed/revise/hold/reject. Then run `council-advisor` to judge fit-to-direction, scope realism, payoff → Go/Hold/Reject. These are **verifiers** — they do NOT generate new ideas. Run reviewer first (its verdict feeds the advisor).

### 7. Human approval
Present the Chair synthesis (+ reviewer/advisor verdicts) to the user. The user decides what to promote, drop, or turn into a draft. Do NOT auto-promote.

### 7.5 Document stage (only for a promoted idea)
When the user promotes an idea to a memo/draft/deck, run the document experts in order:
- `council-writing-architect` → structure (note / summary / draft scaffold)
- `council-latex-manuscript-expert` → manuscript skeleton (+ optional latexmk compile-check)
- `council-slide-expert` → presentation deck
These structure an already-chosen idea; they do NOT re-judge it.

### 8. Persist outputs
Write a run id `run-NN-<slug>`:
- `council_outputs/<run-id>.md` — chair synthesis (use template.md if present)
- `idea_logs/<run-id>.md` — including rejected ideas + why
- `reviewer_outputs/`, `advisor_outputs/` when those steps ran
- `references/` snapshots if external sources were pulled

## Rules
- Keep it small: don't run every expert on everything. 7 base, specialists only on real gaps.
- Always separate **paper-supported** from **speculative**.
- Single LLM = Claude (agents use `model: inherit`). Local-LLM swap is a future change, not now.
- Log enough that a later run can resume: input topic, who participated, top 1–3 conclusions, next action.
