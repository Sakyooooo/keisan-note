"""ORCA（5.x / 6.x）の入力（.inp）・出力（.out / .log）・ヘシアン（.hess）のパーサー。

Gaussian のパーサー（com.py / log.py）と同じ形の dict を返すので、assemble 以降はそのまま使える。
ORCA の手法名には「 (orca)」を付けて返す（ORCA の B3LYP は Gaussian の B3LYP と VWN の種類が違うなど、
同じ名前でもエネルギーを直接比べられないため。比較画面の「汎関数」の条件チェックで混在として出る）。
"""
from __future__ import annotations

import re
from pathlib import Path

from .common import formula_from_symbols, normalize_symbol, open_stream, read_text, SYMBOL_TO_Z

ORCA_TAG = " (orca)"
ORCA_MARK = "O   R   C   A"

# ---- 入力の ! 行の解釈 ------------------------------------------------------------

ORCA_METHODS = {
    "hf", "b3lyp", "b3lyp/g", "b3lyp/g", "pbe0", "pbe", "bp86", "blyp", "revpbe", "revpbe0", "rpbe", "tpss", "tpssh",
    "tpss0", "r2scan", "scan", "scan0", "r2scan0", "r2scanh", "r2scan50", "m06", "m062x", "m06-2x", "m06l", "m06-l",
    "mn15", "mn15l", "m05", "m052x", "m11", "m11l", "mn12l", "mn12sx", "n12", "n12sx", "sogga11x", "cam-b3lyp",
    "lc-blyp", "lc-pbe", "wb97", "wb97x", "wb97x-d3", "wb97x-d3bj", "wb97x-d4", "wb97x-d4rev", "wb97x-v", "wb97m-v",
    "wb97m-d3bj", "wb97m-d4", "wb97x-3c", "b97m-v", "b97m-d3bj", "b97m-d4", "b97-d", "b97-d3", "b97", "b97-1",
    "b97-2", "b97-3c", "pbeh-3c", "hf-3c", "r2scan-3c", "b3pw91", "b3p86", "b1lyp", "pw91", "pw6b95", "pw6b95-d3",
    "x3lyp", "o3lyp", "bhandhlyp", "b2plyp", "b2gp-plyp", "dsd-blyp", "dsd-pbep86", "dsd-pbeb95", "revdsd-pbep86",
    "revdsd-pbep86-d4/2021", "pwpb95", "wb2plyp", "wb2gp-plyp", "mp2", "ri-mp2", "scs-mp2", "ri-scs-mp2",
    "dlpno-mp2", "mp3", "ccsd", "ccsd(t)", "qcisd(t)", "dlpno-ccsd", "dlpno-ccsd(t)", "dlpno-ccsd(t1)",
    "lpno-ccsd", "casscf", "nevpt2", "xtb", "xtb1", "xtb2", "gfn1-xtb", "gfn2-xtb", "gfn-ff", "native-gfn2-xtb",
    "am1", "pm3", "mndo", "zindo/s", "lsd", "lda", "vwn", "pw91", "b3lyp-d3", "pbe-d3", "rpa",
}
COMPOSITE = {"r2scan-3c", "b97-3c", "pbeh-3c", "hf-3c", "wb97x-3c", "xtb", "xtb1", "xtb2", "gfn1-xtb", "gfn2-xtb",
             "gfn-ff", "native-gfn2-xtb", "am1", "pm3", "mndo"}
BUILTIN_DISP = {"r2scan-3c": "D4 内蔵", "b97-3c": "D3BJ 内蔵", "pbeh-3c": "D3BJ 内蔵", "hf-3c": "D3BJ 内蔵",
                "wb97x-3c": "D4 内蔵", "wb97x-d3": "D3 内蔵", "wb97x-d3bj": "D3BJ 内蔵", "wb97x-d4": "D4 内蔵",
                "wb97x-d4rev": "D4 内蔵", "wb97x-v": "VV10 内蔵", "wb97m-v": "VV10 内蔵", "b97m-v": "VV10 内蔵",
                "wb97m-d3bj": "D3BJ 内蔵", "wb97m-d4": "D4 内蔵", "b97m-d3bj": "D3BJ 内蔵", "b97m-d4": "D4 内蔵",
                "b97-d3": "D3 内蔵", "b97-d": "D2 内蔵", "pw6b95-d3": "D3 内蔵", "b3lyp-d3": "D3 内蔵",
                "pbe-d3": "D3 内蔵"}
DISPERSION = {"d3bj": "D3BJ", "d3zero": "D3(0)", "d3": "D3BJ", "d4": "D4", "d2": "D2", "nl": "VV10", "scnl": "SCNL",
              "d3bjabc": "D3BJ+ABC", "d3zeroabc": "D3(0)+ABC"}
SPIN_KW = {"rks": "r", "uks": "u", "roks": "ro", "rhf": "r", "uhf": "u", "rohf": "ro"}
OPT_KW = {"opt", "tightopt", "looseopt", "verytightopt", "copt", "zopt", "gdiis-opt", "l-opt", "l-copt", "optsmd"}
TS_KW = {"optts", "scants", "neb-ts", "zoom-neb-ts", "neb-ci", "fast-neb-ts", "loose-neb-ts", "tight-neb-ts"}
FREQ_KW = {"freq", "numfreq", "anfreq"}
_BASIS = re.compile(
    r"^(ma-|zora-|dkh-|old-)?(def2-|def2|x2c-|sarc-|sarc2-)[a-z0-9()+\-]*$"
    r"|^(aug-|may-|jun-|jul-|apr-|mar-)?cc-p(w)?c?v[dtq56]z(-pp|-f12|-dk)?$"
    r"|^(aug-)?pc(seg|sseg|j)?-[0-4]$"
    r"|^\d-\d+\+*g.*$|^sto-3g$|^3-21g.*$|^(ano|saug-ano|aug-ano)-.*$|^dhf-.*$|^(svp|tzvp|tzvpp|qzvp|qzvpp|sv|sv\(p\))$",
    re.I)
_ELEMENTS_HEAVY_ECP = 37  # def2 系は Rb 以降で ECP（def2-ECP）を自動で使う


def _strip_comment(line: str) -> str:
    """# 以降はコメント（ORCA は # を行中のどこでもコメントにする）。"""
    i = line.find("#")
    return line if i < 0 else line[:i]


def _solvent_name(s: str) -> str:
    return s.strip().strip('"').strip("'").lower()


def _parse_keywords(kws: list[str], blocks: dict[str, str]) -> dict:
    low = [k.lower() for k in kws]
    method = None
    spin = None
    basis = None
    dispersion = None
    solvent_model = solvent = None
    job_types: list[str] = []
    opt_options: dict[str, str] = {}
    nprocs = None
    moread = False
    for k in low:
        if k in SPIN_KW:
            spin = SPIN_KW[k]
            if k.endswith("hf") and method is None:
                method = "hf"
            continue
        if k in ORCA_METHODS or k.endswith("-3c") or k.startswith("dlpno-") or k.startswith("dsd-") \
                or k.startswith("revdsd-"):
            if method is None or method == "hf":
                method = k
            continue
        if "/" in k and not k.startswith("b3lyp/") and not k.startswith("zindo/"):
            continue  # 補助基底（def2/J、def2-TZVP/C など）
        if k in ("autoaux", "rijcosx", "rij", "ri", "rijk", "noautostart", "nori", "cosx"):
            continue
        if k in DISPERSION:
            dispersion = DISPERSION[k]
            continue
        if _BASIS.match(k) and basis is None:
            basis = k
            continue
        if k in OPT_KW:
            job_types.append("opt")
            if k != "opt":
                opt_options[k] = ""
            continue
        if k in TS_KW:
            job_types += ["opt", "ts"]
            if k == "scants":
                job_types.append("scan")
            continue
        if k in FREQ_KW:
            job_types.append("freq")
            continue
        if k in ("neb", "neb-mmft", "zoom-neb", "fast-neb", "loose-neb", "tight-neb"):
            job_types.append("neb")
            continue
        if k in ("nmr",):
            job_types.append("nmr")
            continue
        if k in ("irc",):
            job_types.append("irc")
            continue
        if k in ("md",):
            job_types.append("md")
            continue
        if k in ("moread",):
            moread = True
            continue
        m = re.match(r"^(cpcm|smd|cpcmc|alpb|ddcosmo|cosmors|openscm)\((.+)\)$", k)
        if m:
            solvent_model = {"cpcmc": "CPCMC", "ddcosmo": "ddCOSMO", "cosmors": "COSMO-RS"}.get(m.group(1), m.group(1).upper())
            solvent = _solvent_name(m.group(2))
            continue
        if k in ("cpcm", "smd"):
            solvent_model = k.upper()
            continue
        m = re.match(r"^pal(\d+)$", k)
        if m:
            nprocs = m.group(1)
            continue
    # ブロックでの指定
    cp = blocks.get("cpcm", "")
    if cp:
        if re.search(r"\bsmd\s+true\b", cp, re.I):
            solvent_model = "SMD"
        elif solvent_model is None:
            solvent_model = "CPCM"
        m = re.search(r"\bsmdsolvent\s+\"?([^\"\n]+?)\"?\s*$", cp, re.I | re.M)
        if m:
            solvent = _solvent_name(m.group(1))
        m = re.search(r"\bepsilon\s+(-?[\d.]+)", cp, re.I)
        if m and not solvent:
            solvent = f"ε={m.group(1)}"
    if solvent_model and not solvent:
        solvent = "導体（ε=∞）" if solvent_model == "CPCM" else None
    pal = blocks.get("pal", "")
    m = re.search(r"\bnprocs\s+(\d+)", pal, re.I)
    if m:
        nprocs = m.group(1)
    td = blocks.get("tddft", "") or blocks.get("cis", "")
    if td or any(k in ("tddft", "tda", "cis") for k in low):
        job_types.append("td")
    if "scan" in re.sub(r"\s+", " ", blocks.get("geom", "").lower()).split():
        if "scan" not in job_types:
            job_types.append("scan")
    if "constraints" in blocks.get("geom", "").lower():
        opt_options["constraints"] = ""
    if "irc" in blocks and "irc" not in job_types:
        job_types.append("irc")
    if not job_types:
        job_types.append("sp")
    if method in BUILTIN_DISP and dispersion is None:
        dispersion = BUILTIN_DISP[method]
    seen: list[str] = []
    for j in job_types:
        if j not in seen:
            seen.append(j)
    return {"method": method, "spin": spin, "basis": basis, "dispersion": dispersion, "solvent_model": solvent_model,
            "solvent": solvent, "job_types": seen, "opt_options": opt_options, "nprocs": nprocs, "moread": moread}


_OPENERS = {"scan", "constraints", "newgto", "newecp", "newauxjgto", "newauxcgto", "newauxjkgto", "coords",
            "hess_internal", "modify_internal", "addextraatoms", "xyzfile"}
_ONE_LINE = {"maxcore", "moinp", "base", "id", "pointcharges", "scfopts"}


def _read_block(lines: list[str], i: int, first_rest: str) -> tuple[str, int]:
    """%name ... end のブロックを読む。中の Scan / Constraints / NewGTO などは自分の end を持つ。"""
    buf = [first_rest]
    depth = 1

    def feed(text: str) -> bool:
        nonlocal depth
        for tok in re.findall(r'"[^"]*"|\S+', text):
            t = tok.lower()
            if t in _OPENERS:
                depth += 1
            elif t == "end":
                depth -= 1
                if depth == 0:
                    return True
        return False

    if feed(first_rest):
        return first_rest, i + 1
    j = i + 1
    while j < len(lines):
        s = _strip_comment(lines[j])
        buf.append(s)
        if feed(s):
            return "\n".join(buf), j + 1
        j += 1
    return "\n".join(buf), j


def _atom_line(s: str) -> dict | None:
    p = s.split()
    if len(p) < 4:
        return None
    sym = p[0]
    ghost = False
    rest = p[1:]
    if sym.endswith(":"):
        sym, ghost = sym[:-1], True
    elif rest and rest[0] == ":":
        ghost, rest = True, rest[1:]
    sym = re.split(r"[(>]", sym)[0]
    try:
        x, y, z = (float(v) for v in rest[:3])
    except (ValueError, IndexError):
        return None
    if sym.upper() in ("DA", "X", "Q"):
        el = "Bq"
    else:
        el = "Bq" if ghost else normalize_symbol(sym)
    return {"el": el, "x": x, "y": y, "z": z}


def _scan_defs(geom: str) -> list[dict]:
    """%geom Scan B 0 1 = 1.0, 2.0, 11 end end（ORCA の原子番号は 0 始まり → 表示は 1 始まりにそろえる）。"""
    out = []
    m = re.search(r"\bscan\b(.*?)\bend\b", geom, re.I | re.S)
    if not m:
        return out
    for ln in m.group(1).split("\n"):
        mm = re.match(r"^\s*([BADT])\s+((?:\d+\s+){1,3}\d+)\s*=\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(\d+)", ln, re.I)
        if mm:
            kind = mm.group(1).upper()
            idx = [int(x) + 1 for x in mm.group(2).split()]
            label = {"B": "R", "A": "A", "D": "D", "T": "D"}[kind] + "(" + ",".join(map(str, idx)) + ")"
            a, b, n = float(mm.group(3)), float(mm.group(4)), int(mm.group(5))
            out.append({"label": label, "atoms": idx, "nsteps": n - 1, "step": (b - a) / (n - 1) if n > 1 else None,
                        "start": a, "end": b, "line": ln.strip()})
    return out


def parse_orca_input_text(text: str) -> dict:
    lines = text.split("\n")
    kws: list[str] = []
    blocks: dict[str, str] = {}
    atoms: list[dict] = []
    charge = mult = None
    coord_type = None
    xyzfile = None
    title_lines: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        raw = lines[i]
        st = raw.strip()
        if st.startswith("#") and not kws and not blocks and charge is None:
            t = st.lstrip("#").strip()
            if t:
                title_lines.append(t)
            i += 1
            continue
        s = _strip_comment(raw).strip()
        if not s:
            i += 1
            continue
        if s.startswith("!"):
            kws += s[1:].split()
            i += 1
            continue
        if s.startswith("%"):
            m = re.match(r"%\s*(\w+)\s*(.*)$", s)
            if not m:
                i += 1
                continue
            name, rest = m.group(1).lower(), m.group(2)
            if name in _ONE_LINE:
                blocks[name] = rest.strip().strip('"')
                i += 1
                continue
            body, i = _read_block(lines, i, rest)
            blocks[name] = (blocks.get(name, "") + "\n" + body).strip() if name in blocks else body
            continue
        if s.startswith("*"):
            p = s[1:].split()
            if not p:
                i += 1
                continue
            coord_type = p[0].lower()
            try:
                charge, mult = int(p[1]), int(p[2])
            except (IndexError, ValueError):
                pass
            if coord_type in ("xyzfile", "gzmtfile", "pdbfile"):
                xyzfile = p[3].strip('"') if len(p) > 3 else None
                i += 1
                continue
            i += 1
            while i < n and _strip_comment(lines[i]).strip() != "*":
                if coord_type == "xyz":
                    a = _atom_line(_strip_comment(lines[i]))
                    if a:
                        atoms.append(a)
                i += 1
            i += 1
            continue
        if s.lower().startswith("$new_job"):
            break  # 2つ目以降のジョブは今は読まない（最初のジョブで代表させる）
        i += 1

    # %coords ブロック（CTyp xyz / Charge / Mult / Coords ... end）
    if "coords" in blocks and charge is None:
        cb = blocks["coords"]
        m = re.search(r"\bcharge\s+(-?\d+)", cb, re.I)
        if m:
            charge = int(m.group(1))
        m = re.search(r"\bmult\s+(\d+)", cb, re.I)
        if m:
            mult = int(m.group(1))
        m = re.search(r"\bcoords\b(.*?)\bend\b", cb, re.I | re.S)
        if m:
            for ln in m.group(1).split("\n"):
                a = _atom_line(ln)
                if a:
                    atoms.append(a)

    info = _parse_keywords(kws, blocks)
    method = info["method"]
    basis = info["basis"]
    basis_map: dict[str, str] = {}
    ecp_map: dict[str, str] = {}
    if method in COMPOSITE:
        basis_map = {"*": "（" + method + " に内蔵）"}
    elif basis:
        basis_map = {"*": basis}
    bb = blocks.get("basis", "")
    m = re.search(r'\bbasis\s+"([^"]+)"', bb, re.I)
    if m:
        basis_map["*"] = m.group(1).lower()
    for el, name in re.findall(r'\bnewgto\s+([A-Za-z]{1,2})\s+"([^"]+)"', bb, re.I):
        basis_map[normalize_symbol(el)] = name.lower()
    for el, name in re.findall(r'\bnewecp\s+([A-Za-z]{1,2})\s+"([^"]+)"', bb, re.I):
        ecp_map[normalize_symbol(el)] = name.lower()
    symbols = [a["el"] for a in atoms]
    if basis_map.get("*", "").startswith(("def2", "ma-def2")):
        for el in sorted(set(symbols)):
            if el not in ecp_map and SYMBOL_TO_Z.get(el.lower(), 0) >= _ELEMENTS_HEAVY_ECP \
                    and not basis_map.get(el):
                ecp_map[el] = "def2-ecp"

    scans = _scan_defs(blocks.get("geom", ""))
    jt = info["job_types"]
    if scans and "scan" not in jt:
        jt.append("scan")
    route = "! " + " ".join(kws) if kws else ""
    meth = (info["method"] + ORCA_TAG) if info["method"] else None
    moinp = blocks.get("moinp")
    return {
        "program": "orca",
        "link0": {},
        "chk": None,
        "oldchk": moinp if moinp else None,
        "moinp": moinp,
        "base": blocks.get("base"),
        "xyzfile": xyzfile,
        "mem": (blocks.get("maxcore") + " MB/コア") if blocks.get("maxcore") else None,
        "cpu": info["nprocs"],
        "route": route,
        "keywords": {k.lower(): "" for k in kws},
        "blocks": sorted(blocks),
        "method": meth,
        "spin": info["spin"],
        "route_basis": basis,
        "job_types": jt,
        "opt_options": info["opt_options"],
        "solvent_model": info["solvent_model"],
        "solvent": info["solvent"],
        "dispersion": info["dispersion"],
        "geom_check": False,
        "guess_read": info["moread"],
        "nmr_options": "",
        "title": " ".join(title_lines),
        "charge": charge,
        "multiplicity": mult,
        "coord_type": coord_type,
        "atoms": atoms,
        "n_atoms": len([s for s in symbols if s != "Bq"]) or None,
        "n_bq": len([s for s in symbols if s == "Bq"]),
        "formula": formula_from_symbols(symbols) if atoms else None,
        "basis_map": basis_map,
        "ecp_map": ecp_map,
        "modredundant": [],
        "scan_defs": scans,
    }


def parse_orca_inp(path: str | Path) -> dict:
    return parse_orca_input_text(read_text(path))


# ---- 出力（.out） ---------------------------------------------------------------

_F = r"(-?\d+\.\d+)"
_FSPE = re.compile(r"FINAL SINGLE POINT ENERGY.*?" + _F)
_CHARGE = re.compile(r"^\s*Total Charge\s+Charge\s+\.+\s+(-?\d+)")
_MULT = re.compile(r"^\s*Multiplicity\s+Mult\s+\.+\s+(\d+)")
_NEL = re.compile(r"^\s*Number of Electrons\s+NEL\s+\.+\s+(\d+)")
_HFTYP = re.compile(r"^\s*Hartree-Fock type\s+HFTyp\s+\.+\s+(\w+)")
_VERSION = re.compile(r"Program Version\s+(\S+)")
_RUNTIME = re.compile(r"TOTAL RUN TIME:\s+(\d+)\s+days\s+(\d+)\s+hours\s+(\d+)\s+minutes\s+(\d+)\s+seconds\s+(\d+)\s+msec")
_ERRMOD = re.compile(r"ORCA finished by error termination in (\S+)")
_S2 = re.compile(r"Expectation value of <S\*\*2>\s*:\s*" + _F)
_FREQ = re.compile(r"^\s*(\d+):\s+" + _F + r"\s+cm\*\*-1")
_IR = re.compile(r"^\s*(\d+):\s+" + _F + r"\s+" + _F + r"\s+" + _F)
_SCANBOX = re.compile(r"\*\s+(Bond|Angle|Dihedral|Improper)\s*\(([\d,\s]+)\)\s*:\s*" + _F)
_TEMP = re.compile(r"^\s*Temperature\s+\.\.\.\s+" + _F + r"\s*K")
_PRES = re.compile(r"^\s*Pressure\s+\.\.\.\s+" + _F + r"\s*atm")

NOTABLE = (
    "SCF NOT CONVERGED", "The optimization did not converge", "ERROR !!!", "INPUT ERROR",
    "UNRECOGNIZED OR DUPLICATED KEYWORD", "aborting the run", "ABORTING THE RUN", "Not enough memory",
    "Please increase MaxCore", "out of memory", "Error : multiplicity", "Error (ORCA_", "cannot open",
    "No such file", "There are imaginary frequencies", "WARNING: The NEB", "Unknown identifier",
    "mpirun", "ORCA finished by error termination",
)
MODULE_HINTS = {
    "scf": "SCF が収束しなかった可能性（%scf MaxIter・SlowConv・初期軌道の MORead などを確認）",
    "leanscf": "SCF が収束しなかった可能性（SlowConv・初期軌道の MORead などを確認）",
    "orca_main": "入力（! 行・ブロック・座標）の書き方に問題がある可能性",
    "gtoint": "基底関数・原子の指定に問題がある可能性",
    "geom": "構造最適化の座標の扱いで停止した可能性",
    "orca_gstep": "構造最適化の座標の扱いで停止した可能性",
    "mdci": "相関計算（CCSD/DLPNO）でメモリや収束の問題が起きた可能性",
    "orca_mdci": "相関計算（CCSD/DLPNO）でメモリや収束の問題が起きた可能性",
}
MODULE_HINTS["orca_gtoint"] = MODULE_HINTS["gtoint"]


def is_orca_output(path: str | Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(64 * 1024).decode("utf-8", errors="replace")
    except OSError:
        return False
    return ORCA_MARK in head or ("Program Version" in head and "ORCA" in head and "Gaussian" not in head)


def _label(kind: str, idx: str) -> str:
    ii = [int(x) + 1 for x in re.findall(r"\d+", idx)]
    k = {"Bond": "R", "Angle": "A", "Dihedral": "D", "Improper": "D"}[kind]
    return f"{k}({','.join(map(str, ii))})"


def parse_orca_out(path: str | Path) -> dict:
    res: dict = {
        "program": "orca",
        "version": None, "run_date": None, "link0": {}, "title": None,
        "charge": None, "multiplicity": None, "stoichiometry": None, "n_atoms": None,
        "scf_method": None, "e_scf": None, "n_scf": 0,
        "opt_steps": [], "opt_completed": 0, "opt_stopped": 0,
        "frequencies": [], "ir_intensities": [], "n_imag": None,
        "zpe": None, "e_thermal": None, "h": None, "g": None, "temperature": None, "pressure": None,
        "s2_before": None, "s2_after": None,
        "alpha_occ_n": None, "homo_energy": None, "lumo_energy": None,
        "beta_occ_n": None, "beta_homo_energy": None, "beta_lumo_energy": None,
        "n_alpha": None, "n_beta": None, "n_mo": None,
        "nmr": [], "cpu_time_s": 0.0, "elapsed_s": 0.0, "finished_at": None,
        "messages": [], "scan_label": None, "scan_initial": None, "scan_points": [],
        "geometry": None, "geometry_kind": None, "truncated_tail": None,
        "error_module": None,
    }
    messages: dict[str, str] = {}
    inp_lines: list[str] | None = None
    inp_done = False
    last_e = None
    hftyp = None
    nel = None
    normal = False
    error_mod = None
    errored = False
    geom: list | None = None
    mode = None          # 進行中のブロック
    skip = 0
    rows: list = []
    conv: dict = {}
    freqs: dict[int, float] = {}
    irs: dict[int, float] = {}
    orb_a: list = []
    orb_b: list = []
    orb_target = None
    scan_pt = None
    n_lines = 0

    with open_stream(path) as fh:
        for line in fh:
            n_lines += 1
            # ---- 入力のエコー ----
            if inp_lines is not None and not inp_done:
                if "****END OF INPUT****" in line:
                    inp_done = True
                    continue
                m = re.match(r"^\|\s*\d+>\s?(.*)$", line.rstrip("\n"))
                if m:
                    inp_lines.append(m.group(1))
                continue
            # ---- 進行中のブロック ----
            if mode is not None:
                if skip > 0:
                    skip -= 1
                    continue
                st = line.strip()
                if mode == "geom":
                    p = line.split()
                    if len(p) == 4:
                        sym = p[0]
                        if sym.endswith(">"):
                            continue
                        try:
                            xyz = [float(v) for v in p[1:]]
                        except ValueError:
                            mode = None
                            geom = rows
                            continue
                        el = "Bq" if sym.endswith(":") or sym.upper() == "DA" else normalize_symbol(sym.rstrip(":"))
                        rows.append({"el": el, "x": xyz[0], "y": xyz[1], "z": xyz[2]})
                        continue
                    mode = None
                    geom = rows
                elif mode == "conv":
                    p = st.split()
                    if len(p) >= 4 and p[-1] in ("YES", "NO"):
                        name = " ".join(p[:-3]).lower()
                        try:
                            val = float(p[-3])
                        except ValueError:
                            val = None
                        key = {"rms gradient": "rms_force", "max gradient": "max_force", "rms step": "rms_disp",
                               "max step": "max_disp", "energy change": "de"}.get(name)
                        if key:
                            conv[key] = val
                        conv.setdefault("flags", []).append(p[-1] == "YES")
                        continue
                    if conv.get("flags"):
                        res["opt_steps"].append(conv)
                    mode = None
                    continue
                elif mode == "orb":
                    if "SPIN UP ORBITALS" in line:
                        orb_target = "a"
                        continue
                    if "SPIN DOWN ORBITALS" in line:
                        orb_target = "b"
                        continue
                    p = st.split()
                    if len(p) >= 4 and p[0].isdigit():
                        try:
                            (orb_a if orb_target == "a" else orb_b).append((float(p[1]), float(p[2])))
                        except ValueError:
                            pass
                        continue
                    if not st or p[0] == "NO":
                        continue
                    mode = None  # 次の見出しなど、ブロックの終わり
                elif mode == "freq":
                    m = _FREQ.match(line)
                    if m:
                        freqs[int(m.group(1))] = float(m.group(2))
                        continue
                    if st.startswith("Scaling factor") or not st:
                        continue
                    mode = None
                elif mode == "ir":
                    m = _IR.match(line)
                    if m:
                        irs[int(m.group(1))] = float(m.group(4))
                        continue
                    if not st or st.startswith(("Mode", "cm**-1", "---")):
                        continue
                    mode = None
                elif mode == "nmr":
                    p = st.split()
                    if len(p) >= 4 and p[0].isdigit():
                        try:
                            el = p[1]
                            res["nmr"].append({"atom_index": int(p[0]) + 1,
                                               "el": "Bq" if el.upper() in ("DA", "X") or el.endswith(":") else el,
                                               "iso": float(p[2]), "aniso": float(p[3]), "zz": None})
                        except ValueError:
                            pass
                        continue
                    if not st or st.startswith(("Nucleus", "---")):
                        continue
                    mode = None
                if mode is not None:
                    continue

            # ---- 1行ごとの判定 ----
            if "INPUT FILE" in line and inp_lines is None and line.strip() == "INPUT FILE":
                inp_lines = []
                continue
            if "FINAL SINGLE POINT ENERGY" in line:
                m = _FSPE.search(line)
                if m:
                    last_e = float(m.group(1))
                    res["n_scf"] += 1
                    if scan_pt is not None:
                        scan_pt["e_scf"] = last_e
                continue
            if "Geometry convergence" in line and "|" in line:
                mode, skip = "conv", 2
                conv = {"step": len(res["opt_steps"]) + 1, "e_scf": last_e}
                continue
            if "CARTESIAN COORDINATES (ANGSTROEM)" in line:
                mode, skip, rows = "geom", 1, []
                continue
            if line.startswith("ORBITAL ENERGIES"):
                mode, skip, orb_target = "orb", 1, "a"
                orb_a, orb_b = [], []
                continue
            if line.startswith("VIBRATIONAL FREQUENCIES"):
                mode, skip = "freq", 1
                freqs = {}
                continue
            if line.startswith("IR SPECTRUM"):
                mode, skip = "ir", 1
                irs = {}
                continue
            if "CHEMICAL SHIELDING SUMMARY" in line:
                mode, skip = "nmr", 1
                res["nmr"] = []
                continue
            if "THE OPTIMIZATION HAS CONVERGED" in line:
                res["opt_completed"] += 1
                if scan_pt is not None:
                    scan_pt["converged"] = True
                continue
            if "The optimization did not converge" in line:
                res["opt_stopped"] += 1
                messages.setdefault("The optimization did not converge", line.strip())
                continue
            if "RELAXED SURFACE SCAN STEP" in line:
                scan_pt = {"converged": False, "e_scf": None, "value": None}
                res["scan_points"].append(scan_pt)
                continue
            if scan_pt is not None and scan_pt["value"] is None and line.lstrip().startswith("*"):
                m = _SCANBOX.search(line)
                if m:
                    scan_pt["value"] = float(m.group(3))
                    if res["scan_label"] is None:
                        res["scan_label"] = _label(m.group(1), m.group(2))
                        res["scan_initial"] = scan_pt["value"]
                continue
            if "Program Version" in line and res["version"] is None:
                m = _VERSION.search(line)
                if m:
                    res["version"] = "ORCA " + m.group(1)
                continue
            if "Total Charge" in line:
                m = _CHARGE.match(line)
                if m and res["charge"] is None:
                    res["charge"] = int(m.group(1))
                continue
            if "Multiplicity" in line and "Mult" in line:
                m = _MULT.match(line)
                if m and res["multiplicity"] is None:
                    res["multiplicity"] = int(m.group(1))
                continue
            if "NEL" in line:
                m = _NEL.match(line)
                if m:
                    nel = int(m.group(1))
                continue
            if "HFTyp" in line:
                m = _HFTYP.match(line)
                if m:
                    hftyp = m.group(1).upper()
                continue
            if line.startswith("Number of atoms"):
                try:
                    res["n_atoms"] = int(line.split()[-1])
                except ValueError:
                    pass
                continue
            if "<S**2>" in line:
                m = _S2.search(line)
                if m:
                    res["s2_before"] = res["s2_after"] = float(m.group(1))
                continue
            if "...." not in line and "..." in line:
                lo = line.strip().lower()
                v = re.findall(_F, line)
                if v:
                    if lo.startswith("zero point energy"):
                        res["zpe"] = float(v[0])
                        continue
                    if lo.startswith("total enthalpy"):
                        res["h"] = float(v[0])
                        continue
                    if lo.startswith("final gibbs free"):
                        res["g"] = float(v[0])
                        continue
                m = _TEMP.match(line)
                if m:
                    res["temperature"] = float(m.group(1))
                    continue
                m = _PRES.match(line)
                if m:
                    res["pressure"] = float(m.group(1))
                    continue
            if line.strip().lower().startswith("total thermal energy"):
                v = re.findall(_F, line)
                if v:
                    res["e_thermal"] = float(v[0])
                continue
            if "ORCA TERMINATED NORMALLY" in line:
                normal = True
                continue
            if "error termination" in line:
                errored = True
                m = _ERRMOD.search(line)
                if m and error_mod is None:
                    error_mod = m.group(1)
            if "TOTAL RUN TIME" in line:
                m = _RUNTIME.search(line)
                if m:
                    d, h, mi, s, ms = (int(x) for x in m.groups())
                    res["elapsed_s"] += d * 86400 + h * 3600 + mi * 60 + s + ms / 1000
                continue
            for msg in NOTABLE:
                if msg in line and msg not in messages:
                    messages[msg] = line.strip()
                    if msg in ("ERROR !!!", "INPUT ERROR", "UNRECOGNIZED OR DUPLICATED KEYWORD", "aborting the run",
                               "ABORTING THE RUN"):
                        errored = True
                    break

    # 末尾の数行
    try:
        with open(path, "rb") as fb:
            fb.seek(0, 2)
            size = fb.tell()
            fb.seek(max(0, size - 600))
            tail_txt = fb.read().decode("utf-8", errors="replace").replace("\r", "")
            res["truncated_tail"] = tail_txt.strip().split("\n")[-3:]
    except OSError:
        pass

    if mode == "geom" and rows:
        geom = rows
    if mode == "conv" and conv.get("flags"):
        res["opt_steps"].append(conv)

    # 入力（エコー）の解釈
    inp = parse_orca_input_text("\n".join(inp_lines)) if inp_lines else {}
    rinfo = {k: inp.get(k) for k in ("route", "keywords", "method", "route_basis", "job_types", "opt_options",
                                     "solvent_model", "solvent", "dispersion", "geom_check", "guess_read",
                                     "nmr_options")} if inp else {}
    res["input"] = inp
    res["route_info"] = rinfo
    res["route"] = inp.get("route") or ""
    res["title"] = inp.get("title") or None
    jt = list(inp.get("job_types") or [])
    if res["scan_points"] and "scan" not in jt:
        jt.append("scan")
    if freqs and "freq" not in jt:
        jt.append("freq")
    res["job_types"] = jt or ["sp"]
    if res["charge"] is None:
        res["charge"], res["multiplicity"] = inp.get("charge"), inp.get("multiplicity")
    if inp.get("cpu"):
        res["link0"]["nprocs"] = inp["cpu"]

    res["e_scf"] = last_e
    meth = (inp.get("method") or "").replace(ORCA_TAG, "")
    if meth:
        spin = "U" if hftyp == "UHF" else ("RO" if hftyp == "ROHF" else "R")
        res["scf_method"] = spin + meth.upper()

    # 終了状態
    if normal:
        status = "normal"
    elif errored:
        status = "error"
    else:
        status = "incomplete"
    res["status"] = status
    res["error_link"] = None
    res["error_module"] = error_mod
    res["steps"] = [{"route": res["route"], "normal": normal, "error_link": None}]
    res["n_steps"] = 1
    res["n_normal"] = 1 if normal else 0
    res["messages"] = list(messages.values())

    # 構造
    if geom:
        res["geometry"] = geom
        res["geometry_kind"] = "orca"
        if res["n_atoms"] is None:
            res["n_atoms"] = len([a for a in geom if a["el"] != "Bq"])
        res["formula"] = formula_from_symbols([a["el"] for a in geom])
    else:
        res["formula"] = inp.get("formula")

    # 軌道
    def occ_split(orbs):
        occ = [e for o, e in orbs if o > 0.5]
        virt = [e for o, e in orbs if o <= 0.5]
        return occ, virt

    if orb_a:
        occ, virt = occ_split(orb_a)
        res["alpha_occ_n"] = len(occ) or None
        res["homo_energy"] = occ[-1] if occ else None
        res["lumo_energy"] = virt[0] if virt else None
        res["n_alpha"] = len(occ) or None
    if orb_b:
        occ, virt = occ_split(orb_b)
        res["beta_occ_n"] = len(occ)
        res["beta_homo_energy"] = occ[-1] if occ else None
        res["beta_lumo_energy"] = virt[0] if virt else None
        res["n_beta"] = len(occ)
    elif orb_a and res["n_alpha"]:
        singly = sum(1 for o, _ in orb_a if 0.5 < o < 1.5)
        res["n_beta"] = res["n_alpha"] - singly
    if nel is not None and res["n_alpha"] is None and res["multiplicity"]:
        res["n_alpha"] = (nel + res["multiplicity"] - 1) // 2
        res["n_beta"] = nel - res["n_alpha"]

    # 振動：並進・回転の 0.00 を除く
    if freqs:
        idx = sorted(freqs)
        first = next((i for i in idx if freqs[i] != 0.0), None)
        keep = [i for i in idx if first is not None and i >= first]
        res["frequencies"] = [freqs[i] for i in keep]
        res["ir_intensities"] = [irs.get(i, 0.0) for i in keep] if irs else []
        res["n_imag"] = sum(1 for f in res["frequencies"] if f < 0)
        res["lowest_freq"] = min(res["frequencies"]) if res["frequencies"] else None
    else:
        res["lowest_freq"] = None
    res["n_lines"] = n_lines
    return res


# ---- ヘシアン（.hess） --------------------------------------------------------------

def parse_orca_hess(path: str | Path) -> dict:
    """$vibrational_frequencies と $atoms だけを読む（ヘシアン本体は読まない）。"""
    freqs: list[float] = []
    atoms: list[dict] = []
    with open_stream(path) as fh:
        mode = None
        left = 0
        for line in fh:
            s = line.strip()
            if s.startswith("$"):
                mode = s[1:].lower()
                left = -1
                continue
            if mode in ("vibrational_frequencies", "atoms"):
                if left == -1:
                    try:
                        left = int(s.split()[0])
                    except (ValueError, IndexError):
                        mode = None
                    continue
                if left <= 0:
                    mode = None
                    continue
                p = s.split()
                try:
                    if mode == "vibrational_frequencies":
                        freqs.append(float(p[1]))
                    else:
                        b = 0.529177210903
                        atoms.append({"el": normalize_symbol(p[0]), "x": float(p[2]) * b, "y": float(p[3]) * b,
                                      "z": float(p[4]) * b})
                except (ValueError, IndexError):
                    pass
                left -= 1
    first = next((i for i, f in enumerate(freqs) if f != 0.0), len(freqs))
    fr = freqs[first:]
    return {"kind": "hess", "frequencies": fr, "n_imag": sum(1 for f in fr if f < 0), "atoms": atoms,
            "n_atoms": len(atoms), "formula": formula_from_symbols([a["el"] for a in atoms]) if atoms else None}
