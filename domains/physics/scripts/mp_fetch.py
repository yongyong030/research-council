"""
mp_fetch.py — Materials Project structure + electronic features (LLM-free).

Reads the API key from the MP_API_KEY environment variable (never hardcoded, so the
script is safe to publish). Set it in .claude/settings.json (env block) or your shell.

Usage:
    py scripts/mp_fetch.py summary <formula>            # candidates by formula (id, SG, metal, gap)
    py scripts/mp_fetch.py structure <material_id>      # download structure → CIF in structures/
    py scripts/mp_fetch.py structure <material_id> --symmetry   # + run symmetry.py on it
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
STRUCT_DIR = ROOT / "structures"


def _key() -> str:
    k = (os.environ.get("MP_API_KEY") or os.environ.get("PMG_MAPI_KEY") or "").strip()
    if not k:
        raise RuntimeError("MP_API_KEY not set (put it in .claude/settings.json env block)")
    return k


def cmd_summary(formula: str) -> dict:
    from mp_api.client import MPRester

    with MPRester(_key()) as mpr:
        docs = mpr.materials.summary.search(
            formula=formula,
            fields=["material_id", "formula_pretty", "symmetry", "is_metal",
                    "band_gap", "energy_above_hull", "nsites"],
        )
    out = []
    for d in docs:
        out.append({
            "material_id": str(d.material_id),
            "formula": d.formula_pretty,
            "space_group": d.symmetry.symbol if d.symmetry else None,
            "space_group_number": d.symmetry.number if d.symmetry else None,
            "is_metal": d.is_metal,
            "band_gap": d.band_gap,
            "e_above_hull": d.energy_above_hull,
            "nsites": d.nsites,
        })
    out.sort(key=lambda r: (r["e_above_hull"] if r["e_above_hull"] is not None else 9e9))
    return {"ok": True, "formula": formula, "count": len(out), "candidates": out}


def cmd_structure(material_id: str, run_symmetry: bool = False) -> dict:
    from mp_api.client import MPRester

    STRUCT_DIR.mkdir(exist_ok=True)
    with MPRester(_key()) as mpr:
        struct = mpr.get_structure_by_material_id(material_id)
    cif_path = STRUCT_DIR / f"{material_id}.cif"
    struct.to(filename=str(cif_path))
    res = {
        "ok": True,
        "material_id": material_id,
        "formula": struct.composition.reduced_formula,
        "cif": str(cif_path),
        "nsites": len(struct),
    }
    if run_symmetry:
        sym = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "symmetry.py"), str(cif_path)],
            capture_output=True, text=True, encoding="utf-8",
        )
        with contextlib.suppress(Exception):
            res["symmetry"] = json.loads(sym.stdout)
    return res


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(json.dumps({"ok": False, "error": "usage: summary <formula> | structure <id> [--symmetry]"}))
        return 1
    action = argv[1]
    try:
        if action == "summary":
            out = cmd_summary(argv[2])
        elif action == "structure":
            out = cmd_structure(argv[2], run_symmetry="--symmetry" in argv)
        else:
            out = {"ok": False, "error": f"unknown action: {action}"}
    except Exception as e:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
