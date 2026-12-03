"""パーサー共通の道具。

- 改行は CRLF / LF の両方に対応（universal newlines）
- 読めない文字は置き換えて読み飛ばす（errors="replace"）
- Windows のメモ帳で書かれた Shift_JIS のファイルも読めるようにする
"""
from __future__ import annotations

import re
from pathlib import Path

ELEMENTS = [
    "X", "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S",
    "Cl", "Ar", "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge",
    "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
    "In", "Sn", "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd",
    "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th", "Pa", "U",
]
SYMBOL_TO_Z = {s.lower(): i for i, s in enumerate(ELEMENTS)}
BOHR_TO_ANG = 0.529177210903
HARTREE_TO_KCAL = 627.5095


def symbol(z: int) -> str:
    if 0 < z < len(ELEMENTS):
        return ELEMENTS[z]
    return "X"


def normalize_symbol(s: str) -> str:
    """'C1' や 'c' や 'Bq' を正規の元素記号にそろえる。"""
    m = re.match(r"([A-Za-z]{1,2})", s.strip())
    if not m:
        return s
    t = m.group(1)
    if t.lower() == "bq":
        return "Bq"
    if t.lower() in SYMBOL_TO_Z:
        return t[0].upper() + t[1:].lower()
    if t[0].lower() in SYMBOL_TO_Z:
        return t[0].upper()
    return t


def read_text(path: str | Path) -> str:
    """小さいテキストファイルを読む。UTF-8 → CP932 → 置き換え の順に試す。"""
    raw = Path(path).read_bytes()
    for enc in ("utf-8", "cp932"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    if text.startswith("﻿"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def open_stream(path: str | Path):
    """大きいファイルを1行ずつ読むためのストリーム。"""
    return open(path, "r", encoding="utf-8", errors="replace", newline=None)


def formula_from_symbols(symbols: list[str]) -> str:
    """Hill 方式の組成式（C, H, その他アルファベット順）。Bq などのゴーストは除く。"""
    counts: dict[str, int] = {}
    for s in symbols:
        if s in ("Bq", "X", "Gh") or s.lower() not in SYMBOL_TO_Z:
            continue
        counts[s] = counts.get(s, 0) + 1
    order = []
    if "C" in counts:
        order.append("C")
        if "H" in counts:
            order.append("H")
    order += sorted(k for k in counts if k not in order)
    return "".join(f"{k}{counts[k] if counts[k] > 1 else ''}" for k in order)


def parse_duration(text: str) -> float | None:
    """'9 days  8 hours 53 minutes 25.1 seconds.' → 秒"""
    m = re.search(r"(\d+)\s+days?\s+(\d+)\s+hours?\s+(\d+)\s+minutes?\s+([\d.]+)\s+seconds?", text)
    if not m:
        return None
    d, h, mi, s = m.groups()
    return int(d) * 86400 + int(h) * 3600 + int(mi) * 60 + float(s)


def parse_hms(text: str) -> int | None:
    """'24:00:00' → 秒"""
    m = re.match(r"\s*(\d+):(\d+):(\d+)", text)
    if not m:
        return None
    h, mi, s = (int(x) for x in m.groups())
    return h * 3600 + mi * 60 + s


def split_top_level(s: str, sep: str = ",") -> list[str]:
    """括弧の外にある区切りだけで分割する。"""
    out, depth, cur = [], 0, []
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]
