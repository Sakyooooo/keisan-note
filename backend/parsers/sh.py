"""SQUID の PBS（NQSV）ジョブスクリプト（.sh）のパーサー。"""
from __future__ import annotations

import re
from pathlib import Path

from .common import parse_hms, read_text

_NAME = r"""(?:"([^"]+)"|'([^']+)'|([^\s"'<>|;&]+))"""  # ファイル名 1 つ（引用符があれば空白も含む）
_G16 = re.compile(rf"""(?:^|[\s/"'])g(?:16|09)["']?\s*<\s*{_NAME}\s*>&?\s*{_NAME}""")
_G16_ARG = re.compile(rf"""(?:^|[\s/"'])g(?:16|09)["']?\s+{_NAME}(?:\s+{_NAME})?""")  # g16 name.com [name.log]
_ORCA = re.compile(rf"""(?:^|[\s/"'])orca["']?\s+{_NAME}[^<>|]*?(?:&>|>&|1?>)\s*{_NAME}""")
_ORCA2MKL = re.compile(rf"""(?:^|[\s/"'])orca_2mkl["']?\s+{_NAME}\s+-molden""")
_FORMCHK = re.compile(rf"""(?:^|[\s/"'])formchk["']?(?:\s+-\w+)*\s+{_NAME}(?:\s+{_NAME})?""", re.I)
_PY_HEREDOC = re.compile(r"""python3?\s+-\s+"?([^\s"<>]+)"?\s*>\s*"?([^\s"<>]+)"?\s*<<\s*['"]?(\w+)['"]?""")
_HEREDOC = re.compile(r"""<<-?\s*['"]?(\w+)['"]?""")
_PBS = re.compile(r"^#PBS\s+-l\s+(\w+)=(\S+)")

_ASSIGN = re.compile(r"^(?:export\s+|readonly\s+|local\s+)?([A-Za-z_]\w*)=(.*)$")
_FOR = re.compile(r"^for\s+([A-Za-z_]\w*)\s+in\s+(.*)$")
_VAR = re.compile(r"\$(?:\{(\w+)(?:(%%?|##?)([^}]*))?\}|(\w+))")
_BASENAME = re.compile(r"(?:\$\(|`)\s*basename\s+[\"']?([^\s\"'`)]+)[\"']?(?:\s+[\"']?([^\s\"'`)]+)[\"']?)?\s*[)`]")
_RANGE = re.compile(r"^(.*)\{(-?\d+)\.\.(-?\d+)\}(.*)$")
_SEQ = re.compile(r"(?:\$\(|`)\s*seq\s+(-?\d+)(?:\s+(-?\d+))?\s*[)`]")
MAX_STEPS = 3000  # ループを展開して調べる命令の上限（書き間違いで止まらなくなるのを防ぐ）


def _cut(value: str, op: str, pattern: str) -> str:
    """${f%.com}（後ろを削る）・${f##*/}（前を削る）。% と # は短く、%% と ## は長く一致したところを削る。"""
    rx = re.compile("".join(".*" if ch == "*" else "." if ch == "?" else re.escape(ch) for ch in pattern), re.S)
    n = len(value)
    if op[0] == "%":
        ends = range(n, -1, -1) if op == "%" else range(n + 1)
        return next((value[:i] for i in ends if rx.fullmatch(value[i:])), value)
    ends = range(n + 1) if op == "#" else range(n, -1, -1)
    return next((value[i:] for i in ends if rx.fullmatch(value[:i])), value)


def _expand(s: str, env: dict) -> str:
    """シェル変数（$f、${f}、${f%.com}）と $(basename $f .com) を、分かるものだけ値にする。"""
    def var(m):
        name = m.group(1) or m.group(4)
        v = env.get(name)
        if not isinstance(v, str):
            return m.group(0)
        return _cut(v, m.group(2), m.group(3)) if m.group(2) else v

    def base(m):
        name = m.group(1).rsplit("/", 1)[-1]
        return name[: -len(m.group(2))] if m.group(2) and name.endswith(m.group(2)) else name
    return _BASENAME.sub(base, _VAR.sub(var, s))


def _for_values(text: str, env: dict) -> list[str]:
    """for の「in」のあとの並び：そのままの名前・配列 "${a[@]}"・{1..5}・$(seq 1 5)"""
    text = _SEQ.sub(lambda m: " ".join(map(str, range(int(m[1]) if m[2] else 1, int(m[2] or m[1]) + 1))), text)
    out: list[str] = []
    for word in text.split():
        word = word.strip("\"'")
        m = re.fullmatch(r"\$\{(\w+)\[[@*]\]\}", word)
        if m:
            v = env.get(m.group(1))
            out += v if isinstance(v, list) else []
            continue
        m = _RANGE.match(word)
        if m:
            a, b = int(m[2]), int(m[3])
            out += [f"{m[1]}{i}{m[4]}" for i in range(a, b + (1 if b >= a else -1), 1 if b >= a else -1)]
        else:
            out += _expand(word, env).split()
    return out


def _file(m: re.Match, k: int) -> str | None:
    """正規表現の k 番目の _NAME に当たるファイル名（フォルダは除く）。変数やワイルドカードが残っていれば分からないので None"""
    name = next((g for g in m.groups()[3 * k: 3 * k + 3] if g), None)
    name = name.rsplit("/", 1)[-1].strip() if name else None
    return name if name and not re.search(r"[$`*?\[\]{}()]", name) else None


def _add(items: list[dict], item: dict) -> None:
    if item not in items:
        items.append(item)


def _command(c: str, res: dict) -> None:
    m = _G16.search(c)
    if m:
        a, b = _file(m, 0), _file(m, 1)
        if a and b:
            _add(res["jobs"], {"input": a, "output": b})
        return
    m = _ORCA.search(c)
    if m:
        a, b = _file(m, 0), _file(m, 1)
        if a and b and a.lower().endswith(".inp"):
            _add(res["jobs"], {"input": a, "output": b, "program": "orca"})
        return
    m = _G16_ARG.search(c)
    if m:
        a, b = _file(m, 0), _file(m, 1)
        if a and a.lower().endswith((".com", ".gjf")):  # 出力の名前を書かなければ、同じ名前の .log になる
            _add(res["jobs"], {"input": a, "output": b if b and b.lower().endswith((".log", ".out")) else a[:-4] + ".log"})
        return
    m = _ORCA2MKL.search(c)
    if m:  # ORCA の .gbw → .molden.input（計算ノートで .fchk にできる）
        base = _file(m, 0)
        if base:
            base = base[:-4] if base.endswith(".gbw") else base
            _add(res["formchk"], {"chk": base + ".gbw", "fchk": base + ".molden.input"})
        return
    m = _FORMCHK.search(c)
    if m:
        chk, fchk = _file(m, 0), _file(m, 1)
        if chk:
            chk = chk if chk.lower().endswith(".chk") else chk + ".chk"
            _add(res["formchk"], {"chk": chk, "fchk": fchk if fchk and fchk.lower().endswith((".fchk", ".fch")) else chk[:-4] + ".fchk"})


def _run(cmds: list[str], env: dict, res: dict, left: list[int]) -> None:
    """命令を順に見る。変数に値を入れ、for は値ごとに中身を繰り返して、どのファイルを計算するかを調べる（実行はしない）。"""
    i = 0
    while i < len(cmds):
        c = cmds[i]
        i += 1
        left[0] -= 1
        if left[0] < 0:
            return
        m = _FOR.match(c)
        if m or re.match(r"(while|until|select)\b", c):
            depth, j = 1, i
            while j < len(cmds) and depth:
                depth += 1 if re.match(r"(for|while|until|select)\b", cmds[j]) else -1 if cmds[j] == "done" else 0
                j += 1
            body = cmds[i: j - 1 if depth == 0 else j]
            values = _for_values(m.group(2), env) if m else []
            for v in values:
                env[m.group(1)] = v
                _run(body, env, res, left)
            if not values:  # 並びが分からないとき（*.com など）も、中に直接書いてある名前は拾う
                if m:
                    env.pop(m.group(1), None)
                _run(body, env, res, left)
            i = j
            continue
        m = _ASSIGN.match(c)
        if m:
            name, v = m.group(1), m.group(2).strip()
            if v.startswith("(") and v.endswith(")"):
                env[name] = _for_values(v[1:-1], env)
            else:
                env[name] = _expand(v.strip("\"'"), env)
            continue
        _command(_expand(c, env), res)


def _split_commands(line: str) -> list[str]:
    """; と && と || で区切る（引用符の中では区切らない）。先頭の do・then・else は外す。"""
    parts = re.findall(r"""(?:"[^"]*"|'[^']*'|&(?!&)|\|(?!\|)|[^;&|"'])+""", line)
    out = []
    for p in parts:
        p = re.sub(r"^(?:(?:do|then|else)\s+)+", "", p.strip())
        if p and p not in ("do", "then", "else", "fi"):
            out.append(p)
    return out


def parse_sh_text(text: str) -> dict:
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
    generating = False  # heredoc の中身が、入力ファイルを作る Python か
    body: list[str] = []
    cmds: list[str] = []
    for raw in re.sub(r"\\\r?\n", " ", text).split("\n"):
        ln = raw.strip()
        if heredoc_end is not None:
            if ln == heredoc_end:
                heredoc_end = None
                if generating:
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
            src, dst, heredoc_end = m.groups()
            res["generated"].append({"source": src, "output": dst})
            generating = True
            continue
        m = _HEREDOC.search(ln)
        if m and "<<<" not in ln:
            heredoc_end, generating = m.group(1), False
            ln = ln[: m.start()]
        cmds += _split_commands(re.sub(r"(?:^|\s)#.*$", "", ln))
    _run(cmds, {}, res, [MAX_STEPS])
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
