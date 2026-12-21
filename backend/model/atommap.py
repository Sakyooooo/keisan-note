"""原子の並びが違う 2 つの構造の対応づけ（numpy なしで動く。ブラウザ版の Pyodide でもそのまま使う）。

構造を手で組み替えて作った計算（配位子の位置を入れ替えた異性体など）は、同じ分子でも原子の番号の並びが
ずれていることがある。そのままでは結合の長さを比べられないので、
1. 元素の並びの一致するかたまり（番号がそろって残っている部分）を手がかりに重ね合わせ、
2. 重ねた位置でいちばん近い同じ元素の原子どうしを対応させ、重ね合わせをやり直す、
を数回くり返して対応を決める。対応がはっきりしなければ None を返す。
"""
from __future__ import annotations

import difflib
import math


def _jacobi4(m):
    """4×4 対称行列の固有値・固有ベクトル（ヤコビ法）"""
    a = [row[:] for row in m]
    v = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    for _ in range(60):
        off = sum(a[i][j] ** 2 for i in range(4) for j in range(4) if i != j)
        if off < 1e-18:
            break
        for p in range(3):
            for q in range(p + 1, 4):
                if abs(a[p][q]) < 1e-15:
                    continue
                th = (a[q][q] - a[p][p]) / (2 * a[p][q])
                t = (1.0 if th >= 0 else -1.0) / (abs(th) + math.sqrt(th * th + 1))
                c = 1 / math.sqrt(t * t + 1)
                s = t * c
                for k in range(4):
                    akp, akq = a[k][p], a[k][q]
                    a[k][p], a[k][q] = c * akp - s * akq, s * akp + c * akq
                for k in range(4):
                    apk, aqk = a[p][k], a[q][k]
                    a[p][k], a[q][k] = c * apk - s * aqk, s * apk + c * aqk
                for k in range(4):
                    vkp, vkq = v[k][p], v[k][q]
                    v[k][p], v[k][q] = c * vkp - s * vkq, s * vkp + c * vkq
    return [a[i][i] for i in range(4)], v


def _fit(P, Q):
    """Q を P に重ねる回転と平行移動（Horn の四元数法）。f(x) で Q 側の点を P 側へ移す関数を返す"""
    n = len(P)
    cp = [sum(p[k] for p in P) / n for k in range(3)]
    cq = [sum(q[k] for q in Q) / n for k in range(3)]
    S = [[0.0] * 3 for _ in range(3)]
    for p, q in zip(P, Q):
        for i in range(3):
            for j in range(3):
                S[i][j] += (q[i] - cq[i]) * (p[j] - cp[j])
    (xx, xy, xz), (yx, yy, yz), (zx, zy, zz) = S
    N = [[xx + yy + zz, yz - zy, zx - xz, xy - yx],
         [yz - zy, xx - yy - zz, xy + yx, zx + xz],
         [zx - xz, xy + yx, -xx + yy - zz, yz + zy],
         [xy - yx, zx + xz, yz + zy, -xx - yy + zz]]
    w, v = _jacobi4(N)
    k = max(range(4), key=lambda i: w[i])
    q0, q1, q2, q3 = (v[i][k] for i in range(4))
    R = [[q0 * q0 + q1 * q1 - q2 * q2 - q3 * q3, 2 * (q1 * q2 - q0 * q3), 2 * (q1 * q3 + q0 * q2)],
         [2 * (q1 * q2 + q0 * q3), q0 * q0 - q1 * q1 + q2 * q2 - q3 * q3, 2 * (q2 * q3 - q0 * q1)],
         [2 * (q1 * q3 - q0 * q2), 2 * (q2 * q3 + q0 * q1), q0 * q0 - q1 * q1 - q2 * q2 + q3 * q3]]

    def f(x):
        d = [x[0] - cq[0], x[1] - cq[1], x[2] - cq[2]]
        return tuple(cp[i] + sum(R[i][j] * d[j] for j in range(3)) for i in range(3))
    return f


def _d2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _block_moves(ea, eb) -> list[int] | None:
    """原子の並びが「かたまりごとの入れ替え」だけで違うとき（構造を組み替えて作ったときによくある）の対応。
    まだ対応していない部分どうしで、元素の並びがいちばん長く一致するかたまりから順に対応させる。
    全部の原子が対応すればその並び（正しいかは結合のつながりで確かめる）、しなければ None。"""
    n = len(ea)
    perm = [-1] * n
    used_b = [False] * n
    while True:
        best = (0, 0, 0)
        prev = [0] * (n + 1)
        for i in range(n):
            cur = [0] * (n + 1)
            if perm[i] < 0:
                ei = ea[i]
                for j in range(n):
                    if not used_b[j] and eb[j] == ei:
                        v = prev[j] + 1
                        cur[j + 1] = v
                        if v > best[0]:
                            best = (v, i - v + 1, j - v + 1)
            prev = cur
        size, a0, b0 = best
        if size == 0:
            break
        for k in range(size):
            perm[a0 + k] = b0 + k
            used_b[b0 + k] = True
    return perm if all(j >= 0 for j in perm) else None


def _host(atoms, i, heavy):
    """水素 i の付いている重原子（いちばん近いもの）"""
    p = (atoms[i]["x"], atoms[i]["y"], atoms[i]["z"])
    return min(heavy, key=lambda k: _d2(p, (atoms[k]["x"], atoms[k]["y"], atoms[k]["z"])))


def _block_moves_heavy(ref, other) -> list[int] | None:
    """水素以外の原子の並びでかたまりを対応させ、水素は付いている重原子についていく。
    （メチル基の水素の並びのような、どこにでもある短い並びに引っぱられない）"""
    ea = [x["el"] for x in ref]
    eb = [x["el"] for x in other]
    ha = [i for i, e in enumerate(ea) if e != "H"]
    hb = [j for j, e in enumerate(eb) if e != "H"]
    if not ha or len(ha) != len(hb):
        return None
    hp = _block_moves([ea[i] for i in ha], [eb[j] for j in hb])
    if hp is None:
        return None
    perm = [-1] * len(ea)
    for k, i in enumerate(ha):
        perm[i] = hb[hp[k]]
    hs_b: dict[int, list[int]] = {}
    for j, e in enumerate(eb):
        if e == "H":
            hs_b.setdefault(_host(other, j, hb), []).append(j)
    for i, e in enumerate(ea):
        if e == "H":
            lst = hs_b.get(perm[_host(ref, i, ha)])
            if not lst:
                return None
            perm[i] = lst.pop(0)
    return perm


def _bonds(atoms) -> set:
    """金属を含まない結合（原子番号の組）"""
    from .autodiagram import _METALS, _bond_limit
    out = set()
    p = [(x["x"], x["y"], x["z"]) for x in atoms]
    e = [x["el"] for x in atoms]
    for i in range(len(atoms)):
        if e[i] in _METALS:
            continue
        for j in range(i + 1, len(atoms)):
            if e[j] in _METALS:
                continue
            lim = _bond_limit(e[i], e[j])
            if abs(p[i][0] - p[j][0]) < lim and _d2(p[i], p[j]) < lim * lim:
                out.add((i, j))
    return out


def _bonds_kept(ref, other, perm) -> bool:
    """対応づけで結合のつながりがほぼ保たれるか（反応で変わる数本と、手がかりの少ない構造は除いて 9 割以上）"""
    ba = _bonds(ref)
    inv = {j: i for i, j in enumerate(perm)}
    bb = {tuple(sorted((inv[i], inv[j]))) for i, j in _bonds(other)}
    if len(ba) < len(ref) // 4:
        return False
    return len(ba & bb) >= 0.9 * max(len(ba), len(bb))


def map_atoms(ref, other) -> list[int] | None:
    """other の原子を ref の原子に対応させる並び perm（ref[i] ↔ other[perm[i]]）。
    ref・other は {"el", "x", "y", "z"} の並び。元素の並びが同じなら番号どおり（そのまま）とみなす。"""
    if ref is None or other is None or len(ref) != len(other):
        return None
    ea = [x["el"] for x in ref]
    eb = [x["el"] for x in other]
    if ea == eb:
        return list(range(len(ref)))
    if sorted(ea) != sorted(eb):
        return None
    moved = _block_moves_heavy(ref, other)
    if moved is not None and _bonds_kept(ref, other, moved):
        return moved
    pa = [(x["x"], x["y"], x["z"]) for x in ref]
    pb = [(x["x"], x["y"], x["z"]) for x in other]
    # 手がかり：元素の並びが 8 原子以上続けて一致するかたまり（番号がそろって残っている部分）
    sm = difflib.SequenceMatcher(None, ea, eb, autojunk=False)
    pairs = [(blk.a + k, blk.b + k) for blk in sm.get_matching_blocks() if blk.size >= 8 for k in range(blk.size)]
    pairs = [(i, j) for i, j in pairs if ea[i] != "H"]
    if len(pairs) < 6:
        return None
    perm = None
    for _ in range(4):
        f = _fit([pa[i] for i, _ in pairs], [pb[j] for _, j in pairs])
        qb = [f(p) for p in pb]
        # 元素ごとに、近い組から順に 1 対 1 で対応させる
        perm = [-1] * len(ref)
        used = set()
        by_el: dict[str, tuple[list, list]] = {}
        for i, e in enumerate(ea):
            by_el.setdefault(e, ([], []))[0].append(i)
        for j, e in enumerate(eb):
            by_el[e][1].append(j)
        for e, (ia, jb) in by_el.items():
            cand = sorted((_d2(pa[i], qb[j]), i, j) for i in ia for j in jb)
            done_i = set()
            for d, i, j in cand:
                if i in done_i or j in used:
                    continue
                perm[i] = j
                done_i.add(i)
                used.add(j)
        heavy = [i for i, e in enumerate(ea) if e != "H"]
        ds = sorted(math.sqrt(_d2(pa[i], qb[perm[i]])) for i in heavy)
        new_pairs = [(i, perm[i]) for i in heavy if _d2(pa[i], qb[perm[i]]) < 1.0]
        if len(new_pairs) < 6:
            return None
        pairs = new_pairs
    # 重原子の大半がほぼ同じ位置に来ていれば対応づけできたとみなす（反応で動く原子が少しずれるのはよい）
    if ds[len(ds) // 2] > 0.6 or ds[int(len(ds) * 0.9)] > 1.5:
        return None
    return perm


def remap(other, perm):
    return [other[j] for j in perm]
