"""エネルギー図の値・条件チェック・スピン状態の組み合わせ・自動の図の直しのテスト（合成データ）。"""
import json
import threading

import pytest

from backend.model import autofeedback, compare, db
from backend.model.autodiagram import find_systems
from test_synthetic import _insert, _mol

KCAL = 627.5095
STD_1ATM = 1.8943  # 298.15 K・1 atm の気体 → 1 M（kcal/mol）


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path, tmp_path / "idx.sqlite")


def add(conn, name, atoms, g, folder="Model", ts=False, **cols):
    _insert(conn, name, atoms, g, ts=ts, folder=folder)
    cols.setdefault("basis_map", json.dumps({"*": "6-31g(d)"}))
    cols.setdefault("ecp_map", "{}")
    for k, v in cols.items():
        conn.execute(f"UPDATE calculations SET {k}=? WHERE key=?", (v, f"{folder}/{name}"))
    return f"{folder}/{name}"


def state(label, *keys):
    return {"label": label, "calcs": list(keys)}


def check(res, label):
    return next(c for c in res["checks"] if c["label"] == label)


# ---- 値 ----

def test_standard_state_uses_each_pressure(conn):
    """1 M への補正は計算ごとの温度・圧力から出す。1 M 相当（24.5 atm）で計算した G に、もう一度足さないこと。"""
    cx, ts = _mol("NMe", "PH3"), _mol("NMe", "PH3", "C2H2")
    want = {}
    for tag, p in (("1atm", 1.0), ("1M", 24.4654), ("none", None)):
        a = add(conn, f"A_{tag}", cx, -100.0, temperature=298.15 if p else None, pressure=p)
        s = add(conn, f"s_{tag}", _mol("C2H2", metal=False), -20.0, temperature=298.15 if p else None, pressure=p)
        t = add(conn, f"TS_{tag}", ts, -119.98, ts=True, temperature=298.15 if p else None, pressure=p)
        res = compare.compute(conn, {"qty": "G", "std1M": True, "states": [state("0", a, s), state("TS", t)]})
        want[tag] = res["states"][1]["rel"]
        off = compare.compute(conn, {"qty": "G", "std1M": False, "states": [state("0", a, s), state("TS", t)]})
        assert abs(off["states"][1]["rel"] - 0.02 * KCAL) < 1e-6
    assert abs(want["1atm"] - (0.02 * KCAL - STD_1ATM)) < 0.001
    assert abs(want["1M"] - 0.02 * KCAL) < 0.001
    assert abs(want["none"] - want["1atm"]) < 1e-9  # 温度・圧力が読めなければ 298.15 K・1 atm とみなす


# ---- 条件チェック ----

def test_checks_flag_optimization_with_imaginary(conn):
    """TS を探す計算でない最適化に 100 cm⁻¹ 以上の虚振動が 1 本あれば、TS とみなして通さず、知らせること。"""
    a = add(conn, "A", _mol("NMe", "PH3"), -100.0)
    ts = add(conn, "TS", _mol("NMe", "PH3"), -99.9, ts=True, lowest_freq=-400.0)
    bad = add(conn, "min", _mol("NMe", "PH3"), -99.95, n_imag=1, lowest_freq=-180.0)
    ok = compare.compute(conn, {"qty": "G", "states": [state("0", a), state("TS", ts)]})
    assert check(ok, "虚振動")["ok"] is True and "TS（−400 cm⁻¹）" in check(ok, "虚振動")["detail"]
    ng = compare.compute(conn, {"qty": "G", "states": [state("0", a), state("x", bad)]})
    assert check(ng, "虚振動")["ok"] is False and "min（−180 cm⁻¹）" in check(ng, "虚振動")["detail"]


def test_checks_flag_unknown_basis_and_mixed_ecp(conn):
    gen = {"W": "lanl2dz", "N": "6-31g(d)", "C": "6-31g(d)", "H": "6-31g(d)", "P": "6-31g(d)"}
    a = add(conn, "A", _mol("NMe", "PH3"), -100.0, basis_map=json.dumps(gen), ecp_map='{"W": "lanl2dz"}')
    same = add(conn, "B", _mol("NMe", "PH3"), -100.1, basis_map=json.dumps(gen), ecp_map='{"W": "LANL2DZ"}')
    noecp = add(conn, "C", _mol("NMe", "PH3"), -100.2, basis_map=json.dumps(gen), ecp_map="{}")
    unknown = add(conn, "D", _mol("NMe", "PH3"), -100.3, basis_map="{}")
    # 基底を 1 つだけ書く計算（ECP は基底に含まれる）と混ぜても、ECP の書き方の違いでは引っかけない
    lig = add(conn, "L", _mol("PH3", metal=False), -40.0, folder="Small")
    run = lambda *ks: check(compare.compute(conn, {"qty": "G", "states": [state(str(i), k) for i, k in enumerate(ks)]}), "基底")
    assert run(a, same, lig)["ok"] is True
    c = run(a, noecp)
    assert c["ok"] is False and "ECP" in c["detail"] and "W" in c["detail"]
    c = run(a, unknown)
    assert c["ok"] is False and "D" in c["detail"] and "分からない" in c["detail"]


def test_suggested_replacement_is_the_same_species(conn):
    """条件がそろう計算の提案は、組成が同じだけの別の構造（異性体・TS）を挙げないこと。"""
    big = json.dumps({"*": "def2tzvp"})
    a = add(conn, "A", _mol("NMe", "PH3", "C2H2"), -100.0)
    a2 = add(conn, "A2", _mol("NMe", "PH3"), -80.0)
    odd = add(conn, "prod_big", _mol("NMeC2H2", "PH3"), -100.2, basis_map=big)
    add(conn, "other_isomer", _mol("NMe", "C2H2", "PH3"), -100.1)
    spec = {"qty": "G", "states": [state("0", a), state("1", a2), state("2", odd)]}
    pick = lambda: [c["detail"] for c in compare.compute(conn, spec)["checks"] if c["label"] == "化学種の選び方"]
    assert pick() == []
    add(conn, "prod_small", _mol("NMeC2H2", "PH3"), -100.2)
    assert pick() == ["prod_big の代わりに prod_small を使うと条件がそろう"]


# ---- スピン状態 ----

def test_spin_pairs_match_by_structure(conn):
    """組成が同じ異性体がいくつあっても、三重項は同じ構造の一重項と組にすること（新しさや名前では決めない）。"""
    iso1, iso2 = _mol("NMe", "PH3", "C2H2"), _mol("NMeC2H2", "PH3")
    add(conn, "s_iso1", iso1, None, e_scf=-100.00, sort_time=1)
    add(conn, "s_iso2", iso2, None, e_scf=-100.10, sort_time=9)
    add(conn, "t_iso1", iso1, None, e_scf=-99.98, multiplicity=3, sort_time=5)
    add(conn, "t_iso2", iso2, None, e_scf=-100.05, multiplicity=3, sort_time=4)
    got = {(p["low"]["name"], p["high"]["name"]): p for p in compare.spin_pairs(conn)}
    assert set(got) == {("s_iso1", "t_iso1"), ("s_iso2", "t_iso2")}
    assert abs(got["s_iso1", "t_iso1"]["delta"] - 0.02 * KCAL) < 1e-6 and not got["s_iso1", "t_iso1"]["differs"]
    # TS は、三重項の安定構造に形が近くて新しくても、相手にしない
    add(conn, "s_ts", [*iso1[:-1], (*iso1[-1][:3], iso1[-1][3] + 0.01)], None, ts=True, e_scf=-99.90, sort_time=20)
    assert {(p["low"]["name"], p["high"]["name"]) for p in compare.spin_pairs(conn)} == set(got)
    # 同じ構造の一重項がなければ、いちばん近いものと組にして「つながり方が違う」と印をつける
    conn.execute("DELETE FROM calculations WHERE name='s_iso2'")
    p = [p for p in compare.spin_pairs(conn) if p["low"]["name"] == "s_iso1"]
    assert len(p) == 1 and p[0]["high"]["name"] == "t_iso1"


def test_spin_pair_uses_the_latest_recalculation(conn):
    """同じ分子を計算し直したものが並んでいれば、三重項に構造がわずかに近い古いほうではなく、新しいほうを使うこと。"""
    mol = _mol("NMe", "PH3", "PH3")
    moved = lambda d: [(e, x, y + (d if e == "P" else 0.0), z) for e, x, y, z in mol]
    add(conn, "t", mol, None, e_scf=-99.98, multiplicity=3, sort_time=1)
    add(conn, "s", moved(0.02), None, e_scf=-100.00, status="error", sort_time=2)
    add(conn, "s2", moved(0.4), None, e_scf=-100.01, status="error", sort_time=3)
    add(conn, "s_other", moved(2.0), None, e_scf=-99.00, status="error", sort_time=4)  # 形の大きく違うものは、新しくても使わない
    pair = lambda: [(p["low"]["name"], round(p["delta"] / KCAL, 6), p["differs"]) for p in compare.spin_pairs(conn)]
    assert pair() == [("s2", 0.03, False)]
    conn.execute("UPDATE calculations SET status='normal' WHERE name='s'")  # 正常終了したものがあれば、そちらを先に使う
    assert pair() == [("s", 0.02, False)]


# ---- 図の保存 ----

def test_saving_a_deleted_diagram_creates_it_again(conn):
    """ほかの画面で消された図に保存しても、書いた内容がなくならないこと。"""
    a = add(conn, "A", _mol("NMe"), -1.0)
    spec = {"qty": "G", "states": [state("0", a)]}
    did = compare.save_diagram(conn, None, "図", spec)
    compare.delete_diagram(conn, did)
    new = compare.save_diagram(conn, did, "図（続き）", spec)
    d = compare.get_diagram(conn, new)
    assert d["title"] == "図（続き）" and d["spec"]["states"] == spec["states"]
    assert compare.save_diagram(conn, new, "図（続き 2）", spec) == new


# ---- 自動の図 ----

def test_dropping_an_incomplete_state_clears_what_is_missing(conn):
    """足りない計算のある段を「要らない」にしたら、その段のための「足りないもの」も一緒に消えること。"""
    P4 = ("PH3", "PH3", "PH3", "PH3")
    add(conn, "A", _mol("NMe", *P4), -100.0)
    add(conn, "TS", _mol("NMe", "C2H2", *P4[:3]), -79.95, ts=True)
    add(conn, "prod", _mol("NMeC2H2", *P4[:3]), -80.05)
    add(conn, "WP4", _mol(*P4), None, status="incomplete")  # 生成物が外れたあとの錯体は、まだ計算の途中
    add(conn, "org", _mol("NMeC2H2", metal=False), -60.1, folder="Small")
    add(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    add(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    conn.commit()
    main = lambda: next(s for s in find_systems(conn) if any("TS" in st["label"] for st in s["spec"]["states"]))
    sy = main()
    assert sy["state_ok"] == [True, True, True, False] and not sy["complete"]
    assert [bool(m) for m in sy["state_missing"]] == [False, False, False, True]
    wp4 = sy["state_missing"][3]
    rest = [m for m in sy["missing"] if m not in wp4]  # 前駆錯体の計算がない（段とは関係ない）
    assert "WP4" in wp4[0] and set(wp4) < set(sy["missing"])
    autofeedback.add_feedback(conn, "drop_state", sy["key"], {"state_id": sy["state_ids"][3]})
    sy = main()
    assert sy["missing"] == rest and sy["n_ready"] == sy["n_states"] == 3


def test_state_match_counts_molecules(conn):
    """同じ計算を使っていても、分子の数が違う段は「同じ段」にしないこと。"""
    a, s = add(conn, "A", _mol("NMe"), -1.0), add(conn, "s", _mol("C2H2", metal=False), -1.0)
    rows = compare._calc_rows(conn, [a, s])
    assert autofeedback._state_match([a, s, s], [s, a, s], rows) == 2
    assert autofeedback._state_match([a, s, s], [a, s], rows) != 2


# ---- API ----

@pytest.fixture
def api(conn, tmp_path):
    from backend.api_core import build_routes

    class St:
        scanning, progress, last_error, root_label, local = False, None, None, "calc", True
    st = St()
    st.conn, st.root, st.lock = conn, tmp_path, threading.RLock()
    r = build_routes(st)
    return lambda path, **q: r.dispatch("GET", path, q)


def test_search_treats_underscore_as_a_letter(conn, api):
    for n in ("A_TS_1", "AxTSx1", "100%"):
        add(conn, n, _mol("NMe"), -1.0)
    names = lambda q: {x["display_name"] for x in api("/api/search", q=q)}
    assert names("A_TS") == {"A_TS_1"} and names("0%") == {"100%"} and names(" ts ") == {"A_TS_1", "AxTSx1"}


def test_common_conditions_only_when_all_agree(conn, api):
    """グループの「共通の条件」は、条件の違う計算が 1 つでもあれば出さないこと（溶媒なしの計算が混ざるときなど）。"""
    gid = conn.execute("INSERT INTO groups(gkey, name, confirmed) VALUES ('x', 'x', 0)").lastrowid
    for i in range(3):
        add(conn, f"c{i}", _mol("NMe"), -1.0, group_id=gid, route="#p m06l/6-31g(d) opt")
    cond = lambda: api(f"/api/groups/{gid}")["common"]
    assert {"method", "solvent", "dispersion"} <= set(cond())
    conn.execute("UPDATE calculations SET solvent_model=NULL, solvent=NULL WHERE name='c1'")
    assert "solvent" not in cond() and "method" in cond()


def test_fchk_names_do_not_collide(conn, api, tmp_path):
    """別のフォルダに同じ名前の ORCA の計算があるとき、.fchk を同じ名前で書いて上書きし合わないこと。"""
    out = tmp_path / "out"
    out.mkdir()
    db.set_setting(conn, "fchk_out_dir", str(out))
    for d in ("x", "y/z"):
        add(conn, "opt", _mol("NMe"), -1.0, folder=d, detail_json='{"program": "orca"}')
    add(conn, "only", _mol("NMe"), -1.0, folder="x", detail_json='{"program": "orca"}')
    ids = {r["key"]: r["id"] for r in conn.execute("SELECT key, id FROM calculations")}
    (out / "x_opt.fchk").write_text("")
    (out / "only.fchk").write_text("")
    existing = {k: api(f"/api/calcs/{i}/fchk")["existing"] for k, i in ids.items()}
    assert existing["x/opt"].endswith("x_opt.fchk") and existing["y/z/opt"] is None and existing["x/only"].endswith("only.fchk")


def test_scp_command_for_windows():
    """行き先のフォルダを \\ で終わらせない（"…\\" は、コマンドプロンプトで引用符が閉じていないとみなされる）。"""
    from backend.model.todo import scp_commands
    items = [{"name": "a b.log", "dir": "x/y"}, {"name": "c.log", "dir": ""}]
    win = scp_commands(items, "h", "/work/", "C:\\calc\\")
    assert win.splitlines() == ['scp "h:/work/a b.log" "C:\\calc\\x\\y"', 'scp "h:/work/c.log" "C:\\calc"']
    assert scp_commands(items, "h", "/work", "/home/me/calc", windows=False).splitlines()[0] == 'scp "h:/work/a b.log" "/home/me/calc/x/y/"'


# ---- d 関数の数え方・振動計算の収束・スピン状態の ΔG ----

def test_checks_flag_mixed_d_functions(conn):
    """基底の名前が同じでも、5D と 6D の計算が混ざっていれば知らせること。差をとると消えるときは問題にしない。"""
    cx, ts = _mol("NMe", "PH3"), _mol("NMe", "PH3", "C2H2")
    a, t = add(conn, "A", cx, -100.0, d_type="5D"), add(conn, "TS", ts, -119.98, ts=True, d_type="5D")
    s6 = add(conn, "sub", _mol("C2H2", metal=False), -20.0, d_type="6D")
    c = check(compare.compute(conn, {"states": [state("0", a, s6), state("TS", t)]}), "d 関数の数")
    assert c["ok"] is False and "sub は 6D" in c["detail"] and "5D 7F" in c["detail"]
    res = compare.compute(conn, {"states": [state("0", a, s6), state("1", a, s6)]})
    assert check(res, "d 関数の数")["ok"] is True
    # 条件のそろう計算が手元にあれば、それを勧める
    add(conn, "sub_5d", _mol("C2H2", metal=False), -19.99, d_type="5D")
    res = compare.compute(conn, {"states": [state("0", a, s6), state("TS", t)]})
    assert "sub_5d" in check(res, "化学種の選び方")["detail"]
    s5 = "Model/sub_5d"
    labels = [c["label"] for c in compare.compute(conn, {"states": [state("0", a, s5), state("TS", t)]})["checks"]]
    assert "d 関数の数" not in labels
    # d 関数を持たない基底では関係ない
    conn.execute("UPDATE calculations SET basis_map=? WHERE name='sub'", (json.dumps({"*": "6-31g"}),))
    row = conn.execute("SELECT * FROM calculations WHERE name='sub'").fetchone()
    assert compare.d_type(row) is None


def test_auto_diagram_prefers_the_same_d_functions(conn):
    """小さい分子に 5D と 6D の計算があれば、G の低い 6D ではなく、錯体と同じ 5D のほうを自動の図に使うこと。"""
    add(conn, "A", _mol("NMe", "PH3", "PH3"), -100.0, d_type="5D")
    add(conn, "TS", _mol("NMe", "PH3", "C2H2"), -79.95, ts=True, d_type="5D")
    add(conn, "PH3", _mol("PH3", metal=False), -40.0, d_type="5D")
    add(conn, "ace_6d", _mol("C2H2", metal=False), -20.01, d_type="6D")
    used = lambda: {k for s in find_systems(conn) for st in s["spec"]["states"] for k in st["calcs"]}
    assert "Model/ace_6d" in used()  # ほかになければ 6D のものでも図は作る（条件チェックで知らせる）
    add(conn, "ace_5d", _mol("C2H2", metal=False), -20.0, d_type="5D")
    assert "Model/ace_5d" in used() and "Model/ace_6d" not in used()


def test_checks_use_the_forces_of_the_freq(conn):
    ok = {"flags": [True, True, False, False], "max_force": 0.0001, "predicted": -1e-7}
    ng = {"flags": [False, True, False, False], "max_force": 0.0015, "predicted": -1.9e-4}
    a = add(conn, "A", _mol("NMe", "PH3"), -100.0, detail_json=json.dumps({"freq_conv": ok}))
    b = add(conn, "B", _mol("NMe", "PH3"), -100.0, detail_json=json.dumps({"freq_conv": ng}))
    c = check(compare.compute(conn, {"states": [state("0", a), state("1", b)]}), "構造の収束")
    assert c["ok"] is False and c["detail"].startswith("B は") and "0.001500" in c["detail"] and "0.12 kcal/mol" in c["detail"]
    assert "構造の収束" not in [c["label"] for c in compare.compute(conn, {"states": [state("0", a)]})["checks"]]


def test_spin_pair_has_delta_g_when_both_have_freq(conn):
    mol = _mol("NMe", "PH3")
    add(conn, "s", mol, -100.02, e_scf=-100.00)
    add(conn, "t", mol, None, e_scf=-99.98, multiplicity=3)
    assert compare.spin_pairs(conn)[0]["delta_g"] is None
    conn.execute("UPDATE calculations SET g=-100.01 WHERE name='t'")
    p = compare.spin_pairs(conn)[0]
    assert abs(p["delta_g"] - 0.01 * KCAL) < 1e-6 and abs(p["delta"] - 0.02 * KCAL) < 1e-6


def test_spin_contamination_uses_the_value_before_annihilation():
    from backend.model.summary import cautions
    c = {"key": "a", "multiplicity": 1, "s2_before": 1.0163, "s2_after": 0.05, "job_types": []}
    assert any("1.0163" in x for x in cautions(c, []))
    assert not cautions({**c, "s2_before": 0.0, "s2_after": 0.0}, [])


def test_older_index_gets_the_new_columns(tmp_path):
    p = tmp_path / "old.sqlite"
    c = db.connect(tmp_path, p)
    c.execute("ALTER TABLE calculations DROP COLUMN d_type")
    c.execute("ALTER TABLE nics_points DROP COLUMN axis")
    c.commit()
    c.close()
    c = db.connect(tmp_path, p)
    assert "d_type" in {r[1] for r in c.execute("PRAGMA table_info(calculations)")}
    assert "axis" in {r[1] for r in c.execute("PRAGMA table_info(nics_points)")}
