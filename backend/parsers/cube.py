"""Gaussian cube（.cub / .cube）のヘッダーパーサー。

ファイル名の「HOMO / LUMO」は信用しない（LOMO などの誤記がある）。
MO 番号だけを読み、HOMO 番号との差から表示名を決めるのは model 側で行う。
"""
from __future__ import annotations

import re
from pathlib import Path

from .common import BOHR_TO_ANG, open_stream, symbol


def parse_cube(path: str | Path) -> dict:
    with open_stream(path) as fh:
        c1 = fh.readline().strip()
        c2 = fh.readline().strip()
        p = fh.readline().split()
        natoms = int(p[0])
        origin = [float(x) for x in p[1:4]]
        nval = int(p[4]) if len(p) > 4 else 1
        axes = []
        for _ in range(3):
            q = fh.readline().split()
            axes.append({"n": int(q[0]), "v": [float(x) for x in q[1:4]]})
        unit_bohr = axes[0]["n"] > 0
        f = BOHR_TO_ANG if unit_bohr else 1.0
        atoms = []
        nuc = 0.0
        for _ in range(abs(natoms)):
            q = fh.readline().split()
            z = int(float(q[0]))
            nuc += float(q[1])
            atoms.append({"el": symbol(z), "x": float(q[2]) * f, "y": float(q[3]) * f, "z": float(q[4]) * f})
        mos: list[int] = []
        if natoms < 0:
            q = fh.readline().split()
            if q:
                nmo = int(q[0])
                mos = [int(x) for x in q[1:1 + nmo]]
    if not mos:
        m = re.search(r"mo\s*=\s*(\d+)", c1 + " " + c2, re.I)
        if m:
            mos = [int(m.group(1))]
    kind = "mo" if mos else ("density" if "density" in (c1 + c2).lower() else "other")
    return {
        "comment1": c1, "comment2": c2, "n_atoms": abs(natoms), "origin": origin, "axes": axes,
        "nval": nval, "mos": mos, "kind": kind, "atoms": atoms, "nuclear_charge_sum": nuc,
    }
