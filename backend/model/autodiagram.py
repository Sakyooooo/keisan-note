"""エネルギー図の自動作成と「足りない計算」の洗い出し。

考え方
1. 計算条件（汎関数・主基底・溶媒・分散補正）ごとに、構造の計算（opt / freq / ts / scan）を集める。
2. 組成式と電荷が同じものを1つの「化学種の枠」にまとめる（前駆錯体・TS・生成物は同じ枠）。
3. 枠を最大 3 つ足した組み合わせのうち、原子と電荷の合計が同じになるものを1つの反応系とみなす。
   例：出発錯体＋基質 ＝ 配位子が外れた錯体＋配位子＋基質 ＝（前駆錯体／TS／生成物）＋配位子
4. 各状態について、使える計算（正常終了・freq あり）があれば図にし、なければ何が足りないかを書く。
"""
from __future__ import annotations

import copy
import itertools
import json
import re
from collections import Counter

from .compare import _formula_counts, _formula_str, _solv_text, count_imag

STATUS_MISSING = {
    "no_log": "log 未取得（SQUID から取ってくる）",
    "incomplete": "終了行なし（計算中か時間切れ。続きの計算が要る）",
    "error": "エラー終了（計算し直しが要る）",
    "not_run": "まだ計算していない（.com だけ）",
    "fchk_only": "log がない（fchk だけ）",
}
BEFORE_WORDS = re.compile(r"pre|react|start|complex|int(?!er)|adduct", re.I)
AFTER_WORDS = re.compile(r"prod|after|final|cyclo|ring|insert", re.I)
MAX_SPECIES = 3
# 構造の違いがこれ（Å）より小さい安定構造・TS は同じもの（再計算）とみなし、新しい方だけ使う
SAME_STRUCT = 0.15
# 反応の順に並べるときに比べる原子間距離の上限（Å）。結合とその少し外側だけを見る
CHAIN_CUTOFF = 3.0


def _jt(r) -> list[str]:
    try:
        return json.loads(r["job_types"] or "[]")
    except ValueError:
        return []


def _is_structure(r) -> bool:
    j = _jt(r)
    return any(x in j for x in ("opt", "freq", "ts", "scan"))


def _cls_key(r) -> tuple:
    return ((r["method"] or "").lower(), (r["main_basis"] or "").lower(), (r["solvent_model"] or "").lower(),
            (r["solvent"] or "").lower(), (r["dispersion"] or "").lower())


def _usable(r) -> bool:
    return r["status"] == "normal" and r["g"] is not None and r["n_imag"] is not None and r["n_imag"] <= 1


def _problem(r) -> str:
    if r["status"] in STATUS_MISSING:
        return STATUS_MISSING[r["status"]]
    if "scan" in _jt(r) and r["g"] is None:
        return "スキャンだけ（最適化と freq がまだ）"
    if r["g"] is None:
        return "正常終了だが freq がない（G が出ない）"
    if r["n_imag"] and r["n_imag"] > 1:
        return f"虚振動が {r['n_imag']} 本（構造の見直しが要る）"
    return ""


def _rank(r) -> tuple:
    order = {"normal": 0, "incomplete": 1, "no_log": 2, "fchk_only": 3, "error": 4, "not_run": 5}
    return (order.get(r["status"], 9), r["g"] is None, "scan" in _jt(r), -(r["sort_time"] or 0))


def _pretty_cls(r) -> str:
    from ..parsers.route import pretty_method
    disp = f"、{r['dispersion']}" if r["dispersion"] else ""
    return f"{pretty_method(r['method'])}/{r['main_basis']}、{_solv_text(r)}{disp}"


class Slot:
    """組成式＋電荷が同じ計算の集まり（同じ条件の中で）。"""

    def __init__(self, formula: str, charge: int):
        self.formula, self.charge = formula, charge
        self.counts = _formula_counts(formula)
        self.calcs: list = []

    @property
    def size(self) -> int:
        return sum(self.counts.values())

    @property
    def metal(self) -> bool:
        return any(el in _METALS for el in self.counts)

    def usable(self):
        return [r for r in self.calcs if _usable(r)]

    def ts(self):
        return [r for r in self.usable() if r["n_imag"] == 1]

    def stable(self):
        """安定構造の候補。同じ構造の opt と freq が両方あれば freq（G がある方）を1つだけ。"""
        out = [r for r in self.usable() if r["n_imag"] == 0]
        return out

    def best(self):
        return sorted(self.calcs, key=_rank)[0] if self.calcs else None



def _atoms(r):
    try:
        a = json.loads(r["structure_json"] or "[]")
    except (ValueError, TypeError, IndexError, KeyError):
        return None
    a = [x for x in a if x.get("el") not in ("Bq", "X")]
    return a or None


def _struct_dist(a, b, cutoff: float = 6.0) -> float | None:
    """2つの構造の違い（原子間距離行列の差の二乗平均平方根、Å）。原子の並びがそろわなければ None。
    cutoff より近い原子の組だけを見る。小さくすると結合のつながり方の変化を見て、
    アリール基の回転のような遠くの配座の違いに引っぱられにくい。"""
    if a is None or b is None or len(a) != len(b) or any(x["el"] != y["el"] for x, y in zip(a, b)):
        return None
    heavy = [i for i, x in enumerate(a) if x["el"] != "H"] or list(range(len(a)))
    pa = [(a[i]["x"], a[i]["y"], a[i]["z"]) for i in heavy]
    pb = [(b[i]["x"], b[i]["y"], b[i]["z"]) for i in heavy]
    tot, n = 0.0, 0
    for i in range(len(pa)):
        for j in range(i + 1, len(pa)):
            da = sum((pa[i][k] - pa[j][k]) ** 2 for k in range(3)) ** 0.5
            db = sum((pb[i][k] - pb[j][k]) ** 2 for k in range(3)) ** 0.5
            if min(da, db) < cutoff:
                tot += (da - db) ** 2
                n += 1
    return (tot / n) ** 0.5 if n else None


# 共有結合半径（Å）。結合しているかどうかの判定に使う（frontend の geom.ts と同じ値・同じ基準）
_RCOV = {
    "H": 0.31, "B": 0.84, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57, "Si": 1.11, "P": 1.07, "S": 1.05, "Cl": 1.02,
    "Br": 1.2, "I": 1.39, "Li": 1.28, "Na": 1.66, "K": 2.03, "Mg": 1.41, "Al": 1.21, "Sn": 1.39, "Se": 1.2,
    "Ti": 1.6, "V": 1.53, "Cr": 1.39, "Mn": 1.39, "Fe": 1.32, "Co": 1.26, "Ni": 1.24, "Cu": 1.32, "Zn": 1.22,
    "Zr": 1.75, "Nb": 1.64, "Mo": 1.54, "Ru": 1.46, "Rh": 1.42, "Pd": 1.39, "Ag": 1.45,
    "Hf": 1.75, "Ta": 1.7, "W": 1.62, "Re": 1.51, "Os": 1.44, "Ir": 1.41, "Pt": 1.36, "Au": 1.36,
}
_METALS = {"Li", "Na", "K", "Mg", "Al", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Zr", "Nb", "Mo", "Ru",
           "Rh", "Pd", "Ag", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Sn"}


def _bond_limit(ei: str, ej: str) -> float:
    s = _RCOV.get(ei, 1.5) + _RCOV.get(ej, 1.5)
    return s * (1.15 if ei in _METALS or ej in _METALS else 1.2)


def _pdist(a, i, j) -> float:
    return ((a[i]["x"] - a[j]["x"]) ** 2 + (a[i]["y"] - a[j]["y"]) ** 2 + (a[i]["z"] - a[j]["z"]) ** 2) ** 0.5


def _reactive_pairs(structs) -> list[tuple[int, int]]:
    """どれかの構造で結合していて、別のどれかの構造では結合していない重原子の組（＝反応で作られる・切れる結合）。
    アリール基やメチル基の回転では結合のつながりは変わらないので、ここには入らない。"""
    a0 = structs[0]
    heavy = [i for i, x in enumerate(a0) if x["el"] != "H"]
    pairs = []
    for ii, i in enumerate(heavy):
        for j in heavy[ii + 1:]:
            lim = _bond_limit(a0[i]["el"], a0[j]["el"])
            ds = [_pdist(a, i, j) for a in structs]
            if min(ds) < lim <= max(ds):
                pairs.append((i, j))
    return pairs


def _mapped_structs(rows):
    """構造を 1 つ目の計算の原子の並びにそろえたもの。原子の番号の並びが違う計算（構造を組み替えて作った異性体など）
    も、重ね合わせて対応がつけば比べられる。1 つでも対応がつかなければ None。"""
    from .atommap import map_atoms, remap
    ref = _atoms(rows[0])
    if ref is None:
        return None
    out = [ref]
    for r in rows[1:]:
        a = _atoms(r)
        perm = map_atoms(ref, a)
        if perm is None:
            return None
        out.append(a if perm == list(range(len(a))) else remap(a, perm))
    return out


def _rx_dist(a, b, pairs) -> float:
    """反応で変わる結合の長さだけを比べた違い（Å、二乗平均平方根）"""
    return (sum((_pdist(a, i, j) - _pdist(b, i, j)) ** 2 for i, j in pairs) / len(pairs)) ** 0.5


def _path_order(start, rest, kinds, proxy=None) -> tuple[list, bool] | None:
    """反応で変わる結合の長さの変化がいちばん少なくなる並び（前駆錯体から始め、TS どうしは隣り合わない）を
    全部の並べ方から選ぶ。構造が比べられない、または候補が多すぎるときは None。
    TS が安定構造のあいだに収まらないほど多いとき（同じ段の TS の別の形など）は、どの安定構造からもいちばん
    遠い TS から外す（外した TS は図に載らず、段の「使う計算」の候補に残る）。
    proxy：「この計算を使う」で置き換えた計算は、置き換えられた計算の構造で並び順を決める（同じ段に入る）。"""
    rows = [start] + rest
    if len(rest) > 7:
        return None
    proxy = proxy or {}
    structs = _mapped_structs([proxy.get(r["key"], r) for r in rows])
    if structs is None:
        return None
    n = len(rows)
    kind = [kinds.get(id(r), "") for r in rows]
    live = list(range(n))
    while True:
        # 反応で変わる結合は、図に載せる構造だけで決め直す（外した TS の結合に引っぱられない）
        pairs = _reactive_pairs([structs[k] for k in live])
        if not pairs:
            return None
        D = {(i, j): _rx_dist(structs[i], structs[j], pairs) for i in live for j in live}
        n_ts = sum(1 for k in live if kind[k] == "ts")
        n_min = len(live) - n_ts
        if n_ts <= max(1, n_min - 1) or n_min < 2:
            break  # 安定構造が 1 つ以下（スクリーニングなど）は外さない
        mins = [k for k in live if kind[k] != "ts"]
        far = max((k for k in live if kind[k] == "ts" and rows[k]["key"] not in proxy),
                  key=lambda k: min(D[k, m] for m in mins), default=None)
        if far is None:
            break
        live.remove(far)
    best = None
    for perm in itertools.permutations(live[1:]):
        seq = (0,) + perm
        if any(kind[x] == "ts" and kind[y] == "ts" for x, y in zip(seq, seq[1:])):
            continue
        if kind[seq[-1]] == "ts" and any(kind[k] != "ts" for k in perm):
            continue  # 最後は安定構造で終わる（安定構造が残っているなら）
        cost = sum(D[x, y] for x, y in zip(seq, seq[1:]))
        if best is None or cost < best[0] - 1e-9:
            best = (cost, seq)
    if best is None:
        return None
    return [rows[k] for k in best[1]], True


def _chain_order(start, rest):
    """start から、構造がいちばん近いものを順にたどって並べる（前駆錯体→TS→生成物→次のTS→…）。
    構造が比べられないものは、元の順のまま最後に付ける。"""
    atoms = {id(r): _atoms(r) for r in [start] + rest}
    order, left = [start], list(rest)
    while left:
        cur = atoms[id(order[-1])]
        best = None
        for r in left:
            d = _struct_dist(cur, atoms[id(r)], CHAIN_CUTOFF)
            if d is not None and (best is None or d < best[0]):
                best = (d, r)
        if best is None:
            break
        order.append(best[1])
        left.remove(best[1])
    return order + left, not left


def _dedupe(rs, prefer=frozenset()):
    """同じ構造の計算し直し（X と X2 など）は新しい方だけ残す。「この計算を使う」と指定した計算があればそれを残す。"""
    keep = []
    for r in sorted(rs, key=lambda r: (r["key"] not in prefer, -(r["sort_time"] or 0))):
        a = _atoms(r)
        if any((d := _struct_dist(a, _atoms(k))) is not None and d < SAME_STRUCT for k in keep):
            continue
        keep.append(r)
    return [r for r in rs if r in keep]


_SIG_CACHE: dict = {}


def _calc_sig(r):
    """分子の「つながり方の指紋」：水素以外の各原子について（元素、結合している原子の元素の並び）を数えたもの。
    金属との結合は数えない（配位子の付き外れ・配位の入れ替えでは変わらない）。構造がなければ None。"""
    key = (r.get("key"), hash(r.get("structure_json") or ""))  # 索引を作り直しても構造が同じなら同じ指紋
    if key in _SIG_CACHE:
        return _SIG_CACHE[key]
    a = _atoms(r)
    out = None
    if a is not None:
        n = len(a)
        nb: list[list[str]] = [[] for _ in range(n)]
        xyz = [(x["x"], x["y"], x["z"]) for x in a]
        els = [x["el"] for x in a]
        for i in range(n):
            if els[i] in _METALS:
                continue
            xi, yi, zi = xyz[i]
            for j in range(i + 1, n):
                if els[j] in _METALS:
                    continue
                lim = _bond_limit(els[i], els[j])
                dx = xyz[j][0] - xi
                if dx > lim or -dx > lim:
                    continue
                d2 = dx * dx + (xyz[j][1] - yi) ** 2 + (xyz[j][2] - zi) ** 2
                if d2 < lim * lim:
                    nb[i].append(els[j])
                    nb[j].append(els[i])
        out = Counter()
        for i in range(n):
            if els[i] == "H":
                continue
            out[(els[i],) if els[i] in _METALS else (els[i], tuple(sorted(nb[i])))] += 1
    _SIG_CACHE[key] = out
    return out


def _sig_sim(a, b) -> float:
    tot = max(sum(a.values()), sum(b.values()))
    return sum((a & b).values()) / tot if tot else 1.0


def _sig_linked(a, b) -> bool:
    """2つの指紋が「同じ分子（結合が少し変わっただけ）」か。結合1〜2本の生成・切断は同じとみなす。"""
    if a is None or b is None:
        return True
    tot = max(sum(a.values()), sum(b.values()))
    same = sum((a & b).values())
    return tot == 0 or same / tot >= 0.93 or tot - same <= 2


def _cluster(items, sig_of) -> list[list]:
    """指紋が「同じ分子」でつながるものを1つの群にまとめる（連鎖でつながればよい）。"""
    sigs = [sig_of(x) for x in items]
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if find(i) != find(j) and _sig_linked(sigs[i], sigs[j]):
                parent[find(i)] = find(j)
    groups: dict[int, list] = {}
    for i, x in enumerate(items):
        groups.setdefault(find(i), []).append(x)
    return list(groups.values())


def _split_isomers(slot):
    if len(slot.calcs) < 2:
        return [slot]
    groups = _cluster(slot.calcs, _calc_sig)
    if len(groups) == 1:
        return [slot]
    out = []
    for g in groups:
        s = Slot(slot.formula, slot.charge)
        s.calcs = g
        out.append(s)
    return out


def _slot_sig(slot):
    """枠の代表の指紋（使える安定構造 → 使える計算 → 構造のある計算の順に選ぶ）"""
    if not hasattr(slot, "_sig"):
        cands = slot.stable() + slot.usable() + sorted(slot.calcs, key=_rank)
        slot._sig = next((sg for r in cands if (sg := _calc_sig(r)) is not None), None)
    return slot._sig


def _state_sig(state):
    tot = Counter()
    for x in state:
        sg = _slot_sig(x)
        if sg is None:
            return None
        tot += sg
    return tot


def _is_ts_calc(r) -> bool:
    return "ts" in _jt(r) or r["n_imag"] == 1


def _stable_cand(r) -> bool:
    """安定構造（またはその計算待ち）か。TS と、freq なしで終わった計算（拘束つき最適化・スキャン）は除く"""
    if _is_ts_calc(r) or "scan" in _jt(r) or "modredundant" in (r.get("route") or "").lower():
        return False
    return r["status"] != "normal" or (_usable(r) and r["n_imag"] == 0)


def _ts_slot(slot) -> bool:
    """TS だけの枠か（freq つきの安定構造がなく、TS の計算はある）。log 待ちの freq だけの計算なども、
    同じ枠に TS の計算があれば TS 側とみなす。"""
    if any(_usable(r) and r["n_imag"] == 0 and _stable_cand(r) for r in slot.calcs):
        return False
    if any(_is_ts_calc(r) for r in slot.calcs):
        return True
    return not any(_stable_cand(r) for r in slot.calcs)


def _dir_of(r) -> str:
    """計算のあるフォルダ（読み込むフォルダからの相対、/ 区切り）"""
    return (r.get("dir") or "").replace("\\", "/").strip("/")


def _dir_related(a: str, b: str) -> bool:
    """同じフォルダか、一方が他方の親（祖先）フォルダ"""
    if a == b:
        return True
    return a.startswith(b + "/") or b.startswith(a + "/") or a == "" or b == ""


def _total(slots) -> tuple:
    c: Counter = Counter()
    q = 0
    for s in slots:
        c += s.counts
        q += s.charge
    return (tuple(sorted(c.items())), q)


def screening_rows(conn, system: dict) -> list[dict]:
    """スクリーニング用の反応系（出発状態 → TS）を、TS 1 つにつき 1 行の表にする。"""
    from .compare import compute
    res = compute(conn, system["spec"])
    sts = res["states"]
    if not sts:
        return []
    start = sts[0]["items"]
    cx = start[0] if start else {}
    rows = []
    for st in sts[1:]:
        items = st["items"]
        t = items[0] if items else {}
        rows.append({
            "complex": cx.get("name"), "complex_id": cx.get("id"),
            "substrates": [x.get("name") for x in start[1:]],
            "ts": t.get("name"), "ts_id": t.get("id"),
            # TS がまだ計算できていない（エラー・log 未取得など）ときの印。名前は試した計算
            "pending": st["label"].startswith("前駆錯体／TS／生成物"),
            "ts_status": t.get("status"),
            "leaving": [x.get("name") for x in items[1:]],
            "dG": st["rel"], "imag": t.get("lowest_freq") if t.get("n_imag") == 1 else None,
            "n_imag": t.get("n_imag"),
            "missing": st["missing"],
            "qty": res["qty"],
        })
    return rows


# 直前の結果（索引の中身が変わっていなければ使い回す。比較タブとスクリーニングタブで同じものを2回探さない）
_FS_LAST: tuple | None = None


def find_systems(conn) -> list[dict]:
    """自動で見つけた反応系。「この反応は違う」「この段は要らない」「この計算を使う」の直しをかけたもの。"""
    from . import autofeedback
    fb = autofeedback.load(conn)
    return autofeedback.apply_to_systems(_find_systems_cached(conn, fb), fb)


def _find_systems_cached(conn, fb) -> list[dict]:
    global _FS_LAST
    raw = conn.execute("SELECT c.*, g.name AS gname FROM calculations c LEFT JOIN groups g ON g.id=c.group_id "
                       "WHERE c.formula IS NOT NULL AND c.formula != ''").fetchall()
    try:
        freqs = conn.execute("SELECT calc_id, freq FROM frequencies WHERE freq < 0 ORDER BY calc_id, freq").fetchall()
    except Exception:
        freqs = []
    key = hash((tuple(tuple(r) for r in raw), tuple(tuple(f) for f in freqs), tuple(sorted(fb.prefer)),
                tuple(sorted(fb.exclude))))
    if _FS_LAST is not None and _FS_LAST[0] == key:
        return copy.deepcopy(_FS_LAST[1])
    systems = _find_systems(conn, raw, fb)
    _FS_LAST = (key, copy.deepcopy(systems))
    return systems


def _find_systems(conn, raw, fb=None) -> list[dict]:
    prefer = frozenset(fb.prefer) if fb else frozenset()
    exclude = fb.exclude if fb else set()
    # 「この計算を使う」で置き換えた計算は自動では使わない
    rows = [dict(r) for r in raw if _is_structure(r) and r["key"] not in exclude]
    # 置き換えた計算 → 置き換えられた計算（並び順は置き換えられた計算の構造で決める）
    by_key = {r["key"]: r for r in raw}
    proxy = {}
    for f in (fb.items if fb else []):
        d = f["data"]
        if f["kind"] == "pin" and d.get("replaces") in by_key:
            proxy[d.get("key")] = dict(by_key[d["replaces"]])
    count_imag(conn, rows)
    all_rows = rows
    classes: dict[tuple, list] = {}
    for r in rows:
        if r["main_basis"] and "（" in r["main_basis"]:
            continue  # 基底が分からないもの（genecp で .com なし等）は条件をそろえられない
        classes.setdefault(_cls_key(r), []).append(r)

    systems = []
    for key, rs in classes.items():
        slots: dict[tuple, Slot] = {}
        for r in rs:
            k = (r["formula"], r["charge"] or 0)
            slots.setdefault(k, Slot(*k)).calcs.append(r)
        # 組成が同じでも別の分子（異性体。例：置換基 R1 の錯体＋基質 S1 由来の TS と、R2 の錯体＋S2 由来の TS）は
        # 別の枠に分ける。前駆錯体・TS・生成物は結合が少し変わるだけなので同じ枠に残る。
        sl = [sub for s0 in slots.values() for sub in _split_isomers(s0)]
        # 使える計算か、取ってくれば使えそうな計算がある枠だけ
        sl = [s for s in sl if s.calcs]
        if len(sl) < 2:
            continue
        by_total: dict[tuple, list] = {}
        for n in range(1, MAX_SPECIES + 1):
            for combo in itertools.combinations_with_replacement(range(len(sl)), n):
                ss = [sl[i] for i in combo]
                by_total.setdefault(_total(ss), []).append(ss)
        cands = []
        for tot, states in by_total.items():
            if len(states) < 2:
                continue
            # 同じ化学種が両辺にあるだけの組み合わせ（A+B と A+B）は除く
            uniq = {tuple(sorted(id(s) for s in st)): st for st in states}
            states = list(uniq.values())
            if len(states) < 2:
                continue
            # 状態どうしで共通の化学種を除くと同じになる＝実質1つの関係、は残す（解離など）
            # 組成が合っていても、別の分子どうしの状態（異性体の取り違え）は別の反応系に分ける
            for group in _cluster(states, _state_sig):
                if len(group) >= 2:
                    cands.append((tot, group))
        # 錯体（金属を含む化学種）は、いちばん大きい枠と同じフォルダか、その親・子のフォルダにある計算だけを使う。
        # 別の系（例：アリール基違いの錯体）の錯体と小さい分子の組成がたまたま合っただけの状態を除く。
        # 同じ一番上のフォルダでも、横並びのフォルダ（例：本計算の DFT とモデル錯体のスクリーニング用フォルダ）
        # の錯体は混ぜない（共通の断片の計算を通して、スクリーニングにモデル錯体の解離状態が入り込むため）。
        # 配位子や基質（金属を含まない分子）はどのフォルダの計算でもよい。
        def same_home(st):
            big = max({id(x): x for state in st for x in state}.values(), key=lambda x: x.size)
            home = {_dir_of(r) for r in big.calcs}
            return [state for state in st
                    if all(not x.metal or any(_dir_related(_dir_of(r), h) for r in x.calcs for h in home) for x in state)]
        cands = [(t, st2) for t, st in cands if len(st2 := same_home(st)) >= 2]
        # 各状態の「大きい化学種」（錯体など）は1つだけ。錯体どうしをまたぐ組み合わせは除く
        def one_big(st):
            mx = max(x.size for state in st for x in state)
            return all(sum(1 for x in state if x.size >= 0.5 * mx) == 1 for state in st)
        cands = [(t, st) for t, st in cands if one_big(st)]
        # 金属錯体の反応系では、どれか1つの状態は錯体（金属を含む化学種）が1つだけ（＝その錯体から始まる）。
        # どの状態にも錯体が2つ以上ある組み合わせは、別々の錯体どうしで配位子を入れ替えただけ
        # （例：置換基違いの錯体どうしで A_1 + TS_2 ＝ A_2 + TS_1）なので反応系にしない。
        def one_complex_somewhere(st):
            n = [sum(1 for x in state if x.metal) for state in st]
            return max(n) == 0 or min(n) == 1
        cands = [(t, st) for t, st in cands if one_complex_somewhere(st)]
        # すべての状態に共通の化学種がある（ただの見物人を足しただけ）ものは除く
        cands = [(t, st) for t, st in cands
                 if not set.intersection(*[{id(x) for x in state} for state in st])]
        # 2つの反応系を足し合わせただけのもの（独立な反応の組み合わせ）は除く
        def vec(t):
            c = Counter(dict(t[0]))
            c["__q"] = t[1] + 1000
            return c
        # 組成が足し算になっているだけでなく、どの状態も2つの反応系の状態を合わせたものになっているときだけ。
        # （例：大きい錯体の反応が、小さい錯体2つの反応の組成の和とたまたま一致することがあるが、別物）
        sig = lambda st: tuple(sorted(id(x) for x in st))
        def vkey(c):
            return tuple(sorted((k, n) for k, n in c.items() if n))
        # 組成ベクトル → その反応系の状態の集合（足して v になる相手を辞書で引く。全組の総当たりは遅い）
        tots: dict[tuple, list] = {}
        for t, st in cands:
            tots.setdefault(vkey(vec(t)), []).append({sig(x) for x in st})
        def is_sum(t, st):
            v = vec(t)
            want = {sig(state) for state in st}
            for ka, sas in tots.items():
                rest = Counter(v)
                rest["__q"] += 1000
                for k, n in ka:
                    rest[k] -= n
                if any(n < 0 for n in rest.values()):
                    continue
                sbs = tots.get(vkey(rest))
                if not sbs:
                    continue
                for sa in sas:
                    for sb in sbs:
                        if all(any(tuple(sorted(x + y)) == w for x in sa for y in sb) for w in want):
                            return True
            return False
        cands = [(t, st) for t, st in cands if not is_sum(t, st)]
        # どの状態にも化学種が MAX_SPECIES 個ある組み合わせは、ほとんどが「見物人」を入れ替えただけ
        # （例：TS1 + 基質2 ＝ TS2 + 基質1 にさらに分子を足したもの）。本物の反応系には
        # 錯体＋基質（2つ）や付加体（1つ）の状態があるので、それがないものは除く。
        cands = [(t, st) for t, st in cands if min(len(state) for state in st) < MAX_SPECIES]
        # 錯体が TS しかない組み合わせ（安定構造の錯体が1つもない）も、TS どうしで配位子を入れ替えただけ
        def has_stable_core(st):
            for state in st:
                for x in state:
                    if (x.metal or not any(y.metal for y in state)) and not _ts_slot(x):
                        return True
            return False
        cands = [(t, st) for t, st in cands if has_stable_core(st)]
        # 他の反応系に「同じ化学種を足しただけ」で含まれるものは除く（大きい方を残す）
        keep = []
        for tot, states in cands:
            contained = False
            for tot2, states2 in cands:
                if tot2 == tot or len(states2) < len(states):
                    continue
                sigs2 = {tuple(sorted(id(s) for s in st)) for st in states2}
                # states の各状態に、ある1つの枠 X を足すと states2 の状態になるか
                for x in sl:
                    if all(tuple(sorted([id(s) for s in st] + [id(x)])) in sigs2 for st in states):
                        contained = True
                        break
                if contained:
                    break
            if not contained:
                keep.append((tot, states))
        for tot, states in keep:
            sysd = _describe(conn, tot, states, rs, all_rows, key, prefer, proxy)
            if sysd:
                slots_here = {id(x): x for st in states for x in st}.values()
                sysd["_metal"] = {(key, id(x)) for x in slots_here if x.metal}
                sysd["_has_ts"] = any(_is_ts_calc(r) for x in slots_here for r in x.calcs)
                systems.append(sysd)
    # TS が1つもない反応系（錯体に配位子が付く・外れるだけ）で、その錯体がどれも他の反応系の図に出ているものは
    # 大きい図の一部なので別の図にしない（例：解離した断片 + 配位子 → 錯体）
    shown: set = set()
    for sy in systems:
        if sy["_has_ts"]:
            shown |= sy["_metal"]
    systems = [sy for sy in systems if sy["_has_ts"] or not sy["_metal"] or not sy["_metal"] <= shown]
    for sy in systems:
        del sy["_metal"], sy["_has_ts"]
    systems.sort(key=lambda s: (-s["n_ready"], -s["n_states"], s["title"]))
    return systems


def _describe(conn, tot, states, cls_rows, all_rows, cls=(), prefer=frozenset(), proxy=None) -> dict | None:
    # TS の計算がある枠のうち、いちばん原子の多い枠＝付加体（前駆錯体・TS・生成物）の枠。
    # 配位子の入れ替え（A + 基質 → TS + 配位子）では出発錯体と TS の原子数が同じになることがあるので、
    # 大きさだけでなく TS があるかどうかを先に見る。
    big = max({id(s): s for st in states for s in st}.values(),
              key=lambda s: (any(_is_ts_calc(r) for r in s.calcs), s.size))
    with_big = [st for st in states if big in st]
    without = [st for st in states if big not in st]
    if not without or not with_big:
        # 片側しかない（ただの異性体どうし等）は反応系として扱わない
        if not (len(with_big) >= 1 and len(without) >= 1):
            return None
    # 基準（ΔG = 0）は、いちばん大きい錯体を含む状態（出発錯体＋基質）。同じなら化学種の少ない方
    without.sort(key=lambda st: (-max(s.size for s in st), len(st)))

    # 付加体の枠を、前駆錯体・TS・生成物に展開
    def name_of(r):
        return r["display_name"] or r["name"]

    big_states = []
    ts = _dedupe(big.ts(), prefer)
    stable = _dedupe(big.stable(), prefer)
    before = [r for r in stable if BEFORE_WORDS.search(r["name"]) and not AFTER_WORDS.search(r["name"])]
    after = [r for r in stable if r not in before]
    order_note = None
    if stable and not before and not after:
        after = stable
    if len(stable) >= 2 and not (before and after):
        order_note = "前駆錯体と生成物の区別は名前から推定できませんでした。図の行を上下で並べ替えてください。"
    missing: list[str] = []

    # 名前の順（前駆錯体→TS→生成物）を出発点に、構造の近さで並べ直す。
    # 例：前駆錯体→[2+2] の TS→4員環→挿入の TS→6員環。名前だけでは 4員環と6員環の前後が決まらない。
    kinds = {id(r): "pre" for r in before}
    kinds.update({id(r): "ts" for r in ts})
    kinds.update({id(r): "post" for r in after})
    named = before + ts + after
    ordered = named
    if len(named) >= 3:
        start = before[0] if before else named[0]
        others = [r for r in named if r is not start]
        chained, all_ok = _path_order(start, others, kinds, proxy) or _chain_order(start, others)
        if all_ok:
            ordered = chained
            if before or ts:
                order_note = None
    for st in with_big:
        others = [s for s in st if s is not big]
        seq = [(r, kinds[id(r)]) for r in ordered]
        if not seq:
            seq = [(big.best(), "none")]
        for r, kind in seq:
            big_states.append((r, kind, others))

    def label_for(rs_):
        return " + ".join(rs_)

    spec_states = []
    state_ids: list[str] = []   # 段を見分ける印（「この段は要らない」を覚えるのに使う）
    state_ok: list[bool] = []   # 図にできる段か
    alts: list[list] = []       # 段の化学種ごとの、ほかに使える計算（「この計算を使う」の候補）
    ready_states = 0
    seen_missing = set()

    def pick(slot):
        # 「この計算を使う」と指定した計算があればそれ。なければ、同じ組成の計算が複数（スピン多重度違い・
        # 配座違いなど）あるとき G がいちばん低いもの
        u = slot.stable() or slot.usable()
        pinned = [r for r in u if r["key"] in prefer]
        if pinned:
            return max(pinned, key=lambda r: r["sort_time"] or 0), None
        if u:
            return min(u, key=lambda r: r["g"]), None
        b = slot.best()
        return b, _problem(b) if b is not None else "計算がない"

    def add_missing(msg):
        if msg not in seen_missing:
            seen_missing.add(msg)
            missing.append(msg)

    def slot_problem(slot, r, prob):
        alt = _other_condition(all_rows, slot, cls_rows)
        txt = f"{name_of(r)}（{slot.formula}）：{prob}"
        if alt:
            txt += f"。条件の違う {alt} はある"
        add_missing(txt)

    # 錯体を含まない側の状態（出発錯体＋基質、配位子が外れた錯体、錯体が2つに分かれた状態など）のうち、
    # つながり方が出発状態より付加体の最後（生成物）に近いものは、図の最後に置く。
    # 例：生成物から W の部分が外れた状態は、出発錯体＋基質と組成が同じでも、反応の終わり。
    def big_state_sig(i):
        r_, _, others_ = big_states[i]
        sg = _calc_sig(r_)
        for x in others_:
            xs = _slot_sig(x)
            sg = None if sg is None or xs is None else sg + xs
        return sg

    after_without = []
    if big_states and big_states[0][1] != "none" and len(without) > 1:
        # 基準は、付加体の最初（前駆錯体など）とつながり方がいちばん近い状態。同じなら大きい錯体を含む方
        head_sig = big_state_sig(0)
        if head_sig is not None:
            def near_head(st):
                sg = _state_sig(st)
                return -_sig_sim(sg, head_sig) if sg is not None else 0.0
            without.sort(key=lambda st: (round(near_head(st), 6), -max(s.size for s in st), len(st)))
    if big_states and big_states[-1][1] != "none" and len(without) > 1:
        last_sig = big_state_sig(-1)
        first_sig = _state_sig(without[0])
        if last_sig is not None and first_sig is not None:
            for st in without[1:]:
                sg = _state_sig(st)
                if sg is not None and _sig_sim(sg, last_sig) > _sig_sim(sg, first_sig):
                    after_without.append(st)
    # 外れていく順（化学種の多い状態 → 配位子が付き直した状態）
    after_without.sort(key=lambda st: -len(st))
    without = [st for st in without if st not in after_without]

    def cand(r):
        return {"key": r["key"], "name": name_of(r), "g": r["g"], "n_imag": r["n_imag"], "mult": r.get("multiplicity")}

    def plain_alts(slot):
        u = slot.stable() or slot.usable()
        return [cand(r) for r in sorted(u, key=lambda r: r["g"])] if len(u) > 1 else []

    def add_state(keys, names, ok, formulas, alt):
        nonlocal ready_states
        spec_states.append({"label": label_for(names), "calcs": keys})
        state_ids.append(keys[0] + "|" + ",".join(sorted(formulas[1:])) if keys else "")
        state_ok.append(bool(ok))
        alts.append(alt)
        ready_states += ok

    def add_plain_state(st):
        keys, names, ok, fs, alt = [], [], True, [], []
        for s in sorted(st, key=lambda s: -s.size):
            r, prob = pick(s)
            keys.append(r["key"])
            names.append(name_of(r))
            fs.append(s.formula)
            alt.append(plain_alts(s))
            if prob:
                ok = False
                slot_problem(s, r, prob)
        add_state(keys, names, ok, fs, alt)

    for st in without:
        add_plain_state(st)
    used_big = {id(r) for r, _, _ in big_states}
    for r, kind, others in big_states:
        keys, names, ok, fs = [r["key"]], [name_of(r)], True, [big.formula]
        if kind == "none":
            ok = False
            names = [f"前駆錯体／TS／生成物（{big.formula}、未計算）"]
            alt = [[]]
        else:
            # 付加体の段の候補：同じ枠で同じ種類（TS か安定構造か）の計算のうち、ほかの段に使っていないもの
            same = [x for x in big.usable() if (x["n_imag"] == 1) == (kind == "ts")
                    and (x is r or id(x) not in used_big)]
            alt = [[cand(x) for x in sorted(same, key=lambda x: x["g"])] if len(same) > 1 else []]
        for s in sorted(others, key=lambda s: -s.size):
            o, prob = pick(s)
            keys.append(o["key"])
            names.append(name_of(o))
            fs.append(s.formula)
            alt.append(plain_alts(s))
            if prob:
                ok = False
                slot_problem(s, o, prob)
        add_state(keys, names, ok, fs, alt)
    for st in after_without:
        add_plain_state(st)

    if not ts:
        # TS の計算と、TS の構造で振動だけ計算し直すもの（freq だけの計算）
        cand = [r for r in big.calcs if "ts" in _jt(r) or ("freq" in _jt(r) and "opt" not in _jt(r))]
        scans = [r for r in big.calcs if "scan" in _jt(r)]
        if cand:
            r = sorted(cand, key=_rank)[0]
            add_missing(f"TS（{big.formula}）：{name_of(r)} は {_problem(r) or '虚振動が 1 本ではない'}")
        else:
            hint = ""
            if scans:
                r = sorted(scans, key=_rank)[0]
                hint = f"。スキャン {name_of(r)} があるので、" + (
                    "その log を取ってくると TS の初期構造の手がかりになる" if r["status"] in ("no_log", "incomplete")
                    else "その最高点から TS 計算を始められる")
            add_missing(f"TS（{big.formula}、虚振動 1 本）の計算がまだない{hint}")
        if not stable:
            add_missing(f"前駆錯体・生成物（{big.formula} の安定構造、freq つき）の計算がまだない")
    if ts:
        # 安定構造が2つ続くところは、そのあいだの TS がまだない
        for a, b in zip(ordered, ordered[1:]):
            if kinds[id(a)] != "ts" and kinds[id(b)] != "ts" and not (a in before and b in before):
                add_missing(f"TS（{name_of(a)} → {name_of(b)}、虚振動 1 本）の計算がまだない")
    if ts and not before:
        add_missing(f"前駆錯体（{big.formula} の安定構造、TS の手前）が見つからない")
    if ts and not after and before:
        add_missing(f"生成物（{big.formula} の安定構造、TS の先）が見つからない")

    shown_ts = [r for r in ordered if kinds.get(id(r)) == "ts"]  # 図に載せた TS（外した TS の名前を題にしない）
    r0 = (shown_ts or ts)[0] if ts else (stable[0] if stable else big.best())
    ref_big = max(without[0], key=lambda s: s.size).best() if without else None
    gname = (r0["gname"] if ts or stable else None) or (ref_big["gname"] if ref_big else None) or big.formula
    title = f"{gname}：{spec_states[0]['label']} の反応" if spec_states else gname
    total_c = Counter(dict(tot[0]))
    # 出発状態から TS へ1段だけの反応（前駆錯体・生成物がない）は、図より表で比べるほうが見やすい
    # （置換基違い・基質違いを並べるスクリーニング）。比較画面ではこれを一覧表にまとめる。
    screen = None
    if not stable and len(without) == 1 and len(with_big) == 1 and (ts or _ts_slot(big)):
        screen = {"folder": (r0.get("dir") or "").replace("\\", "/")}
        # 1段だけの比較なので、前駆錯体がないことは「足りないもの」に入れない
        missing = [m for m in missing if not (m.startswith("前駆錯体（") and "TS の手前" in m)]
    # 反応系を見分ける印（計算が増えても変わりにくいもの）：条件・合計の組成・付加体の組成・基準の状態の組成・フォルダ
    folders = Counter(_dir_of(r) for r in big.calcs)
    ref_f = sorted(s.formula for s in without[0]) if without else []
    sys_key = "|".join([*map(str, cls), _formula_str(Counter(dict(tot[0]))), str(tot[1]), f"{big.formula}/{big.charge}",
                        "+".join(ref_f), folders.most_common(1)[0][0] if folders else ""])
    return {
        "key": sys_key,
        "state_ids": state_ids,
        "state_ok": state_ok,
        "alts": alts,
        "screen": screen,
        "title": title,
        "conditions": _pretty_cls(r0),
        "total": _formula_str(total_c) + (f"（電荷 {tot[1]}）" if tot[1] else ""),
        "spec": {"states": spec_states, "qty": "G", "std1M": True,
                 "notes": [order_note] if order_note else []},
        "missing": missing,
        "n_states": len(spec_states),
        "n_ready": ready_states,
        "complete": not missing,
    }


def _other_condition(all_rows, slot, cls_rows) -> str:
    ids = {r["id"] for r in cls_rows}
    alts = [r for r in all_rows if r["formula"] == slot.formula and (r["charge"] or 0) == slot.charge
            and r["id"] not in ids and _usable(r)]
    if not alts:
        return ""
    r = alts[0]
    return f"{r['display_name']}（{r['main_basis']}）"
