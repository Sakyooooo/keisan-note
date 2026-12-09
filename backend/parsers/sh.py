"""SQUID の PBS（NQSV）ジョブスクリプト（.sh）のパーサー。"""
from __future__ import annotations

import re
from pathlib import Path

from .common import parse_hms, read_text

_G16 = re.compile(r"""g16"?\s*<\s*"?([^\s"<>|;&]+)"?\s*>&?\s*"?([^\s"<>|;&]+)""")
_ORCA = re.compile(r"""(?:^|[\s/"])orca"?\s+"?([^\s"<>|;&]+\.inp)"?\s*(?:&>|>&|1?>)\s*"?([^\s"<>|;&]+)"?""")
_ORCA2MKL = re.compile(r"""(?:^|[\s/"])orca_2mkl"?\s+"?([^\s"<>|;&]+?)"?\s+-molden""")
_FORMCHK = re.compile(r"""formchk"?\s+"?([^\s";|&]+\.chk)"?(?:\s+"?([^\s";|&]+\.fchk)"?)?""", re.I)
_PY_HEREDOC = re.compile(r"""python3?\s+-\s+"?([^\s"<>]+)"?\s*>\s*"?([^\s"<>]+)"?\s*<<\s*['"]?(\w+)['"]?""")
_PBS = re.compile(r"^#PBS\s+-l\s+(\w+)=(\S+)")


def parse_sh_text(text: str) -> dict:
    lines = text.split("\n")
    res: dict = {
        "elapstim_req": None,
        "elapstim_req_s": None,
        "cpunum_job": None,
        "memsz_job": None,
        "queue": None,
        "jobs": [],
        "formchk": [],
        "generated": [],
    }
    heredoc_end = None
    body: list[str] = []
    for raw in lines:
        ln = raw.strip()
        if heredoc_end is not None:
            if ln == heredoc_end:
                heredoc_end = None
                res["generated"][-1].update(_generated_input_info("\n".join(body)))
                body = []
            else:
                body.append(raw)
            continue
        if ln.startswith("#PBS"):
            m = _PBS.match(ln)
            if m:
                k, v = m.groups()
                if k == "elapstim_req":
                    res["elapstim_req"] = v
                    res["elapstim_req_s"] = parse_hms(v)
                elif k == "cpunum_job":
                    res["cpunum_job"] = int(v) if v.isdigit() else v
                elif k == "memsz_job":
                    res["memsz_job"] = v
            m = re.match(r"^#PBS\s+-q\s+(\S+)", ln)
            if m:
                res["queue"] = m.group(1)
            continue
        if ln.startswith("#"):
            continue
        m = _PY_HEREDOC.search(ln)
        if m:
            src, dst, end = m.groups()
            res["generated"].append({"source": src, "output": dst})
            heredoc_end = end
            continue
        m = _G16.search(ln)
        if m:
            res["jobs"].append({"input": m.group(1), "output": m.group(2)})
            continue
        m = _ORCA.search(ln)
        if m:
            res["jobs"].append({"input": m.group(1), "output": m.group(2), "program": "orca"})
            continue
        m = _ORCA2MKL.search(ln)
        if m:  # ORCA の .gbw → .molden.input（計算ノートで .fchk にできる）
            base = m.group(1)
            base = base[:-4] if base.endswith(".gbw") else base
            res["formchk"].append({"chk": base + ".gbw", "fchk": base + ".molden.input"})
            continue
        m = _FORMCHK.search(ln)
        if m:
            chk = m.group(1)
            fchk = m.group(2) or (chk[:-4] + ".fchk")
            res["formchk"].append({"chk": chk, "fchk": fchk})
    return res


def _generated_input_info(code: str) -> dict:
    """heredoc の python が print する .com の中身から route と gen ブロックを拾う。"""
    out_text = []
    for m in re.finditer(r"print\(\s*(?:f)?([\"'])(.*?)\1\s*\)", code, re.S):
        out_text.append(m.group(2).encode("utf-8").decode("unicode_escape", errors="replace")
                        if "\\" in m.group(2) else m.group(2))
    text = "\n".join(out_text)
    info: dict = {}
    m = re.search(r"^(#[^\n]*)$", text, re.M)
    if m:
        info["route"] = m.group(1).strip()
    m = re.search(r"%chk=(\S+)", text)
    if m:
        info["chk"] = m.group(1)
    if "****" in text:
        from .com import _parse_basis_block, _parse_ecp_block, _split_sections
        secs = _split_sections(text.split("\n"))
        basis_seen = False
        for sec in secs:
            j = "\n".join(sec)
            if not basis_seen and "****" in j:
                info["basis_map"] = _parse_basis_block(sec)
                basis_seen = True
            elif basis_seen and "ecp_map" not in info:
                e = _parse_ecp_block(sec)
                if e:
                    info["ecp_map"] = e
    return info


def parse_sh(path: str | Path) -> dict:
    return parse_sh_text(read_text(path))
