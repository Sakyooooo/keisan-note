"""Gaussian の route 行（# で始まる行）の解釈。.com と .log の両方から使う。"""
from __future__ import annotations

import re

from .common import split_top_level

# 汎関数・手法として扱う名前（先頭の r / u / ro は外して照合する）
KNOWN_METHODS = {
    "m06l", "m06", "m062x", "m06hf", "m05", "m052x", "m11", "m11l", "mn15", "mn15l", "n12",
    "b3lyp", "b3pw91", "b3p86", "blyp", "bp86", "bpw91", "pbepbe", "pbe1pbe", "pbe0", "pw91pw91",
    "tpss", "tpsstpss", "tpssh", "revtpss", "wb97xd", "wb97x", "wb97", "cam-b3lyp", "lc-wpbe",
    "lc-blyp", "hseh1pbe", "b2plyp", "b2plypd3", "mpw1pw91", "mpwpw91", "b97d", "b97d3", "x3lyp",
    "o3lyp", "svwn", "lsda", "hf", "mp2", "mp3", "mp4", "ccsd", "ccsd(t)", "cis", "am1", "pm6",
    "pm7", "pm3", "uff", "dreiding", "apfd", "pw6b95", "pw6b95d3", "b3lyp-d3", "sogga11x", "n12sx",
    "b1lyp", "bmk", "b98", "hcth", "thcth", "vsxc", "pbeh1pbe", "hfs", "xalpha", "lc-wpbeh",
}
GEN_BASIS = {"gen", "genecp"}
CHK_BASIS = ("chkbasis", "chkbas", "checkbasis")  # 基底を chk から引き継ぐ指定

_DISP_BY_METHOD = {"wb97xd": "wB97X-D 内蔵", "b97d": "B97-D 内蔵", "b97d3": "D3 内蔵", "b2plypd3": "D3 内蔵"}


def _strip_spin_prefix(name: str) -> str:
    """先頭の r / u / ro と、M06-2X・M06-L のようなハイフンを外してそろえる。"""
    n = name.lower()
    for x in (n, n.replace("-", "")):
        for p in ("", "ro", "r", "u"):
            if x.startswith(p) and x[len(p):] in KNOWN_METHODS:
                return x[len(p):]
    return n


def tokenize_route(route: str) -> list[str]:
    """空白かカンマで区切る（括弧の中では区切らない）。「b3lyp / 6-31g(d)」「opt = ts」のような空白は詰める。"""
    route = re.sub(r"\s*([/=])\s*", r"\1", route.strip())
    if route.startswith("#"):
        route = route[1:]
        if route[:1].lower() in ("p", "n", "t") and (len(route) == 1 or route[1] == " "):
            route = route[1:]
    tokens, depth, cur = [], 0, []
    for ch in route:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if (ch.isspace() or ch == ",") and depth == 0:
            if cur:
                tokens.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
    if cur:
        tokens.append("".join(cur))
    return [t for t in tokens if t]


def parse_options(value: str) -> dict[str, str]:
    """'(cpcm,solvent=benzene)' → {'cpcm': '', 'solvent': 'benzene'}"""
    v = value.strip()
    if v.startswith("(") and v.endswith(")"):
        v = v[1:-1]
    out: dict[str, str] = {}
    for part in split_top_level(v):
        if "=" in part:
            k, val = part.split("=", 1)
            out[k.strip().lower()] = val.strip().lower()
        else:
            out[part.strip().lower()] = ""
    return out


def parse_route(route: str) -> dict:
    """route 文字列から、手法・基底・ジョブ種類・溶媒・分散補正などを取り出す。"""
    norm = " ".join(route.lower().split())
    tokens = tokenize_route(norm)
    kw: dict[str, str] = {}
    method = None
    basis = None
    for t in tokens:
        # 「手法/基底」。3 つ目があれば密度フィッティング用の基底（m06l/gen/auto）。iop(3/124=40) の / は括弧の中なので関係ない
        level = split_top_level(t, "/")
        if len(level) > 1 and "=" not in level[0]:
            method, basis = _strip_spin_prefix(level[0]), level[1]
            continue
        if "=" in t:
            k, v = t.split("=", 1)
        elif "(" in t:
            k, v = t.split("(", 1)
            v = "(" + v
        else:
            k, v = t, ""
        k = k.lower()
        kw[k] = v
        if _strip_spin_prefix(k) in KNOWN_METHODS and method is None and not v:
            method = _strip_spin_prefix(k)
        if k in GEN_BASIS and basis is None:
            basis = k

    opt_opts = parse_options(kw["opt"]) if "opt" in kw and kw["opt"] else {}
    if "opt" in kw and kw["opt"] and "(" not in kw["opt"]:
        opt_opts = parse_options(kw["opt"])

    job_types: list[str] = []
    if "opt" in kw:
        job_types.append("opt")
        if "ts" in opt_opts or "qst2" in opt_opts or "qst3" in opt_opts:
            job_types.append("ts")
        if "modredundant" in opt_opts:
            job_types.append("modredundant")
    if "scan" in kw:
        job_types.append("scan")
    if "freq" in kw:
        job_types.append("freq")
    if "nmr" in kw:
        job_types.append("nmr")
    if "td" in kw or "tddft" in kw:
        job_types.append("td")
    if "irc" in kw:
        job_types.append("irc")
    if not any(j in job_types for j in ("opt", "freq", "nmr", "td", "irc", "scan")):
        job_types.append("sp")

    solvent_model = None
    solvent = None
    so = parse_options(kw["scrf"]) if kw.get("scrf") else {}
    scrf_check = "check" in so and "solvent" not in so  # 溶媒は chk から引き継ぐ（この行だけでは分からない）
    if "scrf" in kw and not scrf_check:
        for model in ("cpcm", "pcm", "smd", "iefpcm", "ipcm", "scipcm"):
            if model in so:
                solvent_model = model.upper()
        solvent = so.get("solvent") or so.get("read") or None
        if solvent_model is None:
            solvent_model = "PCM"
        if solvent is None:
            solvent = "water"

    dispersion = None
    disp = next((v for k, v in kw.items() if len(k) >= 2 and "empiricaldispersion".startswith(k)), None)  # em=gd3bj も同じ
    if disp is not None:
        dispersion = disp.strip("()").upper() or "GD3"
    elif method in _DISP_BY_METHOD:
        dispersion = _DISP_BY_METHOD[method]

    geom = kw.get("geom", "")
    guess = kw.get("guess", "")
    return {
        "route": norm,
        "keywords": kw,
        "method": method,
        "route_basis": basis,
        "job_types": job_types,
        "opt_options": opt_opts,
        "solvent_model": solvent_model,
        "solvent": solvent,
        "scrf_check": scrf_check,
        "basis_check": basis in CHK_BASIS or (basis is None and any(k in kw for k in CHK_BASIS)),
        "dispersion": dispersion,
        "geom_check": bool(re.search(r"(all)?check", geom)),
        "guess_read": "read" in guess or "check" in guess,
        "nmr_options": kw.get("nmr", ""),
    }


def pretty_method(method: str | None) -> str:
    if not method:
        return "?"
    if method.endswith(" (orca)"):
        base = method[: -len(" (orca)")]
        orca = {"r2scan-3c": "r²SCAN-3c", "b97-3c": "B97-3c", "pbeh-3c": "PBEh-3c", "hf-3c": "HF-3c",
                "wb97x-3c": "ωB97X-3c", "wb97x-d3": "ωB97X-D3", "wb97x-d4": "ωB97X-D4", "wb97x-v": "ωB97X-V",
                "wb97m-v": "ωB97M-V", "wb97m-d3bj": "ωB97M-D3BJ", "wb97m-d4": "ωB97M-D4", "b3lyp/g": "B3LYP/G",
                "m062x": "M06-2X", "m06l": "M06-L", "dlpno-ccsd(t)": "DLPNO-CCSD(T)", "gfn2-xtb": "GFN2-xTB",
                "xtb": "GFN2-xTB", "xtb2": "GFN2-xTB"}
        return (orca.get(base) or pretty_method(base)) + "（ORCA）"
    table = {
        "m06l": "M06-L", "m062x": "M06-2X", "m06": "M06", "b3lyp": "B3LYP", "wb97xd": "ωB97X-D",
        "pbe1pbe": "PBE0", "pbe0": "PBE0", "cam-b3lyp": "CAM-B3LYP", "b3pw91": "B3PW91", "tpssh": "TPSSh",
        "bp86": "BP86", "hf": "HF", "mp2": "MP2", "b97d3": "B97-D3", "pbepbe": "PBE",
    }
    return table.get(method, method.upper())


def pretty_basis(b: str | None) -> str:
    if not b:
        return "?"
    s = b
    low = s.lower()
    if low == "sdd":
        return "SDD"
    if low.startswith("lanl2dz"):
        return "LANL2DZ"
    if low.startswith("def2"):
        return "def2-" + s[5:].upper()
    s = re.sub(r"g\b", "G", s, flags=re.I)
    s = s.replace("g(", "G(").replace("g*", "G*")
    return s


def basis_size_score(b: str | None) -> int:
    """「基底が大きい」を比べるためのおおまかな点数。"""
    if not b:
        return 0
    s = b.lower()
    score = 0
    if "6-311" in s:
        score += 30
    elif "6-31" in s:
        score += 20
    elif "3-21" in s:
        score += 10
    for tag, pts in (("tzvp", 32), ("qzvp", 45), ("svp", 18), ("cc-pvtz", 40), ("cc-pvqz", 50), ("cc-pvdz", 25)):
        if tag in s:
            score = max(score, pts)
    if "++" in s:
        score += 4
    elif "+" in s or "aug" in s:
        score += 3
    if "**" in s or "(d,p)" in s or "(2d,p)" in s or "(df,pd)" in s:
        score += 2
    elif "*" in s or "(d)" in s:
        score += 1
    return score
