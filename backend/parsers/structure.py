"""構造ファイル（.mol / .cif / .xyz）のパーサー。構造のみを読む。"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .common import formula_from_symbols, normalize_symbol, read_text


def parse_xyz_text(text: str) -> dict:
    lines = text.split("\n")
    atoms = []
    try:
        n = int(lines[0].split()[0])
        body = lines[2:2 + n]
        comment = lines[1].strip()
    except (ValueError, IndexError):
        body, comment = lines, ""
    for ln in body:
        p = ln.split()
        if len(p) >= 4:
            try:
                atoms.append({"el": normalize_symbol(p[0]), "x": float(p[1]), "y": float(p[2]), "z": float(p[3])})
            except ValueError:
                continue
    return {"kind": "xyz", "comment": comment, "atoms": atoms}


def parse_mol_text(text: str) -> dict:
    lines = text.split("\n")
    atoms = []
    title = lines[0].strip() if lines else ""
    if len(lines) > 3 and "V3000" in lines[3]:
        inblock = False
        for a in lines[4:]:
            if "BEGIN ATOM" in a:
                inblock = True
                continue
            if "END ATOM" in a:
                break
            if inblock:
                p = a.split()
                if len(p) >= 7:
                    atoms.append({"el": normalize_symbol(p[3]), "x": float(p[4]), "y": float(p[5]), "z": float(p[6])})
    elif len(lines) > 3:
        # MDL の counts 行は4行目（GaussView の出力は V2000 の表記がないこともある）
        try:
            na = int(lines[3][0:3])
        except ValueError:
            na = 0
        for a in lines[4:4 + na]:
            p = a.split()
            if len(p) >= 4:
                try:
                    atoms.append({"el": normalize_symbol(p[3]), "x": float(p[0]), "y": float(p[1]), "z": float(p[2])})
                except ValueError:
                    continue
    return {"kind": "mol", "comment": title, "atoms": atoms}


def _num(s: str) -> float:
    return float(re.sub(r"\(.*\)", "", s))


def parse_cif_text(text: str) -> dict:
    """非対称単位の原子だけを直交座標に直す（対称操作の展開はしない）。"""
    cell = {}
    for key in ("_cell_length_a", "_cell_length_b", "_cell_length_c", "_cell_angle_alpha", "_cell_angle_beta",
                "_cell_angle_gamma"):
        m = re.search(rf"^{key}\s+(\S+)", text, re.M)
        if m:
            cell[key.split("_")[-1]] = _num(m.group(1))
    lines = text.split("\n")
    atoms = []
    i = 0
    while i < len(lines):
        if lines[i].strip() == "loop_":
            cols = []
            j = i + 1
            while j < len(lines) and lines[j].strip().startswith("_"):
                cols.append(lines[j].strip().split()[0])
                j += 1
            if "_atom_site_fract_x" in cols:
                ix = cols.index("_atom_site_fract_x")
                iy = cols.index("_atom_site_fract_y")
                iz = cols.index("_atom_site_fract_z")
                it = cols.index("_atom_site_type_symbol") if "_atom_site_type_symbol" in cols else cols.index(
                    "_atom_site_label")
                while j < len(lines) and lines[j].strip() and not lines[j].strip().startswith(("_", "loop_")):
                    p = lines[j].split()
                    if len(p) >= len(cols):
                        try:
                            atoms.append({"el": normalize_symbol(p[it]), "fx": _num(p[ix]), "fy": _num(p[iy]),
                                          "fz": _num(p[iz])})
                        except ValueError:
                            pass
                    j += 1
            i = j
            continue
        i += 1
    out = []
    if len(cell) == 6:
        a, b, c = cell["a"], cell["b"], cell["c"]
        al, be, ga = (math.radians(cell[k]) for k in ("alpha", "beta", "gamma"))
        v = math.sqrt(1 - math.cos(al) ** 2 - math.cos(be) ** 2 - math.cos(ga) ** 2
                      + 2 * math.cos(al) * math.cos(be) * math.cos(ga))
        for at in atoms:
            fx, fy, fz = at["fx"], at["fy"], at["fz"]
            x = a * fx + b * math.cos(ga) * fy + c * math.cos(be) * fz
            y = b * math.sin(ga) * fy + c * (math.cos(al) - math.cos(be) * math.cos(ga)) / math.sin(ga) * fz
            z = c * v / math.sin(ga) * fz
            out.append({"el": at["el"], "x": x, "y": y, "z": z})
    m = re.search(r"^_chemical_formula_sum\s+'?([^'\n]+)'?", text, re.M)
    return {"kind": "cif", "comment": m.group(1).strip() if m else "", "cell": cell, "atoms": out}


def parse_structure(path: str | Path) -> dict:
    path = Path(path)
    text = read_text(path)
    ext = path.suffix.lower()
    if ext == ".xyz":
        r = parse_xyz_text(text)
    elif ext == ".mol":
        r = parse_mol_text(text)
    elif ext == ".cif":
        r = parse_cif_text(text)
    else:
        r = {"kind": ext, "atoms": []}
    r["formula"] = formula_from_symbols([a["el"] for a in r["atoms"]]) if r["atoms"] else None
    r["n_atoms"] = len(r["atoms"])
    return r
