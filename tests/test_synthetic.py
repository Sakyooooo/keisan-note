"""実データなしで動く最小のテスト（合成した小さな計算フォルダを使う）。

実データを使う受け入れテスト（test_model.py / test_parsers.py）は手元だけに置き、公開リポジトリには入れない。
"""
import os
from pathlib import Path

COM = """%chk=water_opt.chk
%nprocshared=4
#p b3lyp/6-31g(d) opt freq scrf=(cpcm,solvent=water) empiricaldispersion=gd3

water opt

0 1
O   0.000000   0.000000   0.117300
H   0.000000   0.757200  -0.469200
H   0.000000  -0.757200  -0.469200

"""

LOG = """ Entering Gaussian System, Link 0=g16
 #p b3lyp/6-31g(d) opt freq scrf=(cpcm,solvent=water) empiricaldispersion=gd3
 ----------------------------------------------------------------------
 Stoichiometry    H2O
 Charge =  0 Multiplicity = 1
 SCF Done:  E(RB3LYP) =  -76.4089533     A.U. after   10 cycles
                          Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.119000
      2          1           0        0.000000    0.761000   -0.476000
      3          1           0        0.000000   -0.761000   -0.476000
 ---------------------------------------------------------------------
 Normal termination of Gaussian 16 at Mon Dec  1 10:00:00 2025.
"""

SH = """#!/bin/bash
#PBS -q SQUID
#PBS -l elapstim_req=01:00:00
cd $PBS_O_WORKDIR
g16 < water_opt.com > water_opt.log
formchk water_opt.chk
"""


def make(tmp: Path) -> Path:
    root = tmp / "calc"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "water_opt.com").write_text(COM.replace("\n", "\r\n"), encoding="utf-8")
    (root / "sub" / "water_opt.log").write_text(LOG, encoding="utf-8")
    (root / "sub" / "water_opt.sh").write_text(SH, encoding="utf-8")
    (root / "sub" / "broken.log").write_text(" Entering Gaussian System\n SCF Done:  E(RB3LYP) =  -1.0", encoding="utf-8")
    return root


def snapshot(root: Path):
    return {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")}


def test_scan_and_api(tmp_path):
    from backend.api_core import build_routes
    from backend.model.db import connect
    from backend.scan import scan

    root = make(tmp_path)
    before = snapshot(root)
    conn = connect(root, tmp_path / "idx.sqlite")
    stats = scan(conn, root)
    assert stats["n_files"] == 4
    assert snapshot(root) == before, "読み込むフォルダを変更してはいけない"

    c = conn.execute("SELECT * FROM calculations WHERE name='water_opt'").fetchone()
    assert c["status"] == "normal" and c["method"] == "b3lyp" and c["formula"] == "H2O"
    assert abs(c["e_scf"] - (-76.4089533)) < 1e-7
    b = conn.execute("SELECT * FROM calculations WHERE name='broken'").fetchone()
    assert b["status"] == "incomplete"

    class St:
        pass
    st = St()
    st.conn, st.root, st.root_label = conn, root, "calc"
    st.scanning, st.progress, st.last_error = False, None, None
    import threading
    st.lock = threading.RLock()
    r = build_routes(st)
    assert r.dispatch("GET", "/api/status")["n_files"] == 4
    assert r.dispatch("GET", "/api/search", {"q": "water"})
    assert r.dispatch("GET", f"/api/calcs/{c['id']}")["summary"]

    # フォルダの一覧：グループのフォルダごとに、代表の計算と状態の内訳
    gs = r.dispatch("GET", "/api/groups")
    dirs = {g["folder"] for g in gs}
    seen = 0
    for d in dirs:
        f = r.dispatch("GET", "/api/folder", {"dir": d})
        assert f["dir"] == d
        for g in f["groups"]:
            seen += 1
            assert sum(g["counts"].values()) == g["n"]
            assert g["rep"] is None or g["rep"]["id"]
    assert seen == len(gs)
    w = next(g for d in dirs for g in r.dispatch("GET", "/api/folder", {"dir": d})["groups"]
             if any(x["name"] == "water_opt" for x in r.dispatch("GET", f"/api/groups/{g['id']}")["rows"]))
    assert w["rep"]["status"] == "normal"
    assert r.dispatch("GET", "/api/folder", {"dir": "no/such/dir"})["groups"] == []

    st2 = scan(conn, root)
    assert st2["n_parsed"] == 0


def test_web_entry_scan(tmp_path):
    """ブラウザ版と同じ手順（ファイル一覧を外から渡す）でも同じ結果になる。"""
    from backend import web_entry
    import json

    root = make(tmp_path)
    web_entry.DATA = root
    web_entry.open_db(str(tmp_path / "w.sqlite"), "calc")
    web_entry._st.root = root
    entries = [{"path": p.relative_to(root).as_posix(), "size": p.stat().st_size, "mtime": p.stat().st_mtime}
               for p in root.rglob("*") if p.is_file()]
    plan = json.loads(web_entry.plan_json(json.dumps(entries)))
    assert len(plan["parse"]) == 4
    stats = json.loads(web_entry.scan_json(json.dumps(entries), "{}"))
    assert stats["n_files"] == 4
    res = json.loads(web_entry.api("GET", "/api/groups", "{}", ""))
    assert res["status"] == 200 and res["body"]
    os.environ.pop("KEISAN_NOTE_WEB", None)


def test_open_shell_orbital_names():
    """三重項（α 338・β 336、MO 2182 個）の cube 番号から SOMO・β 軌道を正しく名付ける。"""
    from backend.api_core import _mo_info
    orb = {"n_alpha": 338, "n_beta": 336, "n_mo": 2182, "open_shell": True, "unrestricted": True}
    short = {m: _mo_info(m, 338, orb)["short"] for m in (336, 337, 338, 339, 2518, 2519)}
    assert short == {336: "α HOMO−2", 337: "SOMO1", 338: "SOMO2", 339: "α LUMO", 2518: "β HOMO", 2519: "β LUMO"}
    assert _mo_info(52, 52, {"n_alpha": 52, "n_beta": 52, "n_mo": 300, "open_shell": False, "unrestricted": False})["short"] == "HOMO"
    assert _mo_info(53, 52, None)["short"] == "LUMO"
    # 二重項（制限開殻）は SOMO が 1 つ
    assert _mo_info(170, 170, {"n_alpha": 170, "n_beta": 169, "n_mo": 500, "open_shell": True, "unrestricted": False})["short"] == "SOMO"


def test_log_electron_counts(tmp_path):
    from backend.parsers.log import parse_log
    p = tmp_path / "t.log"
    p.write_text(" Entering Gaussian System\n    338 alpha electrons      336 beta electrons\n"
                 " NBasis=  2204 RedAO= T EigKep=  1.00D-06  NBF=  2204\n NBsUse=  2182 1.00D-06 EigRej=  9.9D-07 NBFU=  2182\n",
                 encoding="utf-8")
    r = parse_log(p)
    assert (r["n_alpha"], r["n_beta"], r["n_mo"]) == (338, 336, 2182)


# ---- エネルギー図の自動作成（合成した小さな錯体で） ----

def _frag(kind, x0):
    """x0 だけずらした小さな配位子・基質の原子（結合は水素以外の原子どうしだけ判定に使う）"""
    me = lambda x: [("C", x, 0, 0), ("H", x + 0.36, 1.03, 0), ("H", x + 0.36, -0.51, 0.89), ("H", x + 0.36, -0.51, -0.89)]
    if kind == "NMe":
        return [("N", x0, 0, 0)] + me(x0 + 1.47)
    if kind == "NH":
        return [("N", x0, 0, 0), ("H", x0 + 1.01, 0, 0)]
    if kind == "PH3":
        return [("P", x0, 0, 0), ("H", x0 + 1.42, 0, 0), ("H", x0 - 0.47, 1.34, 0), ("H", x0 - 0.47, -0.67, 1.16)]
    if kind == "C2H2":
        return [("H", x0 - 1.06, 0, 0), ("C", x0, 0, 0), ("C", x0 + 1.20, 0, 0), ("H", x0 + 2.26, 0, 0)]
    if kind == "C3H4":
        return [("H", x0 - 1.06, 0, 0), ("C", x0, 0, 0), ("C", x0 + 1.20, 0, 0)] + me(x0 + 2.66)
    if kind == "NMeC2H2":  # N–C 結合ができたあと（N に CH3 と CH=CH がつく）
        return [("N", x0, 0, 0)] + me(x0 + 1.47) + [("C", x0 - 1.38, 0, 0), ("H", x0 - 1.9, 0.9, 0),
                                                    ("C", x0 - 2.1, -1.1, 0), ("H", x0 - 3.15, -1.0, 0)]
    raise ValueError(kind)


def _mol(*frags, metal=True):
    atoms = [("W", 0.0, 0.0, 0.0)] if metal else []
    for i, f in enumerate(frags):
        atoms += [(e, x, y + 4.0 * (i + 1) * (1 if metal else 0), z) for e, x, y, z in _frag(f, 0.0)]
    return atoms


def _insert(conn, name, atoms, g, ts=False, folder="Model"):
    import json
    from collections import Counter
    from backend.model.compare import _formula_str
    formula = _formula_str(Counter(a[0] for a in atoms))
    sj = json.dumps([{"el": e, "x": x, "y": y, "z": z} for e, x, y, z in atoms])
    jt = json.dumps(["opt", "ts", "freq"] if ts else ["opt", "freq"])
    conn.execute(
        "INSERT INTO calculations(key, name, display_name, dir, job_types, method, main_basis, solvent_model, solvent,"
        " dispersion, charge, multiplicity, status, n_atoms, formula, g, n_imag, structure_json, sort_time)"
        " VALUES (?,?,?,?,?, 'm06l','6-31g(d)','cpcm','benzene','gd3', 0, 1, 'normal', ?, ?, ?, ?, ?, ?)",
        (f"{folder}/{name}", name, name, folder, jt, len(atoms), formula, g, 1 if ts else 0, sj, len(name)))


def test_auto_systems_ligand_exchange(tmp_path):
    """A + アルキン → TS + 配位子 の反応が置換基違い・基質違いごとに分かれて見つかり、
    組成がたまたま合うだけの組み合わせ（アルキンの入れ替え・異性体の取り違え）は出ないこと。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _insert(conn, "A_Me", _mol("NMe", "PH3", "PH3", "PH3"), -100.0)
    _insert(conn, "A_H", _mol("NH", "PH3", "PH3", "PH3"), -60.0)
    # NMe + C2H2 と NH + C3H4 は同じ組成（異性体）。別の反応として分かれること
    _insert(conn, "TS_Me_ace", _mol("NMe", "PH3", "PH3", "C2H2"), -79.94, ts=True)
    _insert(conn, "TS_H_pro", _mol("NH", "PH3", "PH3", "C3H4"), -79.95, ts=True)
    _insert(conn, "TS_Me_pro", _mol("NMe", "PH3", "PH3", "C3H4"), -119.94, ts=True)
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "pro", _mol("C3H4", metal=False), -60.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    _insert(conn, "PH3_conf2", _mol("PH3", metal=False)[::-1], -40.01, folder="Small")  # 配座違い：G の低い方を使う
    conn.commit()
    systems = find_systems(conn)
    got = {frozenset(s["label"] for s in sy["spec"]["states"]) for sy in systems}
    want = {
        frozenset({"A_Me + ace", "TS_Me_ace + PH3_conf2"}),
        frozenset({"A_H + pro", "TS_H_pro + PH3_conf2"}),
        frozenset({"A_Me + pro", "TS_Me_pro + PH3_conf2"}),
    }
    assert want <= got, got
    for sy in systems:
        labels = [s["label"] for s in sy["spec"]["states"]]
        # TS どうしでアルキンを入れ替えただけの状態（TS_Me_ace + pro ＝ TS_Me_pro + ace）は反応系にしない
        assert not all(lb.startswith("TS_") for lb in labels), labels
        # 異性体の取り違え（A_Me + ace と A_H + pro が同じ図）がない
        assert not ({"A_Me + ace", "A_H + pro"} <= set(labels)), labels
        # 出発状態が基準（最初の状態）
        assert labels[0].startswith("A_"), labels


def test_screening_rows(tmp_path):
    """出発状態 → TS だけの反応は screen の印がつき、TS ごとに ΔG‡ の行になること。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems, screening_rows
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _insert(conn, "A_Me", _mol("NMe", "PH3", "PH3", "PH3"), -100.0)
    _insert(conn, "TS_Me_ace", _mol("NMe", "PH3", "PH3", "C2H2"), -79.95, ts=True)
    flip = _mol("NMe", "C2H2", "PH3", "PH3")  # 基質の位置が違う TS（同じ構造の再計算ではない）
    _insert(conn, "TS_Me_ace_flip", flip, -79.94, ts=True)
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    conn.commit()
    sys_ = [s for s in find_systems(conn) if s.get("screen")]
    assert len(sys_) == 1 and sys_[0]["screen"]["folder"] == "Model"
    assert not any("TS の手前" in m for m in sys_[0]["missing"])
    rows = screening_rows(conn, sys_[0])
    assert sorted(r["ts"] for r in rows) == ["TS_Me_ace", "TS_Me_ace_flip"]
    r = min(rows, key=lambda r: r["dG"])
    assert r["complex"] == "A_Me" and r["substrates"] == ["ace"] and r["leaving"] == ["PH3"]
    assert abs(r["dG"] - 0.05 * 627.5095) < 0.01  # 化学種の数は同じなので 1 M 補正は 0


def test_auto_dissociated_state_last(tmp_path):
    """生成物から錯体の部分が外れた状態は、出発状態と組成が同じでも図の最後に並ぶこと。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    P4 = ("PH3", "PH3", "PH3", "PH3")
    _insert(conn, "A", _mol("NMe", *P4), -100.0)
    _insert(conn, "TS", _mol("NMe", "C2H2", *P4[:3]), -79.95, ts=True)
    _insert(conn, "prod", _mol("NMeC2H2", *P4[:3]), -80.05)
    _insert(conn, "WP4", _mol(*P4), -60.0)
    _insert(conn, "org", _mol("NMeC2H2", metal=False), -60.1, folder="Small")
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    conn.commit()
    sy = [s for s in find_systems(conn) if any("TS" in st["label"] for st in s["spec"]["states"])]
    assert sy, find_systems(conn)
    labels = [st["label"] for st in sy[0]["spec"]["states"]]
    assert labels == ["A + ace", "TS + PH3", "prod + PH3", "WP4 + org"], labels


def test_screening_ignores_sibling_folder_fragment(tmp_path):
    """本計算のフォルダにある錯体の断片（モデル錯体から配位子が外れたものと同じ組成）が、
    横並びのスクリーニング用フォルダの反応に入り込まず、スクリーニングのままであること。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _insert(conn, "A_Me", _mol("NMe", "PH3", "PH3", "PH3"), -100.0, folder="Sys/Screen")
    _insert(conn, "TS_Me_ace", _mol("NMe", "PH3", "PH3", "C2H2"), -79.95, ts=True, folder="Sys/Screen")
    _insert(conn, "frag", _mol("NMe", "PH3", "PH3"), -59.9, folder="Sys/Main")
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    conn.commit()
    ss = find_systems(conn)
    assert not any("frag" in st["label"] for s in ss for st in s["spec"]["states"]), ss
    scr = [s for s in ss if s.get("screen")]
    assert len(scr) == 1 and scr[0]["screen"]["folder"] == "Sys/Screen"
    assert not [s for s in ss if not s.get("screen")]



def test_finished_diagram_snapshot(tmp_path):
    """完成形として保存すると、そのときの値が記録され、作業中の保存では完成形の印と値が変わらないこと。"""
    from backend.model import db, compare
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _insert(conn, "A", _mol("NMe", "PH3", "PH3", "PH3"), -100.0)
    _insert(conn, "TS", _mol("NMe", "PH3", "PH3", "C2H2"), -79.95, ts=True)
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    conn.commit()
    spec = {"qty": "G", "std1M": True, "states": [{"label": "A + ace", "calcs": ["Model/A", "Small/ace"]},
                                                  {"label": "TS + PH3", "calcs": ["Model/TS", "Small/PH3"]}]}
    did = compare.save_diagram(conn, None, "図", spec)
    d = compare.get_diagram(conn, did)
    assert not d["finished"] and d["snapshot"] is None
    compare.save_diagram(conn, did, "図", spec, finished=True)
    d = compare.get_diagram(conn, did)
    assert d["finished"] and d["saved_at"]
    assert abs(d["snapshot"]["states"][1]["rel"] - 0.05 * 627.5095) < 0.01
    assert d["snapshot"]["states"][0]["items"][0] == {"key": "Model/A", "value": -100.0}
    compare.save_diagram(conn, did, "図2", spec)  # 作業中の保存（finished を指定しない）
    d = compare.get_diagram(conn, did)
    assert d["finished"] and d["title"] == "図2" and d["snapshot"]["states"][1]["rel"] is not None
    compare.save_diagram(conn, did, "図2", spec, finished=False)
    assert not compare.get_diagram(conn, did)["finished"]
    assert [x["id"] for x in compare.list_diagrams(conn) if x["id"] == did]


def _two_ts_system(conn):
    P4 = ("PH3", "PH3", "PH3", "PH3")
    _insert(conn, "A", _mol("NMe", *P4), -100.0)
    _insert(conn, "TS", _mol("NMe", "C2H2", *P4[:3]), -79.95, ts=True)
    _insert(conn, "TS_flip", _mol("NMe", *P4[:2], "C2H2", "PH3"), -79.90, ts=True)  # 別の向きの TS
    _insert(conn, "prod", _mol("NMeC2H2", *P4[:3]), -80.05)
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    _insert(conn, "PH3_b", _mol("PH3", metal=False)[::-1], -39.99, folder="Small")  # G の高い配座
    conn.commit()


def test_auto_feedback(tmp_path):
    """「この反応は違う」「この段は要らない」「この計算を使う」を覚えて、次に探すときにも使うこと。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems
    from backend.model.autofeedback import add_feedback, delete_feedback, list_feedback
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _two_ts_system(conn)
    main = lambda: next(s for s in find_systems(conn) if any("prod" in st["label"] for st in s["spec"]["states"]))
    sy = main()
    labels = [st["label"] for st in sy["spec"]["states"]]
    assert "TS + PH3" in labels and "TS_flip + PH3" in labels, labels
    assert len(sy["state_ids"]) == len(labels) == len(sy["alts"]) == len(sy["state_ok"])
    # PH3 の候補は 2 つ（G の低い順）
    i = labels.index("TS + PH3")
    assert [c["name"] for c in sy["alts"][i][1]] == ["PH3", "PH3_b"]
    # この段は要らない
    add_feedback(conn, "drop_state", sy["key"], {"state_id": sy["state_ids"][labels.index("TS_flip + PH3")]})
    sy = main()
    assert [st["label"] for st in sy["spec"]["states"]] == ["A + ace", "TS + PH3", "prod + PH3"]
    assert sy["dropped"] == 1 and sy["n_states"] == 3
    # この計算を使う（配位子は G の高い配座を使う）
    add_feedback(conn, "pin", sy["key"], {"key": "Small/PH3_b"})
    sy = main()
    assert [st["label"] for st in sy["spec"]["states"]] == ["A + ace", "TS + PH3_b", "prod + PH3_b"]
    # この反応は違う → 隠した反応（最後に並ぶ）
    add_feedback(conn, "hide", sy["key"], {})
    ss = find_systems(conn)
    assert main()["hidden"] and ss[-1]["hidden"]
    for f in list_feedback(conn):
        delete_feedback(conn, f["id"])
    sy = main()
    assert not sy["hidden"] and len(sy["spec"]["states"]) == 4


def test_auto_feedback_replace_ts(tmp_path):
    """付加体の段で別の計算を選ぶと、元の計算はその段から外れ、選んだ計算が使われること。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems
    from backend.model.autofeedback import add_feedback
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _two_ts_system(conn)
    sy = next(s for s in find_systems(conn) if any("prod" in st["label"] for st in s["spec"]["states"]))
    add_feedback(conn, "pin", sy["key"], {"key": "Model/TS_flip", "replaces": "Model/TS"})
    sy = next(s for s in find_systems(conn) if any("prod" in st["label"] for st in s["spec"]["states"]))
    labels = [st["label"] for st in sy["spec"]["states"]]
    assert "TS_flip + PH3" in labels and "TS + PH3" not in labels, labels


def test_check_finished(tmp_path):
    """完成形の図と自動の図を段ごとに比べ、一致・足りない段・余分な段・計算違いを出すこと。"""
    from backend.model import db, compare
    from backend.model.autodiagram import find_systems
    from backend.model.autofeedback import check_finished
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _two_ts_system(conn)
    st = lambda lb, *ks: {"label": lb, "calcs": list(ks)}
    same = [st("出発", "Model/A", "Small/ace"), st("TS", "Model/TS", "Small/PH3"),
            st("TS2", "Model/TS_flip", "Small/PH3"), st("生成物", "Model/prod", "Small/PH3")]
    d1 = compare.save_diagram(conn, None, "一致", {"qty": "G", "std1M": True, "states": same}, finished=True)
    # TS_flip の段がない・配位子の配座が違う
    other = [st("出発", "Model/A", "Small/ace"), st("TS", "Model/TS", "Small/PH3_b"), st("生成物", "Model/prod", "Small/PH3")]
    d2 = compare.save_diagram(conn, None, "違い", {"qty": "G", "std1M": True, "states": other}, finished=True)
    compare.save_diagram(conn, None, "作業中", {"qty": "G", "std1M": True, "states": other})
    res = check_finished(conn, find_systems(conn), compare.list_diagrams(conn))
    assert res["n_finished"] == 2 and res["n_match"] == 1
    by = {x["diagram_id"]: x for x in res["items"]}
    assert by[d1]["verdict"] == "match" and by[d1]["n_agree"] == 4
    x = by[d2]
    assert x["verdict"] == "diff" and x["missing"] == [] and x["extra"] == ["TS_flip + PH3"]
    assert x["calc_diff"] == [{"label": "TS", "finished": ["PH3_b"], "auto": ["PH3"]}]


def test_map_atoms_reordered_block():
    """原子の番号の並びをかたまりごと入れ替え、回転・平行移動した構造でも、元の原子に対応づけられること。"""
    import math
    import random
    from backend.model.atommap import map_atoms
    rnd = random.Random(1)
    els = ["W", "N", "P", "Cl"] + ["C"] * 30 + ["O"] * 6 + ["H"] * 40
    ref = []
    for e in els:
        while True:  # 原子どうしが近すぎないように置く
            p = (rnd.uniform(-6, 6), rnd.uniform(-6, 6), rnd.uniform(-6, 6))
            if all((p[0] - q["x"]) ** 2 + (p[1] - q["y"]) ** 2 + (p[2] - q["z"]) ** 2 > 1.0 for q in ref):
                break
        ref.append({"el": e, "x": p[0], "y": p[1], "z": p[2]})
    order = list(range(len(ref)))
    order = order[:10] + order[25:40] + order[10:25] + order[40:]  # 15 原子のかたまりを入れ替え
    c, s = math.cos(0.7), math.sin(0.7)
    moved = []
    for k in order:
        a = ref[k]
        jit = 0.05 if k == 1 else 0.0  # 反応で少し動いた原子
        moved.append({"el": a["el"], "x": c * a["x"] - s * a["y"] + 3 + jit, "y": s * a["x"] + c * a["y"] - 1, "z": a["z"] + 2})
    perm = map_atoms(ref, moved)
    assert perm is not None
    assert [order[j] for j in perm] == list(range(len(ref)))
    assert map_atoms(ref, list(ref)) == list(range(len(ref)))


def test_map_atoms_isomer_block_move():
    """配位子の位置を入れ替えた異性体（重ねても配位子の位置は合わない）でも、原子の並びがかたまりごとの
    入れ替えだけなら、結合のつながりから対応づけられること。"""
    from backend.model.atommap import map_atoms
    ref = [{"el": e, "x": x, "y": y, "z": z} for e, x, y, z in _mol("NMe", "PH3", "C3H4", "PH3")]
    # C3H4 と 2 つ目の PH3 の位置を入れ替えた異性体。原子の並びは C3H4 のかたまりを最後に回したもの
    other = [{"el": e, "x": x, "y": y, "z": z} for e, x, y, z in _mol("NMe", "PH3", "PH3", "C3H4")]
    perm = map_atoms(ref, other)
    assert perm is not None
    assert [other[j]["el"] for j in perm] == [a["el"] for a in ref]
    assert perm[10:17] == list(range(14, 21))  # C3H4 は最後のかたまり


def _two_site_system(conn, skip=()):
    """W が 2 つあり、同じ反応が 1 か所ずつ順に起こる合成の系。
    A（P 4 本）→ P が外れる → アルキンが付く → TS → N–C 結合 → W(PH3) が外れる → もう片方でも同じ反応"""
    far = lambda atoms, d: [(e, x + d, y, z) for e, x, y, z in atoms]
    site = lambda *f: far(_mol(*f), 30.0)                       # まだ反応していない側
    org = lambda d: far(_mol("NMeC2H2", metal=False), d)        # 反応し終わって W が外れた側
    full = site("NMe", "PH3", "PH3")
    main = [
        ("A", _mol("NMe", "PH3", "PH3") + full, -200.0, False),
        ("core", _mol("NMe", "PH3") + full, -159.98, False),
        ("precomplex", _mol("NMe", "C2H2", "PH3") + full, -179.97, False),
        ("TS", _mol("NMe", "PH3", "C2H2") + full, -179.93, True),
        ("prod", _mol("NMeC2H2", "PH3") + full, -180.00, False),
        ("half", org(0) + full, -120.0, False),
        ("half_core", org(0) + site("NMe", "PH3"), -79.98, False),
        ("half_precomplex", org(0) + site("NMe", "C2H2", "PH3"), -99.97, False),
        ("half_TS", org(0) + site("NMe", "PH3", "C2H2"), -99.93, True),
        ("half_prod", org(0) + site("NMeC2H2", "PH3"), -100.00, False),
        ("WP", _mol("PH3"), -59.97, False),
        ("WPace", _mol("PH3", "C2H2"), -80.05, False),
    ]
    for name, atoms, g, ts in main:
        if name not in skip:
            _insert(conn, name, atoms, g, ts=ts, folder="Sys" if name == "half" else "Sys/Main")  # 1 つ上のフォルダにある計算も使う
    _insert(conn, "bis", org(0) + org(30.0), -40.0, folder="Sys")
    _insert(conn, "ace", _mol("C2H2", metal=False), -20.0, folder="Small")
    _insert(conn, "PH3", _mol("PH3", metal=False), -40.0, folder="Small")
    conn.commit()


def test_auto_chain_two_sites(tmp_path):
    """片側ずつ 2 回続けて起こる反応が、足りない化学種を補って 1 つの図になること。"""
    from collections import Counter
    from backend.model import db
    from backend.model.autodiagram import find_systems
    from backend.model.compare import _formula_counts, compute
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _two_site_system(conn)
    ss = find_systems(conn)
    chain = [s for s in ss if s.get("chain")]
    assert len(chain) == 1 and chain[0]["chain"] == 2 and ss[0] is chain[0]
    sy = chain[0]
    assert [st["label"] for st in sy["spec"]["states"]] == [
        "A + ace", "core + PH3", "precomplex", "TS", "prod", "half + WP", "half + WPace",
        "half_core + PH3", "half_precomplex", "half_TS", "half_prod", "bis + WP", "bis + WPace"]
    assert sy["complete"] and sy["n_ready"] == sy["n_states"] == 13
    assert {len(sy[k]) for k in ("state_ids", "state_ok", "alts")} == {13}
    assert len(set(sy["state_ids"])) == 13
    # 反応で 2 分子、外れた W(PH3) が受け取る分で 2 分子、合わせて 4 分子のアルキンを使う
    calcs = [st["calcs"] for st in sy["spec"]["states"]]
    assert Counter(calcs[0]) == {"Sys/Main/A": 1, "Small/ace": 4}
    assert all(len(a) == len(c) for a, c in zip(sy["alts"], calcs))
    res = compute(conn, sy["spec"])
    comp = [sum((_formula_counts(it["formula"]) for it in s["items"]), Counter()) for s in res["states"]]
    assert all(c == comp[0] for c in comp)
    # 待っているだけの基質は構造を載せない
    assert sy["spec"]["states"][3]["hide"] == ["Small/PH3", "Small/ace"]
    # 反応に入る基質は、4 分子でも構造を 1 つだけ載せて数を付ける
    assert "hide" not in sy["spec"]["states"][0]
    assert [(x["name"], x["n"]) for x in res["states"][0]["structures"]] == [("A", 1), ("ace", 4)]
    # 1 回分ずつの図も 1 枚ずつ残り、余分な化学種を足しただけの図は出ない
    rest = [s for s in ss if not s.get("chain")]
    assert sorted(s["spec"]["states"][0]["label"] for s in rest) == ["A + ace", "half + ace"], [s["title"] for s in rest]


def test_auto_chain_needs_link(tmp_path):
    """つなぐ錯体（1 回目のあとに残る錯体）の計算がなければ、無理につながないこと。"""
    from backend.model import db
    from backend.model.autodiagram import find_systems
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _two_site_system(conn, skip=("half", "half_core"))
    assert not [s for s in find_systems(conn) if s.get("chain")]


def test_small_imag_of_optimization(tmp_path):
    """安定構造への最適化に残った 100 cm⁻¹ 未満の虚振動は数えず、TS の計算では 50 cm⁻¹ から数えること。"""
    from backend.model import db
    from backend.model.compare import _calc_rows
    conn = db.connect(tmp_path, tmp_path / "idx.sqlite")
    _insert(conn, "min", _mol("NMe", "PH3"), -1.0)
    _insert(conn, "ts", _mol("NMe", "PH3"), -1.0, ts=True)
    for name in ("min", "ts"):
        cid = conn.execute("SELECT id FROM calculations WHERE name=?", (name,)).fetchone()[0]
        conn.execute("UPDATE calculations SET n_imag=2 WHERE id=?", (cid,))
        conn.executemany("INSERT INTO frequencies(calc_id, idx, freq) VALUES (?,?,?)", [(cid, 0, -60.0), (cid, 1, -20.0)])
    rows = _calc_rows(conn, ["Model/min", "Model/ts"])
    assert rows["Model/min"]["n_imag"] == 0 and rows["Model/ts"]["n_imag"] == 1
