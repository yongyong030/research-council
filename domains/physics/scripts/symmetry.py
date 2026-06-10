"""
symmetry.py — crystal symmetry + Neumann-principle allowed tensor components (LLM-free).

Given a structure, report space group / point group / centrosymmetry, and the
symmetry-allowed independent nonzero components of:
  - rank-2 polar conductivity      sigma_ij        (charge transport, incl. AHE antisym part)
  - rank-3 spin/orbital Hall        sigma^k_ij      (k = angular-momentum index, AXIAL/pseudovector)

Method (Neumann's principle): for each point-group operation R (Cartesian), build the
tensor representation D(R); the projector P = <D(R)> averaged over the group projects onto
the symmetry-invariant subspace. Its rank = number of independent components; the support of
an orthonormal basis of that subspace = the allowed nonzero components.

Usage:
    py scripts/symmetry.py <structure file: .cif/POSCAR/.vasp>
    py scripts/symmetry.py --formula-lattice  (not supported; pass a file)
"""
from __future__ import annotations

import contextlib
import json
import sys
from itertools import product

import numpy as np

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8")

_AX = "xyz"


def _label2(i: int, j: int) -> str:
    return f"sigma_{_AX[i]}{_AX[j]}"


def _label3(k: int, i: int, j: int) -> str:
    # spin/orbital Hall: J_i^k = sigma^k_ij E_j  → component sigma^{k}_{ij}
    return f"sigma^{_AX[k]}_{_AX[i]}{_AX[j]}"


def _invariant_components(ops: list[np.ndarray], rank: int, axial_index: int | None) -> dict:
    """Independent count + allowed nonzero components for a tensor under the point group.

    rank: 2 or 3. axial_index: which tensor slot is a pseudovector (gets det(R)); None = all polar.
    """
    dim = 3 ** rank
    P = np.zeros((dim, dim))
    idx = list(product(range(3), repeat=rank))
    pos = {t: n for n, t in enumerate(idx)}

    for R in ops:
        detR = np.linalg.det(R)
        D = np.zeros((dim, dim))
        for a, ta in enumerate(idx):          # output component
            for b, tb in enumerate(idx):      # input component
                val = 1.0
                for slot in range(rank):
                    val *= R[ta[slot], tb[slot]]
                if axial_index is not None:
                    val *= detR
                D[a, b] = val
        P += D
    P /= len(ops)

    # invariant subspace = eigenvectors of P with eigenvalue ~1
    w, V = np.linalg.eigh((P + P.T) / 2)
    basis = V[:, w > 0.5]
    n_indep = basis.shape[1]

    # allowed nonzero components = support across an orthonormal basis
    support = np.zeros(dim)
    for c in range(n_indep):
        support += np.abs(basis[:, c])
    allowed = [idx[n] for n in range(dim) if support[n] > 1e-6]

    if rank == 2:
        labels = [_label2(*t) for t in allowed]
    else:
        labels = [_label3(*t) for t in allowed]

    return {"n_independent": int(n_indep), "allowed_components": labels}


def analyze(structure_file: str) -> dict:
    from pymatgen.core import Structure
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    struct = Structure.from_file(structure_file)
    sga = SpacegroupAnalyzer(struct, symprec=1e-3)

    sg_symbol = sga.get_space_group_symbol()
    sg_number = sga.get_space_group_number()
    point_group = sga.get_point_group_symbol()
    crystal_system = sga.get_crystal_system()

    # Cartesian point-group operations
    pg_ops = sga.get_point_group_operations(cartesian=True)
    ops = [op.rotation_matrix for op in pg_ops]
    centro = any(np.allclose(R, -np.eye(3), atol=1e-3) for R in ops)

    cond = _invariant_components(ops, rank=2, axial_index=None)
    shc = _invariant_components(ops, rank=3, axial_index=0)  # k slot axial

    return {
        "ok": True,
        "structure_file": structure_file,
        "formula": struct.composition.reduced_formula,
        "space_group_symbol": sg_symbol,
        "space_group_number": sg_number,
        "point_group": point_group,
        "crystal_system": crystal_system,
        "centrosymmetric": bool(centro),
        "n_point_group_ops": len(ops),
        "conductivity_sigma_ij": cond,
        "spin_orbital_hall_sigma_k_ij": shc,
        "note": (
            "Hall/spin-Hall: antisymmetric and axial parts survive even when centrosymmetric, "
            "since inversion (R=-I) acts trivially on rank-2 (R⊗R) and on axial rank-3 "
            "(detR=-1 cancels the three -1 factors)."
        ),
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "error": "usage: symmetry.py <structure file>"}))
        return 1
    try:
        out = analyze(argv[1])
    except Exception as e:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
