"""比較（設計書 7.7）：反応エネルギー図・条件チェック・スピン状態の比較。

エネルギー図の各状態は「化学種（計算）の和」。図の定義は索引 DB の diagrams テーブルに保存する
（読み込むフォルダには書かない）。計算は key（フォルダ/名前）で持つので再スキャンしても切れない。
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

from .summary import force_not_converged, force_text, minus

HARTREE = 627.5095          # kcal/mol
R_KCAL = 0.0019872043       # kcal/(mol K)
R_LATM = 0.082057366        # L atm/(mol K)

QTY_COL = {"G": "g", "H": "h", "E": "e_scf"}
QTY_LABEL = {"G": "ΔG", "H": "ΔH", "E": "ΔE"}

SOLVENT_JA = {"benzene": "ベンゼン", "toluene": "トルエン", "thf": "THF", "tetrahydrofuran": "THF",
              "dichloromethane": "ジクロロメタン", "acetonitrile": "アセトニトリル", "water": "水"}


# ---------- 小物 ----------

def _formula_counts(f: str | None) -> Counter:
    c: Counter = Counter()
    for el, n in re.findall(r"([A-Z][a-z]?)(\d*)", f or ""):
        c[el] += int(n) if n else 1
    return c


def _formula_str(c: Counter) -> str:
    keys = sorted(c, key=lambda e: (e != "C", e != "H", e)) if "C" in c else sorted(c)
    return "".join(f"{e}{c[e] if c[e] != 1 else ''}" for e in keys if c[e])


def _norm_basis(bm: str | None) -> str:
    try:
        d = json.loads(bm or "{}")
    except ValueError:
        return ""
    return json.dumps({k: str(v).lower() for k, v in sorted(d.items())}, ensure_ascii=False)


def elem_basis(r) -> dict:
    """元素ごとの基底（小文字）。"*" は組成式の元素に展開する。"""
    try:
        d = json.loads(r["basis_map"] or "{}")
    except ValueError:
        d = {}
    els = list(_formula_counts(r["formula"]))
    out = {}
    for k, v in d.items():
        if k == "*":
            for e in els:
                out.setdefault(e, str(v).lower())
        else:
            out[k] = str(v).lower()
    return {e: b for e, b in out.items() if not els or e in els}


# d 関数を持たない基底（この基底だけの計算では 5D・6D の違いは関係ない）
_NO_D = re.compile(r"(sto-\dg|[346]-[23]1\d?\+{0,2}g)$")


def d_type(r) -> str | None:
    """重原子の d 関数の数え方（5D / 6D）。Gaussian は基底の指定のしかたで既定が変わり、m06l/6-31g(d) は 6D、
    gen・genecp に書いた同じ 6-31G(d) は 5D になる。6D のほうが関数が多く E が低く出るので、混ぜて差をとれない。
    log から分からないときと、d 関数がない計算（水素だけの分子など）は None。"""
    if not r["d_type"]:
        return None
    heavy = {b for e, b in elem_basis(r).items() if e not in ("H", "He")}
    return None if not heavy or all(_NO_D.match(b) for b in heavy) else r["d_type"]


def _same_d(a, b) -> bool:
    da, db = d_type(a), d_type(b)
    return da is None or db is None or da == db


def _cond(r) -> tuple:
    return ((r["method"] or "").lower(), (r["solvent_model"] or "").lower(), (r["solvent"] or "").lower(),
            (r["dispersion"] or "").lower())


def compatible(a, b) -> bool:
    """汎関数・溶媒・分散補正が同じで、共通する元素の基底（d 関数の数え方も）がすべて同じ。"""
    if _cond(a) != _cond(b) or not _same_d(a, b):
        return False
    ea, eb = elem_basis(a), elem_basis(b)
    return all(ea[e] == eb[e] for e in set(ea) & set(eb))


def _pretty_b(b: str) -> str:
    return {"sdd": "SDD", "lanl2dz": "LANL2DZ"}.get(b, b.upper().replace("(D,P)", "(d,p)")
                                                     .replace("(D)", "(d)"))


def elem_ecp(r) -> dict:
    """元素ごとの ECP（小文字、なければ ""）。基底を元素ごとに書いた計算（genecp など）だけ。ほかは ECP が基底に含まれるので空。"""
    try:
        basis, ecp = json.loads(r["basis_map"] or "{}"), json.loads(r["ecp_map"] or "{}")
    except ValueError:
        return {}
    return {} if "*" in basis else {e: str(ecp.get(e, "")).lower() for e in elem_basis(r)}


def _solv_text(r) -> str:
    if not r["solvent_model"]:
        return "気相"
    s = (r["solvent"] or "").lower()
    return f"{r['solvent_model'].upper()}（{SOLVENT_JA.get(s, r['solvent'] or '既定')}）"


def std_state_corr(t: float | None = None, p: float | None = None) -> float:
    """計算の標準状態（圧力 p の気体、指定がなければ 1 atm）→ 1 M（溶液）の補正 RT ln(RT/P)。
    298.15 K・1 atm で 1.89 kcal/mol。24.5 atm（＝1 M）で計算した G なら 0 になる。"""
    t = t or 298.15
    return R_KCAL * t * math.log(R_LATM * t / (p or 1.0))


# これより小さい虚振動（cm⁻¹）は、やわらかい部分（メチル・アリールの回転など）の数値の揺れとして数えない
SMALL_IMAG = 50.0
# TS を探す計算ではない最適化（opt だけで ts の指定がない）では、もう少し大きい虚振動まで揺れとみなす。
# 安定構造に向かって最適化して残った数十 cm⁻¹ の虚振動で、中間体が TS に数えられるのを防ぐ
SMALL_IMAG_OPT = 100.0


def imag_limit(r) -> float:
    """この計算で「数値の揺れ」とみなす虚振動の上限（cm⁻¹）"""
    try:
        jt = json.loads(r["job_types"] or "[]")
    except ValueError:
        jt = []
    return SMALL_IMAG_OPT if "opt" in jt and "ts" not in jt else SMALL_IMAG


def count_imag(conn, rows) -> None:
    """虚振動の本数を、小さいもの（imag_limit 未満）を除いて数え直す（n_imag を置き換え、元の値は n_imag_all に残す）。"""
    imag: dict[int, list[float]] = {}
    try:
        for cid, f in conn.execute("SELECT calc_id, freq FROM frequencies WHERE freq < 0"):
            imag.setdefault(cid, []).append(f)
    except Exception:
        return
    for r in rows:
        r["n_imag_all"] = r["n_imag"]
        r["small_imag"] = []
        fs = imag.get(r["id"])
        if r["n_imag"] and fs:
            lim = imag_limit(r)
            r["small_imag"] = sorted(f for f in fs if abs(f) < lim)
            r["n_imag"] = sum(1 for f in fs if abs(f) >= lim)


def _calc_rows(conn, keys) -> dict:
    if not keys:
        return {}
    q = ",".join("?" * len(keys))
    rows = {r["key"]: dict(r) for r in conn.execute(f"SELECT * FROM calculations WHERE key IN ({q})", list(keys))}
    count_imag(conn, list(rows.values()))
    return rows


def struct_gap(a, b) -> tuple[int, float] | None:
    """2 つの構造（_atoms の形）の違い：（片方だけにある重原子どうしの結合の数、重原子どうしの距離の違い Å）。
    原子の並びがそろわず比べられなければ None。"""
    from .autodiagram import _reactive_pairs, _struct_dist
    d = _struct_dist(a, b)
    return None if d is None else (len(_reactive_pairs([a, b])), d)


# 同じ分子を計算し直したとみなす、構造の違いの幅（Å）。続きの計算でも 0.2 ほど動くことがあり、形の違う異性体は 0.8 以上違う
REDO_GAP = 0.3


def rank(r) -> tuple:
    """同じ分子の計算が並んでいるときの優先順（小さいほうを使う）：正常終了したもの、その中で新しいもの"""
    return r["status"] != "normal", -(r["sort_time"] or 0)


def closest(r, cands, atoms: dict) -> tuple | None:
    """cands のうち、r と構造がいちばん近い計算と、つながり方が違う結合の数。計算し直し（続きの計算など）が並んでいれば、
    その中で rank のいちばんよいものにする。原子の並びがそろわず、どれとも比べられなければ None。atoms は {key: 構造}。"""
    gaps = [(g, x) for x in cands if (g := struct_gap(atoms[r["key"]], atoms[x["key"]])) is not None]
    if not gaps:
        return None
    n, d = min(g for g, _ in gaps)
    return min((x for g, x in gaps if g[0] == n and g[1] <= d + REDO_GAP), key=rank), n


def same_structure(r, cands):
    """cands（同じ組成の計算）のうち、r と同じ化学種のもの。反応の中間体どうしのように、組成が同じでも結合のつながり方や
    虚振動の本数（TS かどうか）が違えば別の化学種。原子の並びが違って比べられないときは、候補が 1 つなら（低分子など）それを返す。"""
    from .autodiagram import _atoms
    atoms = {x["key"]: _atoms(x) for x in [r, *cands]}
    if closest(r, cands, atoms) is None:
        return cands[0] if len(cands) == 1 else None
    best = closest(r, [x for x in cands if x["n_imag"] == r["n_imag"]], atoms)
    return best[0] if best and best[1] == 0 else None


# ---------- 図の保存 ----------

def ensure_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS diagrams (id INTEGER PRIMARY KEY, title TEXT, spec TEXT, "
                 "created_at REAL, updated_at REAL)")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(diagrams)")}
    # 完成形として保存した図：finished=1、保存したときの値（snapshot）と日時（saved_at）を残す
    if "finished" not in cols:
        conn.execute("ALTER TABLE diagrams ADD COLUMN finished INTEGER DEFAULT 0")
    if "snapshot" not in cols:
        conn.execute("ALTER TABLE diagrams ADD COLUMN snapshot TEXT")
    if "saved_at" not in cols:
        conn.execute("ALTER TABLE diagrams ADD COLUMN saved_at REAL")


def _diagram_dict(r) -> dict:
    return {"id": r["id"], "title": r["title"], "spec": json.loads(r["spec"]),
            "finished": bool(r["finished"]), "saved_at": r["saved_at"],
            "snapshot": json.loads(r["snapshot"]) if r["snapshot"] else None}


def list_diagrams(conn) -> list[dict]:
    ensure_table(conn)
    seed_presets(conn)
    return [_diagram_dict(r) for r in conn.execute("SELECT * FROM diagrams ORDER BY id")]


def snapshot_of(conn, spec: dict) -> dict:
    """完成形として保存するときの値。あとで計算が増えたり再計算されたりしたとき、どこが変わったかを示すのに使う。"""
    res = compute(conn, spec)
    return {"qty": res["qty"], "std1M": res["std1M"],
            "states": [{"label": s["label"], "rel": s["rel"],
                        "items": [{"key": it.get("key"), "value": it.get("value")} for it in s.get("items", [])]}
                       for s in res["states"]]}


def save_diagram(conn, did: int | None, title: str, spec: dict, finished: bool | None = None) -> int:
    """図を保存する。finished=True で完成形として保存（そのときの値を記録）、False で完成形から外す、
    None なら完成形かどうかは変えない（作業中の自動保存）。"""
    ensure_table(conn)
    now = time.time()
    s = json.dumps(spec, ensure_ascii=False)
    if did and not conn.execute("UPDATE diagrams SET title=?, spec=?, updated_at=? WHERE id=?", (title, s, now, did)).rowcount:
        did = None  # ほかの画面で消された図。作り直して、書いた内容をなくさない
    if not did:
        did = conn.execute("INSERT INTO diagrams(title, spec, created_at, updated_at) VALUES (?,?,?,?)",
                           (title, s, now, now)).lastrowid
    if finished is True:
        snap = json.dumps(snapshot_of(conn, spec), ensure_ascii=False)
        conn.execute("UPDATE diagrams SET finished=1, snapshot=?, saved_at=? WHERE id=?", (snap, now, did))
    elif finished is False:
        conn.execute("UPDATE diagrams SET finished=0, snapshot=NULL, saved_at=NULL WHERE id=?", (did,))
    conn.commit()
    return did


def get_diagram(conn, did: int) -> dict | None:
    ensure_table(conn)
    r = conn.execute("SELECT * FROM diagrams WHERE id=?", (did,)).fetchone()
    return _diagram_dict(r) if r else None


def delete_diagram(conn, did: int):
    ensure_table(conn)
    conn.execute("DELETE FROM diagrams WHERE id=?", (did,))
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('diagram_presets_seeded', '1')")
    conn.commit()


# ---------- 化学種の自動選択 ----------

def pick_species(conn, name_hint: str | None = None, formula: str | None = None, charge: int = 0,
                 mult: int = 1, like: sqlite3.Row | None = None, need: str = "g"):
    """同じ化学種（組成・電荷・多重度）に計算が複数あれば、like と条件がそろうものを選ぶ。
    返り値 (row, reason)。"""
    rows = list(conn.execute(
        f"SELECT * FROM calculations WHERE formula=? AND charge=? AND multiplicity=? AND status='normal' "
        f"AND {need} IS NOT NULL ORDER BY key", (formula, charge, mult)))
    if name_hint:
        named = [r for r in rows if r["name"] == name_hint]
        if named:
            rows = named + [r for r in rows if r["name"] != name_hint]
    if not rows:
        return None, ""
    if like is None:
        return rows[0], ""
    same = [r for r in rows if compatible(r, like)]
    best = same[0] if same else rows[0]
    others = [r for r in rows if r["key"] != best["key"]]
    reason = ""
    if others and same:
        o = others[0]
        reason = (f"{o['name']}（{o['main_basis']}）もあるが、条件がそろう {best['name']}（{best['main_basis']}）を自動で選択")
    return best, reason


PRESETS_FILE = Path(__file__).with_name("presets_local.json")


def load_presets() -> list[dict]:
    """手元だけの「既知のエネルギー図」（presets_local.json、公開リポジトリには入れない）。
    形式：[{"title", "ref": 基準の計算名, "states": [{"label", "calcs": [計算名 または "@組成式"]}]}]"""
    try:
        return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def seed_presets(conn):
    """手元にある計算から、既知の反応エネルギー図を一度だけ作る（ユーザーが消したら作り直さない）。"""
    if conn.execute("SELECT value FROM settings WHERE key='diagram_presets_seeded'").fetchone():
        return
    if not conn.execute("SELECT 1 FROM calculations LIMIT 1").fetchone():
        return
    presets = load_presets()
    if not presets:
        # 手元の定義がなければ、自動で見つけた反応のうち全部の状態がそろっているものを図にする
        from .autodiagram import find_systems
        for sysd in find_systems(conn):
            if sysd["complete"]:
                save_diagram(conn, None, sysd["title"], sysd["spec"])
    for p in presets:
        ref = conn.execute("SELECT * FROM calculations WHERE name=? AND status='normal' AND g IS NOT NULL ORDER BY key",
                           (p["ref"],)).fetchone()
        if not ref:
            continue
        states, notes, ok = [], [], True
        for st_ in p["states"]:
            label, items = st_["label"], st_["calcs"]
            keys = []
            for it in items:
                if it.startswith("@"):
                    r, why = pick_species(conn, formula=it[1:], like=ref)
                    if why and why not in notes:
                        notes.append(why)
                else:
                    r = conn.execute("SELECT * FROM calculations WHERE name=? AND status='normal' AND g IS NOT NULL "
                                     "ORDER BY is_representative DESC, sort_time DESC", (it,)).fetchone()
                if not r:
                    ok = False
                    break
                keys.append(r["key"])
            if not ok:
                break
            states.append({"label": label, "calcs": keys})
        if ok:
            save_diagram(conn, None, p["title"], {"states": states, "qty": "G", "std1M": True, "notes": notes})
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('diagram_presets_seeded', '1')")
    conn.commit()


# ---------- 計算 ----------

def _state_structures(s: dict, rows: dict) -> list:
    """図に載せる構造（状態の化学種を計算の並び順で全部）。state["hide"] にある計算は載せない。
    同じ計算が 2 つ以上あれば 1 つだけ載せ、n に数を入れる。
    古い定義の state["struct"]：""＝載せない、計算のキー＝その計算だけ。"""
    want = s.get("struct")
    if want == "":
        return []
    hide = set(s.get("hide") or [])
    out = []
    calcs = s.get("calcs", [])
    for k in dict.fromkeys(calcs):
        r = rows.get(k)
        if r is None or not r["structure_json"] or k in hide or (want and k != want):
            continue
        try:
            atoms = [a for a in json.loads(r["structure_json"]) if a.get("el") not in ("Bq", "X")]
        except Exception:
            continue
        out.append({"key": k, "n": calcs.count(k), "name": r["display_name"], "source": r["structure_source"],
                    "atoms": [[a["el"], round(a["x"], 4), round(a["y"], 4), round(a["z"], 4)] for a in atoms]})
    return out


def compute(conn, spec: dict) -> dict:
    qty = spec.get("qty", "G")
    col = QTY_COL.get(qty, "g")
    std1m = bool(spec.get("std1M", True)) and qty == "G"
    states = spec.get("states", [])
    keys = {k for s in states for k in s.get("calcs", [])}
    rows = _calc_rows(conn, keys)
    tp = Counter((r["temperature"], r["pressure"]) for k in keys if (r := rows.get(k)) is not None and r["temperature"])
    T, P = tp.most_common(1)[0][0] if tp else (298.15, None)  # 画面に出す代表の温度と補正。計算には 1 つずつの値を使う
    corr = std_state_corr(T, P)

    out_states, to_1ms = [], []
    for s in states:
        items, total, missing, to_1m = [], 0.0, [], 0.0
        for k in s.get("calcs", []):
            r = rows.get(k)
            if r is None:
                missing.append(f"{k}（索引にない）")
                items.append({"key": k, "name": k.split("/")[-1], "missing": True})
                continue
            v = r[col]
            if v is None:
                missing.append(f"{r['name']} に {qty} がない")
            else:
                total += v
                to_1m += std_state_corr(r["temperature"], r["pressure"])
            items.append({"key": k, "id": r["id"], "name": r["display_name"], "value": v, "status": r["status"],
                          "n_imag": r["n_imag"], "lowest_freq": r["lowest_freq"], "formula": r["formula"]})
        is_ts = any(r["n_imag"] == 1 for k in s.get("calcs", []) if (r := rows.get(k)) is not None)
        out_states.append({"label": s.get("label", ""), "items": items, "sum": None if missing or not items else total,
                           "missing": missing, "n_species": len(items), "is_ts": is_ts,
                           "structures": _state_structures(s, rows)})
        to_1ms.append(to_1m)

    ref = out_states[0] if out_states else None
    for s, to_1m in zip(out_states, to_1ms):
        if ref is None or s["sum"] is None or ref["sum"] is None:
            s["rel"] = None
            continue
        d = (s["sum"] - ref["sum"]) * HARTREE
        if std1m:
            d += to_1m - to_1ms[0]
        s["rel"] = d

    return {"qty": qty, "label": QTY_LABEL[qty], "std1M": std1m, "T": T, "corr": corr if std1m else 0.0,
            "states": out_states, "checks": checks(conn, out_states, rows, qty, spec.get("notes", []))}


def checks(conn, states, rows: dict, qty: str, notes: list[str]) -> list[dict]:
    used = [r for r in rows.values()]
    res = []
    if not used:
        return res

    def add(ok: bool, label: str, detail: str):
        res.append({"ok": ok, "label": label, "detail": detail})

    def uniq(f):
        return sorted({f(r) for r in used})

    meth = uniq(lambda r: (r["method"] or "?").upper())
    add(len(meth) == 1, "汎関数", "全計算 " + meth[0] if len(meth) == 1 else "混在：" + "、".join(meth))

    per_el: dict = {}
    for r in used:
        for e, b in elem_basis(r).items():
            per_el.setdefault(e, Counter())[b] += 1
    mixed = {e: c for e, c in per_el.items() if len(c) > 1}
    unknown = sorted({r["display_name"] for r in used if r["formula"] and not elem_basis(r)})
    ecps: dict = {}
    for r in used:
        for e, b in elem_ecp(r).items():
            ecps.setdefault(e, {}).setdefault(b, r["display_name"])
    ecp_mixed = {e: d for e, d in ecps.items() if len(d) > 1}
    if not mixed and ecp_mixed:
        add(False, "基底", "ECP がそろっていない：" + "、".join(
            f"{e} は " + "、".join(f"{_pretty_b(b) if b else 'ECP なし'}（{n} など）" for b, n in d.items()) for e, d in ecp_mixed.items()))
    elif not mixed and unknown:
        add(False, "基底", "基底が分からない計算がある（genecp の中身は .com にしか書いていない）：" + "、".join(unknown))
    elif not mixed:
        by_b: dict = {}
        for e, c in per_el.items():
            by_b.setdefault(next(iter(c)), []).append(e)
        txt = "、".join(f"{','.join(sorted(es, key=lambda x: (x != 'C', x != 'H', x)))} = {_pretty_b(b)}"
                       for b, es in sorted(by_b.items(), key=lambda kv: -len(kv[1])))
        add(True, "基底", "元素ごとにそろっている（" + txt + "）")
    else:
        odd = []
        for e, c in mixed.items():
            major = c.most_common(1)[0][0]
            for r in used:
                b = elem_basis(r).get(e)
                if b and b != major:
                    odd.append(f"{r['display_name']}（{e} = {_pretty_b(b)}、ほかは {_pretty_b(major)}）")
        add(False, "基底", "そろっていない：" + "、".join(sorted(set(odd))))

    by_d: dict = {}
    for r in used:
        if d_type(r):
            by_d.setdefault(d_type(r), set()).add(r["key"])
    if len(by_d) > 1:
        # 6D の計算がどの状態にも同じ数だけあれば、差をとると消える
        per_state = {tuple(sorted(it["key"] for it in s["items"] if it["key"] in by_d["6D"])) for s in states}
        many = d_type(max((r for r in used if d_type(r)), key=lambda r: r["n_atoms"] or 0))  # いちばん大きい化学種に合わせる
        few = next(d for d in by_d if d != many)
        name = lambda d: "、".join(sorted(rows[k]["display_name"] for k in by_d[d]))
        add(len(per_state) == 1, "d 関数の数", f"基底の名前は同じでも、{name(few)} は {few}、ほかは {many}。"
            + ("どの状態にも同じだけ入っているので、差には影響しない" if len(per_state) == 1 else
               "6D のほうが関数が多く E が低く出るので、差に数 kcal/mol のずれが入ることがある。"
               f"{few} の計算を、route に {many} 7F を足して計算し直すとそろう"))
    d_mixed = len(by_d) > 1

    sol = uniq(_solv_text)
    disp = uniq(lambda r: r["dispersion"] or "なし")
    add(len(sol) == 1 and len(disp) == 1, "溶媒・分散補正",
        ("・".join(sol) + "・" + "・".join(disp) + " で統一") if len(sol) == 1 and len(disp) == 1
        else "混在：溶媒 " + "、".join(sol) + " ／ 分散 " + "、".join(disp))

    if qty in ("G", "H"):
        nofreq = sorted({r["display_name"] for r in used if r["g"] is None})
        add(not nofreq, "振動計算", "全計算に freq あり（G・H を使える）" if not nofreq
            else "freq がない：" + "、".join(nofreq))
    else:
        add(True, "振動計算", "ΔE（電子エネルギー）なので freq は不要")

    bad_imag, ts_imag, nofreq, not_ts = [], [], [], []
    for s in states:
        for it in s["items"]:
            r = rows.get(it["key"])
            if r is None:
                continue
            n = r["n_imag"]
            if n is None:
                nofreq.append(r["display_name"])
            elif n == 1:
                (not_ts if imag_limit(r) == SMALL_IMAG_OPT else ts_imag).append(
                    f"{r['display_name']}（{minus(r['lowest_freq'], 0)} cm⁻¹）" if r["lowest_freq"] else r["display_name"])
            elif n > 1:
                bad_imag.append(f"{r['display_name']}（{n} 本）")
    small = sorted({f"{r['display_name']}（{', '.join(minus(f, 0) for f in r['small_imag'])} cm⁻¹）"
                    for s in states for it in s["items"] if (r := rows.get(it["key"])) is not None and r.get("small_imag")})
    if small:
        add(True, "小さい虚振動", f"{SMALL_IMAG:.0f} cm⁻¹ 未満（TS を探す計算でない最適化では {SMALL_IMAG_OPT:.0f} cm⁻¹ 未満）は数えていない：" + "、".join(small))
    if bad_imag or not_ts:
        add(False, "虚振動", "。".join(
            (["2 本以上ある：" + "、".join(sorted(set(bad_imag)))] if bad_imag else [])
            + (["TS を探す計算ではない最適化なのに 1 本ある（安定構造なら構造の見直しが要る）：" + "、".join(sorted(set(not_ts)))] if not_ts else [])))
    elif nofreq and qty != "E":
        add(False, "虚振動", "freq がないので未確認：" + "、".join(sorted(set(nofreq))))
    else:
        add(True, "虚振動", "安定構造はすべて 0" + (f"、TS は 1 本（{'、'.join(sorted(set(ts_imag)))}）" if ts_imag else ""))

    sums = []
    for s in states:
        c: Counter = Counter()
        for it in s["items"]:
            r = rows.get(it["key"])
            if r is not None:
                c += _formula_counts(r["formula"])
        sums.append(c)
    if sums:
        odd = [states[i]["label"] + "：" + _formula_str(c) for i, c in enumerate(sums) if c != sums[0]]
        add(not odd, "原子数", "各状態の組成式の合計が一致（" + _formula_str(sums[0]) + "）" if not odd
            else "基準（" + _formula_str(sums[0]) + "）と違う：" + "、".join(odd))
        ch = [sum((rows[it["key"]]["charge"] or 0) for it in s["items"] if it["key"] in rows) for s in states]
        if len(set(ch)) > 1:
            add(False, "電荷", "状態ごとに電荷の合計が違う")

    tp = sorted({(r["temperature"], r["pressure"] or 0) for r in used if r["temperature"] is not None})
    if qty in ("G", "H"):
        txt = [f"{t:g} K" + (f"・{p:g} atm" if p else "") for t, p in tp]
        add(len(tp) <= 1, "温度・圧力", (txt[0] + " で統一" if txt else "—") if len(tp) <= 1 else "混在：" + "、".join(txt))

    notnormal = sorted({r["display_name"] for r in used if r["status"] != "normal"})
    if notnormal:
        add(False, "終了状態", "正常終了していない：" + "、".join(notnormal))

    # 同じ化学種で条件がそろう別の計算があれば知らせる
    if mixed or len(meth) > 1 or d_mixed:
        major_row = max(used, key=lambda r: sum(compatible(x, r) for x in used))
        for r in used:
            if not compatible(r, major_row):
                alts = [dict(x) for x in conn.execute(
                    f"SELECT * FROM calculations WHERE formula=? AND charge=? AND multiplicity=? AND status='normal' AND {QTY_COL[qty]} IS NOT NULL ORDER BY key",
                    (r["formula"], r["charge"] or 0, r["multiplicity"] or 1)) if compatible(x, major_row)]
                count_imag(conn, alts)
                alt = same_structure(r, alts)
                if alt is not None:
                    add(False, "化学種の選び方", f"{r['display_name']} の代わりに {alt['display_name']} を使うと条件がそろう")

    for r in used:
        try:
            jt = json.loads(r["job_types"] or "[]")
        except ValueError:
            jt = []
        fc = (json.loads(r["detail_json"] or "{}") or {}).get("freq_conv")
        if force_not_converged(fc):
            add(False, "構造の収束", f"{r['display_name']} は、振動計算で求め直した力が収束の基準に届いていない（{force_text(fc)}）")
        elif jt == ["freq"]:
            for p in conn.execute("SELECT p.display_name, p.status FROM edges e JOIN calculations p ON p.id=e.parent_id "
                                  "WHERE e.child_id=?", (r["id"],)):
                if p["status"] != "normal":
                    add(bool(fc), "構造の確認", f"{r['display_name']} は {p['display_name']} の構造で freq を計算。"
                        f"{p['display_name']} の正常終了した log は手元にない。" +
                        ("振動計算で求め直した力は収束の基準を満たしている" if fc else "振動計算の収束の表もないので、最適化の収束は未確認"))
                    break

    for n in notes:
        res.append({"ok": None, "label": "化学種の自動選択", "detail": n})
    return res


# ---------- スピン状態 ----------

def _point(r) -> str:
    """計算が表す点の種類：TS、スキャンの途中、安定構造"""
    jt = json.loads(r["job_types"] or "[]")
    if "scan" in jt:
        return "scan"
    return "ts" if "ts" in jt or ("opt" not in jt and (r["lowest_freq"] or 0) < -SMALL_IMAG) else "min"


def _spin_partners(los: list, his: list) -> list[tuple]:
    """高スピンの計算と、それに構造がいちばん近い低スピンの計算の組（低スピン、高スピン、つながり方が違うか）。
    同じ組成でも異性体（反応の中間体など）や TS は別のものなので、構造で相手を決める。よい順に取り、相手がまだ組になって
    いないものだけを残す（同じ分子の計算し直しは 1 組になる）。"""
    from .autodiagram import _atoms
    atoms = {r["key"]: _atoms(r) for r in los + his}
    out, used = [], set()
    for hi in sorted(his, key=rank):
        same = [r for r in los if _point(r) == _point(hi)] or los
        lo, n = closest(hi, same, atoms) or (min(same, key=rank), 0)
        if lo["key"] not in used:
            used.add(lo["key"])
            out.append((lo, hi, n > 0))
    return out


def spin_pairs(conn) -> list[dict]:
    """同じ組成・電荷・条件で一重項と三重項（など）がそろっているものを並べ、E(高スピン) − E(低スピン) を出す。"""
    rows = [r for r in conn.execute("SELECT * FROM calculations WHERE e_scf IS NOT NULL AND formula IS NOT NULL ORDER BY key")]
    buckets: dict = {}
    for r in rows:
        buckets.setdefault((r["formula"], r["charge"], _cond(r), _norm_basis(r["basis_map"]), d_type(r)), {}).setdefault(r["multiplicity"], []).append(r)
    out = []
    for (formula, charge, *_), by_m in buckets.items():
        ms = sorted(m for m in by_m if m)
        if len(ms) < 2:
            continue

        for lo, hi, differs in _spin_partners(by_m[ms[0]], by_m[ms[1]]):
            g = conn.execute("SELECT name FROM groups WHERE id=?", (lo["group_id"],)).fetchone()
            out.append({
                "group": g["name"] if g else formula, "formula": formula, "charge": charge,
                "method": lo["method"], "basis": lo["main_basis"],
                "low": {"id": lo["id"], "name": lo["display_name"], "mult": ms[0], "status": lo["status"],
                        "s2": lo["s2_before"], "s2_after": lo["s2_after"]},
                "high": {"id": hi["id"], "name": hi["display_name"], "mult": ms[1], "status": hi["status"],
                         "s2": hi["s2_before"], "s2_after": hi["s2_after"]},
                "delta": (hi["e_scf"] - lo["e_scf"]) * HARTREE,
                # 両方に G があり、温度・圧力も同じなら ΔG も出す
                "delta_g": (hi["g"] - lo["g"]) * HARTREE if lo["g"] is not None and hi["g"] is not None
                           and (lo["temperature"], lo["pressure"]) == (hi["temperature"], hi["pressure"]) else None,
                "provisional": lo["status"] != "normal" or hi["status"] != "normal",
                "differs": differs,  # 結合のつながり方が違う（別の異性体かもしれない）
            })
    out.sort(key=lambda x: (x["provisional"], x["group"]))
    return out


def calc_choices(conn) -> list[dict]:
    """エネルギー図に足せる計算（E が取れているもの）。"""
    return [{"key": r["key"], "id": r["id"], "name": r["display_name"], "formula": r["formula"], "charge": r["charge"],
             "mult": r["multiplicity"], "status": r["status"], "has_g": r["g"] is not None,
             "basis": r["main_basis"], "group": r["gname"]}
            for r in conn.execute("SELECT c.*, g.name AS gname FROM calculations c LEFT JOIN groups g ON g.id=c.group_id "
                                  "WHERE c.e_scf IS NOT NULL ORDER BY g.name, c.display_name")]
