"""Gaussian formatted checkpoint（.fchk）のパーサー。

Phase 1 はヘッダーと構造だけを読む。MO 係数などの大きな配列に入る手前で読むのをやめるので、
200 MB の fchk でも先頭の数百 KB しか読まない。
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .common import BOHR_TO_ANG, formula_from_symbols, open_stream, symbol

_HEADER = re.compile(r"^(\S.{0,40}?)\s{2,}([IRCL])\s+(N=\s*(\d+)|(\S+))\s*$")
_PER_LINE = {"I": 6, "R": 5, "C": 5, "L": 72}

# ここに来たら読むのをやめる（以降は巨大な配列）
_STOP_AT = ("Alpha MO coefficients", "Beta MO coefficients", "Total SCF Density")
_WANT_ARRAYS = {"Atomic numbers", "Current cartesian coordinates", "Nuclear charges", "Alpha Orbital Energies",
                "Beta Orbital Energies", "Route", "Full Title"}


def parse_fchk(path: str | Path, read_orbitals: bool = True) -> dict:
    res: dict = {"title": None, "job_line": None, "job_type": None, "method": None, "basis": None}
    scalars: dict = {}
    arrays: dict = {}
    with open_stream(path) as fh:
        res["title"] = fh.readline().strip()
        line2 = fh.readline()
        res["job_line"] = line2.rstrip()
        p = line2.split()
        if len(p) >= 3:
            res["job_type"], res["method"], res["basis"] = p[0], p[1], p[2]
        elif len(p) == 2:
            res["job_type"], res["method"] = p[0], p[1]
        while True:
            line = fh.readline()
            if not line:
                break
            m = _HEADER.match(line.rstrip("\n"))
            if not m:
                continue
            name = m.group(1).strip()
            typ = m.group(2)
            if name in _STOP_AT or (name.startswith("Alpha Orbital") and not read_orbitals):
                break
            if m.group(4) is not None:
                n = int(m.group(4))
                nlines = math.ceil(n / _PER_LINE[typ]) if n else 0
                if name in _WANT_ARRAYS:
                    buf = []
                    for _ in range(nlines):
                        buf.append(fh.readline())
                    text = "".join(buf)
                    if typ == "I":
                        arrays[name] = [int(x) for x in text.split()]
                    elif typ == "R":
                        arrays[name] = [float(x.replace("D", "E")) for x in text.split()]
                    else:
                        arrays[name] = text.replace("\n", "")
                else:
                    for _ in range(nlines):
                        fh.readline()
            else:
                v = m.group(5)
                try:
                    scalars[name] = int(v) if typ == "I" else float(v.replace("D", "E")) if typ == "R" else v
                except ValueError:
                    scalars[name] = v

    zs = arrays.get("Atomic numbers", [])
    xyz = arrays.get("Current cartesian coordinates", [])
    atoms = []
    for i, z in enumerate(zs):
        if 3 * i + 2 < len(xyz):
            atoms.append({"el": symbol(z) if z > 0 else "Bq", "x": xyz[3 * i] * BOHR_TO_ANG,
                          "y": xyz[3 * i + 1] * BOHR_TO_ANG, "z": xyz[3 * i + 2] * BOHR_TO_ANG})
    res.update({
        "n_atoms": scalars.get("Number of atoms"),
        "charge": scalars.get("Charge"),
        "multiplicity": scalars.get("Multiplicity"),
        "n_electrons": scalars.get("Number of electrons"),
        "n_alpha": scalars.get("Number of alpha electrons"),
        "n_beta": scalars.get("Number of beta electrons"),
        "n_basis": scalars.get("Number of basis functions"),
        "n_mo": scalars.get("Number of independent functions"),
        "total_energy": scalars.get("Total Energy"),
        "scf_energy": scalars.get("SCF Energy"),
        "s2": scalars.get("S**2"),
        "route": (arrays.get("Route") or "").strip() or None,
        "full_title": (arrays.get("Full Title") or "").strip() or None,
        "atoms": atoms,
        "formula": formula_from_symbols([a["el"] for a in atoms]) if atoms else None,
    })
    ae = arrays.get("Alpha Orbital Energies")
    if ae and res["n_alpha"]:
        na = res["n_alpha"]
        res["homo_index"] = na
        res["homo_energy"] = ae[na - 1] if na - 1 < len(ae) else None
        res["lumo_energy"] = ae[na] if na < len(ae) else None
    return res
