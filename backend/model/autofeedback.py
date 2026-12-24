"""自動で見つけた反応への「直し」を覚える仕組みと、完成形の図との突き合わせ。

直し（auto_feedback 表、索引 DB に保存。読み込むフォルダには書かない）
- hide       ：この反応は違う。sys_key の反応系を「隠した反応」に回す
- drop_state ：この段は要らない。sys_key の反応系から state_id の段を除く
- pin        ：この計算を使う。key の計算を、同じ枠のほかの計算より優先する。
               replaces があれば（付加体の段：前駆錯体・TS・生成物）、その計算は自動では使わない

完成形との突き合わせ（check_finished）
完成形として保存した図を「正解」とみなし、自動で見つけた図と段ごとに比べる。
"""
from __future__ import annotations

import json
import time
from collections import Counter

KINDS = ("hide", "drop_state", "pin")
# 同じ段とみなす構造の違い（Å）。同じ系譜（再計算・続きの計算）ならこれより離れていても同じ段
NEAR_STRUCT = 0.3


def ensure_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS auto_feedback (id INTEGER PRIMARY KEY, kind TEXT, sys_key TEXT, "
                 "data TEXT, label TEXT, created_at REAL)")


def list_feedback(conn) -> list[dict]:
    ensure_table(conn)
    return [{"id": r["id"], "kind": r["kind"], "sys_key": r["sys_key"], "data": json.loads(r["data"] or "{}"),
             "label": r["label"], "created_at": r["created_at"]}
            for r in conn.execute("SELECT * FROM auto_feedback ORDER BY id")]


def add_feedback(conn, kind: str, sys_key: str, data: dict, label: str = "") -> int:
    if kind not in KINDS:
        raise ValueError(f"kind は {KINDS} のどれか")
    ensure_table(conn)
    if kind == "pin":
        # 同じ計算にかかわる古い指定（同じ計算を使う・同じ計算を置き換える・前の指定を元に戻す）は上書き
        for f in list_feedback(conn):
            mine = {data.get("key"), data.get("replaces")} - {None, ""}
            if f["kind"] == "pin" and ({f["data"].get("key"), f["data"].get("replaces")} & mine):
                conn.execute("DELETE FROM auto_feedback WHERE id=?", (f["id"],))
    else:
        for f in list_feedback(conn):
            if f["kind"] == kind and f["sys_key"] == sys_key and f["data"] == data:
                return f["id"]
    fid = conn.execute("INSERT INTO auto_feedback(kind, sys_key, data, label, created_at) VALUES (?,?,?,?,?)",
                       (kind, sys_key, json.dumps(data, ensure_ascii=False), label, time.time())).lastrowid
    conn.commit()
    return fid


def delete_feedback(conn, fid: int) -> None:
    ensure_table(conn)
    conn.execute("DELETE FROM auto_feedback WHERE id=?", (fid,))
    conn.commit()


class Feedback:
    """探すときに使う形にまとめた直し"""

    def __init__(self, items: list[dict]):
        self.items = items
        self.prefer = {f["data"].get("key") for f in items if f["kind"] == "pin"}
        self.exclude = {f["data"].get("replaces") for f in items if f["kind"] == "pin" and f["data"].get("replaces")}
        self.exclude -= self.prefer
        self.hidden = {f["sys_key"] for f in items if f["kind"] == "hide"}
        self.drops: dict[str, set] = {}
        for f in items:
            if f["kind"] == "drop_state":
                self.drops.setdefault(f["sys_key"], set()).add(f["data"].get("state_id"))

    def key(self) -> tuple:
        return tuple((f["kind"], f["sys_key"], json.dumps(f["data"], sort_keys=True)) for f in self.items)


def load(conn) -> Feedback:
    try:
        return Feedback(list_feedback(conn))
    except Exception:
        return Feedback([])


def apply_to_systems(systems: list[dict], fb: Feedback) -> list[dict]:
    """段の削除と、隠した反応の印をつける（探した結果に後からかける）"""
    out = []
    for sy in systems:
        drops = fb.drops.get(sy.get("key"), set())
        if drops:
            keep = [i for i, sid in enumerate(sy["state_ids"]) if sid not in drops]
            sy["dropped"] = len(sy["state_ids"]) - len(keep)
            # 除いた段だけに要る計算は、「足りないもの」からも外す
            left = {m for i in keep for m in sy["state_missing"][i]}
            gone = {m for ms in sy["state_missing"] for m in ms} - left
            sy["missing"] = [m for m in sy["missing"] if m not in gone]
            sy["complete"] = not sy["missing"]
            sy["spec"]["states"] = [sy["spec"]["states"][i] for i in keep]
            for k in ("state_ids", "state_ok", "state_missing", "alts"):
                sy[k] = [sy[k][i] for i in keep]
            sy["n_states"] = len(keep)
            sy["n_ready"] = sum(1 for ok in sy["state_ok"] if ok)
        sy["hidden"] = sy.get("key") in fb.hidden or len(sy["spec"]["states"]) < 2
        out.append(sy)
    out.sort(key=lambda s: s["hidden"])  # 隠した反応は最後に（並びはそのまま）
    return out


# ---------------------------------------------------------------- 完成形との突き合わせ

def _state_match(a: list, b: list, rows: dict) -> int:
    """2 つの段（計算の key の並び）が同じか。2＝同じ計算、1＝同じ段だが使っている計算が違う、0＝違う段"""
    from .autodiagram import _atoms, _struct_dist
    if not a or not b:
        return 0
    if Counter(a) == Counter(b):
        return 2
    ra = [rows.get(k) for k in a]
    rb = [rows.get(k) for k in b]
    if any(r is None for r in ra + rb) or len(ra) != len(rb):
        return 0
    fa = sorted((r["formula"], r["charge"] or 0) for r in ra)
    fb_ = sorted((r["formula"], r["charge"] or 0) for r in rb)
    if fa != fb_:
        return 0
    left = [r for r in rb if r["key"] not in a]
    for r in ra:
        if r["key"] in b:
            continue
        hit = None
        for s in left:
            if (s["formula"], s["charge"] or 0) != (r["formula"], r["charge"] or 0):
                continue
            if (r["n_imag"] == 1) != (s["n_imag"] == 1):
                continue
            same_line = r.get("group_id") is not None and r.get("group_id") == s.get("group_id")
            d = _struct_dist(_atoms(r), _atoms(s), 3.0)
            # 組成の小さい分子（配位子・基質）は配座が違っても同じ段とみなす
            small = (r["n_atoms"] or 0) <= 40
            if same_line or small or (d is not None and d < NEAR_STRUCT):
                hit = s
                break
        if hit is None:
            return 0
        left.remove(hit)
    return 1


def _align(fin: list, auto: list, rows: dict):
    """段の並びの対応（順番を保つ最大の対応。同じ計算＝2 点、計算違い＝1 点）"""
    n, m = len(fin), len(auto)
    M = [[_state_match(fin[i], auto[j], rows) for j in range(m)] for i in range(n)]
    D = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            D[i][j] = max(D[i + 1][j], D[i][j + 1], D[i + 1][j + 1] + M[i][j] if M[i][j] else 0)
    pairs, i, j = [], 0, 0
    while i < n and j < m:
        if M[i][j] and D[i][j] == D[i + 1][j + 1] + M[i][j]:
            pairs.append((i, j, M[i][j]))
            i, j = i + 1, j + 1
        elif D[i][j] == D[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs, M


def check_finished(conn, systems: list[dict], diagrams: list[dict]) -> dict:
    """完成形の図ごとに、いちばん近い自動の図と段ごとに比べる。"""
    from .compare import _calc_rows
    fins = [d for d in diagrams if d.get("finished")]
    shown = [s for s in systems if not s.get("hidden")]
    keys = set()
    for d in fins:
        for st in d["spec"].get("states", []):
            keys.update(k for k in st.get("calcs", []) if k)
    for s in shown:
        for st in s["spec"]["states"]:
            keys.update(st["calcs"])
    rows = _calc_rows(conn, sorted(keys))
    name = lambda k: (rows[k].get("display_name") or rows[k].get("name")) if k in rows else k
    out = []
    n_states = n_agree = 0
    for d in fins:
        fstates = [[k for k in st.get("calcs", []) if k] for st in d["spec"].get("states", [])]
        fstates = [s for s in fstates if s]
        flabels = [st.get("label") or " + ".join(name(k) for k in st.get("calcs", []))
                   for st in d["spec"].get("states", []) if [k for k in st.get("calcs", []) if k]]
        fkeys = {k for s in fstates for k in s}
        best = None
        for si, s in enumerate(shown):
            akeys = {k for st in s["spec"]["states"] for k in st["calcs"]}
            ov = len(fkeys & akeys) / max(1, len(fkeys | akeys))
            if ov > 0 and (best is None or ov > best[0]):
                best = (ov, si)
        item = {"diagram_id": d["id"], "title": d["title"], "n_states": len(fstates)}
        n_states += len(fstates)
        if best is None:
            item.update({"verdict": "none", "n_agree": 0, "missing": flabels, "extra": [], "moved": [], "calc_diff": []})
            out.append(item)
            continue
        s = shown[best[1]]
        astates = [st["calcs"] for st in s["spec"]["states"]]
        alabels = [st["label"] for st in s["spec"]["states"]]
        pairs, M = _align(fstates, astates, rows)
        fi = {p[0] for p in pairs}
        aj = {p[1] for p in pairs}
        miss = [i for i in range(len(fstates)) if i not in fi]
        extra = [j for j in range(len(astates)) if j not in aj]
        moved = []
        for i in list(miss):
            j = next((j for j in extra if M[i][j]), None)
            if j is not None:
                moved.append(flabels[i])
                miss.remove(i)
                extra.remove(j)
        calc_diff = []
        for i, j, sc in pairs:
            if sc == 1:
                a = [name(k) for k in fstates[i] if k not in astates[j]]
                b = [name(k) for k in astates[j] if k not in fstates[i]]
                calc_diff.append({"label": flabels[i], "finished": a, "auto": b})
        agree = sum(1 for p in pairs if p[2] == 2)
        n_agree += agree
        ok = not miss and not extra and not moved and not calc_diff
        item.update({
            "verdict": "match" if ok else "diff", "n_agree": agree,
            "system_key": s.get("key"), "system_title": s["title"],
            "missing": [flabels[i] for i in miss], "extra": [alabels[j] for j in extra],
            "moved": moved, "calc_diff": calc_diff,
        })
        out.append(item)
    return {"items": out, "n_finished": len(fins), "n_match": sum(1 for x in out if x["verdict"] == "match"),
            "n_states": n_states, "n_agree": n_agree}
