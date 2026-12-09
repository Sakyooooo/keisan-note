"""系譜（設計書 7.2）。

| 種類 | 根拠 | 確度 |
| oldchk | 子の %oldchk = 親の %chk | 確定 |
| geom_check | geom=check で %oldchk なし（同じ chk） | 確定 |
| script_generated | .sh 内の python が親 .log から子 .com を生成 | 確定 |
| title_reference | タイトルの「from scan point C-C 2.10」などとスキャン点の一致 | 推定 |
| manual | ユーザーが付けた | 確定 |
| moinp | ORCA：子の %moinp = 親の .gbw | 確定 |
| xyzfile | ORCA：* xyzfile の .xyz = 親が書き出した最終構造 | 確定 |
"""
from __future__ import annotations

import re

_TITLE_SCAN = re.compile(r"from\s+scan(?:\s+point)?\s+(?:([A-Za-z]{1,2}\s*[-–]\s*[A-Za-z]{1,2})\s+)?(\d+\.\d+)", re.I)


def chk_base(name: str | None) -> str | None:
    if not name:
        return None
    n = name.replace("\\", "/").rsplit("/", 1)[-1].strip().strip('"')
    return n.lower()


def _pick(cands: list[dict], child: dict) -> dict | None:
    if not cands:
        return None
    nc = [c for c in cands if not c["is_copy"]] or cands
    same = [c for c in nc if c["dir"] == child["dir"]]
    pool = same or nc
    with_res = [c for c in pool if c.get("log") or c.get("fchk")]
    pool = with_res or pool
    return max(pool, key=lambda c: c.get("sort_time") or 0)


def build_edges(calcs: list[dict]) -> list[dict]:
    by_chk: dict[str, list[dict]] = {}
    for c in calcs:
        b = chk_base(c.get("chk"))
        if b:
            by_chk.setdefault(b, []).append(c)
    by_name: dict[str, list[dict]] = {}
    for c in calcs:
        by_name.setdefault(c["name"], []).append(c)

    edges: list[dict] = []
    have = set()

    def add(p, ch, kind, conf, note=None):
        if p is None or p is ch:
            return
        k = (p["key"], ch["key"])
        if k in have:
            return
        have.add(k)
        edges.append({"parent": p["key"], "child": ch["key"], "kind": kind, "confidence": conf, "note": note})

    for c in calcs:
        old = chk_base(c.get("oldchk"))
        if old:
            cands = [x for x in by_chk.get(old, []) if x is not c]
            add(_pick(cands, c), c, "moinp" if c.get("program") == "orca" else "oldchk", "certain")
        elif c.get("geom_check") and c.get("chk"):
            mine = chk_base(c["chk"])
            cands = [x for x in by_chk.get(mine, []) if x is not c and (x.get("sort_time") or 0) <= (c.get("sort_time") or 0)]
            add(_pick(cands, c), c, "geom_check", "certain")
        xf = c.get("xyzfile")
        if xf:  # ORCA：* xyzfile 0 1 prev.xyz → prev（.xyz は ORCA が計算名で書き出す最終構造）
            st = chk_base(xf)
            st = re.sub(r"(_trj)?\.xyz$", "", st or "")
            cands = [x for x in calcs if x is not c and x["name"].lower() == st]
            add(_pick(cands, c), c, "xyzfile", "certain")
        src = c.get("generated_from")
        if src:
            stem = src.rsplit(".", 1)[0]
            add(_pick(by_name.get(stem, []), {"dir": c.get("script_dir", c["dir"])}), c, "script_generated", "certain")

    # タイトルからの推定（スキャン点）
    scans = [c for c in calcs if c.get("scan_points")]
    for c in calcs:
        if any(e["child"] == c["key"] for e in edges):
            continue
        m = _TITLE_SCAN.search(c.get("title") or "")
        if not m:
            continue
        val = float(m.group(2))
        best = None
        for s in scans:
            if s is c:
                continue
            for p in s["scan_points"]:
                if p.get("value") is not None and abs(p["value"] - val) < 0.006:
                    score = (1 if s["dir"] == c["dir"] or s["dir"].startswith(c["dir"]) or c["dir"].startswith(s["dir"]) else 0,
                             s.get("sort_time") or 0)
                    if best is None or score > best[0]:
                        best = (score, s, p)
                    break
        if best:
            _, s, p = best
            note = f"タイトル「{m.group(0)}」とスキャン点 {p['value']:.2f} Å（{'収束' if p['converged'] else '未収束'}）が一致"
            add(s, c, "title_reference", "inferred", note)
    return edges
