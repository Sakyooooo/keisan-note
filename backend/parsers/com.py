"""Gaussian 入力ファイル（.com / .gjf）のパーサー。"""
from __future__ import annotations

import re
from pathlib import Path

from .common import formula_from_symbols, normalize_symbol, read_text, SYMBOL_TO_Z, ELEMENTS
from .route import parse_route

_ELEMENT_LINE = re.compile(r"^\s*-?([A-Za-z]{1,2}\s+)+0\s*$")
_MODRED = re.compile(r"^\s*(?:[BADLXO]\s+)?\d+(\s+\d+)+(\s+[A-Za-z])?(\s+\d+)?(\s+-?[\d.]+)?\s*$")


def _split_sections(lines: list[str]) -> list[list[str]]:
    """空行で区切られたセクションに分ける（空行が続いても1区切り）。"""
    sections, cur = [], []
    for ln in lines:
        if ln.strip() == "":
            if cur:
                sections.append(cur)
                cur = []
        else:
            cur.append(ln.rstrip())
    if cur:
        sections.append(cur)
    return sections


def _parse_basis_block(lines: list[str]) -> dict[str, str]:
    """gen ブロック: 「C H N 0」の次の行が基底名、「****」で区切り。"""
    result: dict[str, str] = {}
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if _ELEMENT_LINE.match(ln):
            elems = [normalize_symbol(e) for e in ln.split()[:-1]]
            name = lines[i + 1].strip() if i + 1 < len(lines) else "?"
            if re.match(r"^[SPDFLG]{1,2}\s+\d+", name, re.I):
                name = "（数値で指定）"
            for e in elems:
                result[e.lstrip("-")] = name
            # 次の **** まで読み飛ばす
            j = i + 1
            while j < len(lines) and lines[j].strip() != "****":
                j += 1
            i = j + 1
            continue
        i += 1
    return result


def _parse_ecp_block(lines: list[str]) -> dict[str, str]:
    """ECP ブロック: 「W 0」の次の行が ECP 名。"""
    result: dict[str, str] = {}
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if _ELEMENT_LINE.match(ln):
            elems = [normalize_symbol(e) for e in ln.split()[:-1]]
            name = lines[i + 1].strip() if i + 1 < len(lines) else "?"
            if re.match(r"^\S+\s+\d+\s+\d+", name):  # 数値で書かれた ECP
                name = name.split()[0]
            for e in elems:
                result[e.lstrip("-")] = name
            i += 2
            continue
        i += 1
    return result


def parse_atoms(lines: list[str]) -> list[dict]:
    """直交座標の行を読む。Z-matrix は対象外（読めない行は飛ばす）。"""
    atoms = []
    for ln in lines:
        p = ln.split()
        if len(p) < 4:
            continue
        sym = p[0]
        # 「C(Fragment=1)」「C-CA--0.25」のような書き方を整える
        sym = re.split(r"[(\-]", sym)[0] if not sym.isdigit() else sym
        try:
            # 「C 0 x y z」（凍結フラグ付き）にも対応
            nums = [float(x) for x in p[1:]]
        except ValueError:
            continue
        if len(nums) >= 4 and p[1] in ("0", "-1"):
            x, y, z = nums[1:4]
        else:
            x, y, z = nums[0:3]
        if sym.isdigit():
            z_ = int(sym)
            sym = ELEMENTS[z_] if 0 < z_ < len(ELEMENTS) else "X"
        atoms.append({"el": normalize_symbol(sym), "x": x, "y": y, "z": z})
    return atoms


_LINK1 = re.compile(r"^\s*--link1--\s*$", re.I | re.M)


def parse_com_text(text: str) -> dict:
    """1 つ目の計算の内容。--Link1-- で続く計算があれば、その条件を more_jobs に入れる（log の代表の計算と対応づけるため）。"""
    first, *rest = [_parse_job(t) for t in _LINK1.split(text)]
    prev = first
    more = []
    for job in rest:
        if not job["route"]:
            continue  # 最後の --Link1-- のあとが空
        # chk から引き継ぐ指定（chkbasis・scrf=check）は、前の計算の条件と同じ
        if job["basis_check"]:
            job["basis_map"], job["ecp_map"] = prev["basis_map"], prev["ecp_map"]
        if job["scrf_check"]:
            job["solvent_model"], job["solvent"] = prev["solvent_model"], prev["solvent"]
        for k in ("charge", "multiplicity"):
            if job[k] is None:
                job[k] = prev[k]
        prev = job
        more.append({k: job[k] for k in _JOB_KEYS})
    if more:
        first["more_jobs"] = more
    return first


# 2 つ目以降の計算で残す項目（座標などは 1 つ目のものを使う）
_JOB_KEYS = ("route", "keywords", "method", "route_basis", "job_types", "opt_options", "solvent_model", "solvent", "scrf_check",
             "basis_check", "dispersion", "geom_check", "guess_read", "nmr_options", "charge", "multiplicity", "basis_map",
             "ecp_map")


def _parse_job(text: str) -> dict:
    lines = text.split("\n")
    link0: dict[str, str] = {}
    i = 0
    n = len(lines)
    # Link0 と先頭の空行
    while i < n and (lines[i].strip().startswith("%") or lines[i].strip() == "" or lines[i].strip().startswith("!")):
        s = lines[i].strip()
        if s.startswith("%") and "=" in s:
            k, v = s[1:].split("=", 1)
            link0[k.strip().lower()] = v.strip()
        i += 1
    # route
    route_lines = []
    while i < n and lines[i].strip() != "":
        route_lines.append(lines[i].strip())
        i += 1
    route = " ".join(route_lines)
    while i < n and lines[i].strip() == "":
        i += 1
    rinfo = parse_route(route)
    geom_check = rinfo["geom_check"]
    allcheck = "allcheck" in rinfo["keywords"].get("geom", "")

    title_lines = []
    charge = mult = None
    if not allcheck:
        while i < n and lines[i].strip() != "":
            title_lines.append(lines[i].strip())
            i += 1
        while i < n and lines[i].strip() == "":
            i += 1
        if i < n:
            m = re.match(r"^\s*(-?\d+)[\s,]+(\d+)", lines[i])
            if m:
                charge, mult = int(m.group(1)), int(m.group(2))
                i += 1
    # 座標
    coord_lines = []
    if not geom_check:
        while i < n and lines[i].strip() != "":
            coord_lines.append(lines[i])
            i += 1
    atoms = parse_atoms(coord_lines)

    rest = _split_sections(lines[i:])
    modred: list[str] = []
    basis_map: dict[str, str] = {}
    ecp_map: dict[str, str] = {}
    is_gen = rinfo["route_basis"] in ("gen", "genecp")
    is_genecp = rinfo["route_basis"] == "genecp" or "pseudo" in rinfo["keywords"]
    basis_seen = False
    for sec in rest:
        joined = "\n".join(sec)
        if not basis_seen and all(_MODRED.match(s) for s in sec) and "opt" in rinfo["keywords"]:
            modred.extend(s.strip() for s in sec)
            continue
        if is_gen and not basis_seen and ("****" in joined or _ELEMENT_LINE.match(sec[0])):
            basis_map = _parse_basis_block(sec)
            basis_seen = True
            continue
        if is_genecp and basis_seen and not ecp_map and _ELEMENT_LINE.match(sec[0]):
            ecp_map = _parse_ecp_block(sec)
            continue
    if not is_gen and rinfo["route_basis"] and not rinfo["basis_check"]:
        basis_map = {"*": rinfo["route_basis"]}

    scans = []
    for s in modred:
        p = s.split()
        if "S" in [x.upper() for x in p[1:]] and p[0].upper() in "BADL":
            idx = [x.upper() for x in p].index("S")
            atoms_idx = [int(x) for x in p[1:idx]]
            label = {"B": "R", "A": "A", "D": "D", "L": "L"}[p[0].upper()] + "(" + ",".join(map(str, atoms_idx)) + ")"
            try:
                nsteps = int(p[idx + 1])
                step = float(p[idx + 2])
            except (IndexError, ValueError):
                nsteps, step = None, None
            scans.append({"label": label, "atoms": atoms_idx, "nsteps": nsteps, "step": step, "line": s})
    if scans and "scan" not in rinfo["job_types"]:
        rinfo["job_types"].append("scan")

    symbols = [a["el"] for a in atoms]
    return {
        "link0": link0,
        "chk": link0.get("chk"),
        "oldchk": link0.get("oldchk"),
        "mem": link0.get("mem"),
        "cpu": link0.get("cpu") or link0.get("nprocshared") or link0.get("nproc"),
        **rinfo,
        "title": " ".join(title_lines),
        "charge": charge,
        "multiplicity": mult,
        "atoms": atoms,
        "n_atoms": len([s for s in symbols if s != "Bq"]) or None,
        "n_bq": len([s for s in symbols if s == "Bq"]),
        "formula": formula_from_symbols(symbols) if atoms else None,
        "basis_map": basis_map,
        "ecp_map": ecp_map,
        "modredundant": modred,
        "scan_defs": scans,
    }


def parse_com(path: str | Path) -> dict:
    return parse_com_text(read_text(path))
