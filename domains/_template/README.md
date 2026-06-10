# Domain Pack Template

A **domain pack** teaches the generic research council about one field. The core engine
(chair, skeptic, reviewer, advisor, literature/document/numerical roles, provenance, RAG)
is domain-neutral; a pack adds the *subject-matter experts* and *grounding tools*.

`physics/` is the reference implementation — copy its shape.

## Layout
```
domains/<your-domain>/
  agents/        domain expert subagents (council-<role>.md)
  scripts/       grounding tools the experts call (LLM-free, JSON stdout)
  commands/      (optional) domain-specific slash commands
  README.md      what this pack adds + tool setup
```

## 1. Domain expert agents (`agents/`)
Add 3–6 experts covering the judgment axes of your field. Each is a standard Claude Code
subagent (`council-<name>.md`) with frontmatter:

```yaml
---
name: council-<role>
description: <one line — when the orchestrator should dispatch this expert>
model: opus      # core reasoning. Use sonnet/haiku for mechanical roles.
tools: Read, Grep, Glob, mcp__research_rag__search_all   # add domain MCP/Bash as needed
---
```
Body: Role · When to invoke · Focus · Hard constraints (Avoid) · Output format · Reference policy.
Keep each expert to a distinct judgment axis (mechanism / method / feasibility / prior-art …)
so the selector can pick a non-overlapping 4.

Mirror physics's experts: condensed-matter-theorist (mechanism), transport (formalism),
computational (feasibility), experimental-feasibility (measurability), compute-runner (tools).

## 2. Grounding tools (`scripts/`)
The **compute-runner** equivalent turns claims into checked facts. Tools must be:
- **LLM-free** — pure computation/data, deterministic.
- **JSON stdout** — `{"ok": true, ...}` so the agent parses results.
- **Self-contained** — read secrets from env (never hardcode), bounded runtime.

Physics ships `symmetry.py` (crystal symmetry → allowed tensor components) and
`mp_fetch.py` (Materials Project structures). Your field's analogues: a database fetcher
+ a domain calculator the experts can call via Bash.

## 3. Wire the selector (optional)
The core `/council` selector picks experts by input type. To bias toward your pack's
experts, add a domain `commands/council-<domain>.md` or document defaults in your README.

## 4. Install
```
./install.ps1 -Target "<project>" -Domains <your-domain>
```
core + your pack merge into the project's `.claude/`. Combine packs: `-Domains physics,<yours>`.

## Checklist
- [ ] 3–6 experts, distinct axes, tiered models
- [ ] ≥1 grounding tool (LLM-free, JSON)
- [ ] no secrets hardcoded; no personal data committed
- [ ] README: what it adds + tool/env setup
