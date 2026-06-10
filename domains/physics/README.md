# Physics domain pack (reference implementation)

Condensed-matter / orbitronics / transport. This is the reference pack — its shape is what
`domains/_template/README.md` tells you to copy.

## Experts (`agents/`)
| Agent | Judgment axis | Model |
|---|---|---|
| `council-condensed-matter-theorist` | core physical mechanism (symmetry, bands, response) | opus |
| `council-transport-theory-expert`   | transport formalism (Kubo/Boltzmann/Landauer), validity | opus |
| `council-computational-physicist`   | implementation feasibility, cost, quick tests | opus |
| `council-experimental-feasibility-expert` | measurable observables, realistic regimes | sonnet |
| `council-compute-runner`            | grounding — runs the tools below | sonnet |

## Grounding tools (`scripts/`) — LLM-free, JSON stdout
- **`symmetry.py <structure.cif>`** — space group / point group / centrosymmetry, and the
  Neumann-principle independent/allowed components of conductivity `σ_ij` and spin/orbital
  Hall `σ^k_ij` (k axial). Answers "does this response survive in this crystal's symmetry,
  with how many independent components."
- **`mp_fetch.py summary <formula>` / `structure <mp-id> --symmetry`** — Materials Project
  candidate materials and structures; chains into `symmetry.py`. Needs `MP_API_KEY` (env only).

`council-compute-runner` also writes ad-hoc `numpy`/`sympy` checks (minimal tight-binding,
orbital Berry curvature, commutator/dimension checks) and runs them via Bash.

## Install
```powershell
./install.ps1 -Target "<project>" -Domains physics
```

## Setup
- `pip install pymatgen mp-api spglib numpy scipy sympy`
- `MP_API_KEY` in your environment (Materials Project). Never hardcode it.
