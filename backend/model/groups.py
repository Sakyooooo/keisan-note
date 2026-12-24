"""分子グループの自動推定（設計書 7.4）。

1. 系譜（oldchk / geom=check / スクリプト生成 / 手動）でつながる計算は同じグループ
2. 名前の「系列」（末尾の番号・_b・_restart・コピー表記などを除いた名前）が同じなら同じグループ
3. 「A_」「B_A_」のような接頭辞の系列は同じグループ
4. まだ1件だけの計算は、組成式＋電荷が同じ1件どうしでまとめる
最後はユーザーが確定する。確定したグループの仲間に新しい計算が来たら、自動でそのグループに入れる。
"""
from __future__ import annotations

import re


class UF:
    def __init__(self, keys):
        self.p = {k: k for k in keys}

    def find(self, k):
        while self.p[k] != k:
            self.p[k] = self.p[self.p[k]]
            k = self.p[k]
        return k

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


_COPY = re.compile(r"(\s*-\s*コピー(\s*\(\d+\))?|\s*-\s*Copy|\s*\(\d+\)|-1)$", re.I)
_TAIL = re.compile(r"(_(?:\d+|b|c|restart\d*|re|freq|opt\d*[a-z]?|631|sp|nics))+$", re.I)
_PREFIX = re.compile(r"^((?:[A-Za-z]{1,3}_)*G_)")


def family(name: str) -> str:
    n = _COPY.sub("", name)
    n2 = _TAIL.sub("", n)
    n2 = re.sub(r"(?<=[A-Za-z])\d+$", "", n2) if not re.search(r"_\d+$", n) else n2
    return n2 or n


def is_copy_name(name: str) -> bool:
    return bool(re.search(r"(\s-\sコピー|\s-\sCopy|\(\d+\)$|-1$)", name, re.I))


def auto_groups(calcs: list[dict], edges: list[dict]) -> list[dict]:
    keys = [c["key"] for c in calcs]
    uf = UF(keys)
    by_key = {c["key"]: c for c in calcs}
    linked = set()  # 系譜でほかの計算とつながっている計算
    for e in edges:
        if e["kind"] in ("oldchk", "geom_check", "script_generated", "manual", "moinp", "xyzfile") and e.get("decision") != "rejected":
            uf.union(e["parent"], e["child"])
            linked |= {e["parent"], e["child"]}
    fam: dict[str, list[str]] = {}
    for c in calcs:
        fam.setdefault(family(c["name"]), []).append(c["key"])
    for f, ks in fam.items():
        for k in ks[1:]:
            uf.union(ks[0], k)
    pre: dict[str, list[str]] = {}
    for c in calcs:
        m = _PREFIX.match(c["name"])
        if m:
            pre.setdefault(m.group(1), []).append(c["key"])
    for p, ks in pre.items():
        for k in ks[1:]:
            uf.union(ks[0], k)
    comps: dict[str, list[str]] = {}
    for k in keys:
        comps.setdefault(uf.find(k), []).append(k)
    singles = [ks[0] for ks in comps.values() if len(ks) == 1]
    # 1件だけの計算は、組成式＋電荷が同じ計算を含む「系譜でできたグループ」が1つだけならそこへ入れる
    multi = [ks for ks in comps.values() if len(ks) > 1
             and not all(_PREFIX.match(by_key[k]["name"]) for k in ks)]
    rest = []
    for k in singles:
        c = by_key[k]
        fk = (c.get("formula"), c.get("charge"))
        hits = [ks for ks in multi if c.get("formula") and any(
            (by_key[x].get("formula"), by_key[x].get("charge")) == fk for x in ks)]
        if len(hits) == 1:
            uf.union(hits[0][0], k)
        else:
            rest.append(k)
    singles = rest
    by_formula: dict[tuple, list[str]] = {}
    for k in singles:
        c = by_key[k]
        if c.get("formula"):
            by_formula.setdefault((c["formula"], c.get("charge")), []).append(k)
    for fk, ks in by_formula.items():
        for k in ks[1:]:
            uf.union(ks[0], k)
    comps = {}
    for k in keys:
        comps.setdefault(uf.find(k), []).append(k)

    child_keys = {e["child"] for e in edges if e["kind"] != "title_reference"}
    groups = []
    for root, ks in comps.items():
        members = [by_key[k] for k in ks]
        name, rule = _name_group(members, child_keys, any(k in linked for k in ks))
        anchor = min(ks)
        groups.append({"gkey": "a:" + anchor, "name": name, "rule": rule, "members": ks})
    groups.sort(key=lambda g: g["name"].lower())
    return groups


def _lcp(names: list[str]) -> str:
    if not names:
        return ""
    s1, s2 = min(names), max(names)
    i = 0
    while i < min(len(s1), len(s2)) and s1[i] == s2[i]:
        i += 1
    return s1[:i]


def _name_group(members: list[dict], child_keys: set, linked: bool) -> tuple[str, str]:
    """グループの名前と、まとめた理由。linked：系譜でつながる計算が入っているか"""
    names = [m["name"] for m in members if not m["is_copy"]] or [m["name"] for m in members]
    if len(members) == 1:
        m = members[0]
        return family(m["name"]), "1件のみ"
    roots = [m for m in members if m["key"] not in child_keys and not m["is_copy"]]
    pre = {(_PREFIX.match(n).group(1) if _PREFIX.match(n) else None) for n in names}
    if len(pre) == 1 and None not in pre:
        p = pre.pop()
        return f"{p} 系", f"名前の接頭辞 {p}"
    fams = {family(n) for n in names}
    if len(fams) == 1:
        return fams.pop(), "名前の系列が同じ"
    formulas = {(m.get("formula"), m.get("charge")) for m in members}
    if linked:
        rule = "系譜（%oldchk など）でつながる"
    elif len(formulas) == 1 and None not in {f for f, _ in formulas}:
        rule = "組成式と電荷が同じ"
    else:
        rule = "名前の系列か、組成式と電荷が同じ"
    if roots:
        roots.sort(key=lambda m: (m.get("sort_time") or 0))
        return family(roots[0]["name"]), rule
    lcp = _lcp(names).rstrip("_-+ ")
    if len(lcp) >= 3:
        return lcp, rule
    one = {m.get("formula") for m in members if m.get("formula")}
    return (one.pop() if len(one) == 1 else names[0]), rule
