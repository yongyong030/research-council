---
description: Discover emerging research topics from recent arXiv, flagged by what's new to you
argument-hint: (none)
---

Dispatch `council-trend-scout` to discover emerging research themes.

It pulls recent arXiv abstracts (`py scripts/discover.py recent 80`), extracts emergent
themes **semantically** (not from a fixed keyword list), cross-checks each against the
user's accumulated `papers_kb` via research_rag, and returns a ranked list flagging
**novelty-to-user** (new / partially-known / known) and direction alignment, ending with a top pick.

Present the scout's ranked output. If the user wants to act on a pick, suggest:
`/research "<theme>"` (full cycle) or `/council "<sharp question>"` (single deliberation).
