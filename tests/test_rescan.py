"""再スキャンのとき、選んでいる計算の番号・前に読んだ内容・書いたメモが保たれるかのテスト（合成データ）。"""
import json
import os
import threading

import pytest

from backend.model import assemble, db
from backend.model.groups import auto_groups
from backend.scan import plan, scan, walk

GEOM = """                         Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.119000
      2          1           0        0.000000    0.761000   -0.476000
      3          1           0        0.000000   -0.761000   -0.476000
 ---------------------------------------------------------------------
"""


def log(route="#p b3lyp/6-31g(d) opt freq", e=-76.4, charge=0, mult=1):
    dash = " " + "-" * 70 + "\n"
    return (f" Entering Gaussian System, Link 0=g16\n{dash} {route}\n{dash} Charge =  {charge} Multiplicity = {mult}\n{GEOM}"
            f" SCF Done:  E(RB3LYP) =  {e:.8f}     A.U. after   10 cycles\n"
            " Normal termination of Gaussian 16 at Mon Dec  1 10:00:00 2025.\n")


def com(route="#p b3lyp/6-31g(d) opt freq", chk="", oldchk="", charge=0, mult=1, atoms=True):
    head = (f"%oldchk={oldchk}\n" if oldchk else "") + (f"%chk={chk}\n" if chk else "")
    geo = "O 0.0 0.0 0.119\nH 0.0 0.761 -0.476\nH 0.0 -0.761 -0.476\n" if atoms else ""
    return f"{head}{route}\n\nt\n\n{charge} {mult}\n{geo}\n"


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "calc"
    (root / "a").mkdir(parents=True)
    conn = db.connect(root, tmp_path / "idx.sqlite")

    def put(name, text):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p
    return root, conn, put


def ids(conn):
    return {r["key"]: r["id"] for r in conn.execute("SELECT key, id FROM calculations")}


def row(conn, name):
    r = conn.execute("SELECT * FROM calculations WHERE name=?", (name,)).fetchone()
    return {**dict(r), "detail": json.loads(r["detail_json"])}


def test_ids_stay_on_the_same_calculation(folder):
    """前に並ぶ計算が増えても減っても、同じ計算は同じ番号のまま。消えた計算の番号を、別の計算に使い回さないこと。"""
    root, conn, put = folder
    for n in ("m", "n", "z"):
        put(f"a/{n}.log", log())
    scan(conn, root)
    first = ids(conn)
    put("a/b.log", log())  # 名前順でいちばん前に入る
    scan(conn, root)
    second = ids(conn)
    assert {k: second[k] for k in first} == first and second["a/b"] not in first.values()
    (root / "a" / "z.log").unlink()  # いちばん大きい番号の計算も消してみる
    (root / "a" / "b.log").unlink()
    scan(conn, root)
    put("a/c.log", log())
    scan(conn, root)
    third = ids(conn)
    assert {k: third[k] for k in ("a/m", "a/n")} == {k: first[k] for k in ("a/m", "a/n")}
    assert third["a/c"] not in {*first.values(), *second.values()}


def test_group_id_survives_confirm_and_move(folder):
    """グループを確定しても、計算を 1 つだけ別のグループに移しても、ほかの計算はついて行かず、グループの番号も変わらないこと。"""
    from backend.api_core import build_routes
    root, conn, put = folder
    for n, q in (("aa_opt", 0), ("aa_2", 0), ("bb_opt", 1), ("cc_opt", -1)):
        put(f"a/{n}.log", log(charge=q))
    scan(conn, root)

    class St:
        scanning, progress, last_error, root_label = False, None, None, "calc"
    st = St()
    st.conn, st.root, st.lock = conn, root, threading.RLock()
    r = build_routes(st)
    of = lambda: {x["key"]: x["group_id"] for x in conn.execute("SELECT key, group_id FROM calculations")}
    before = of()
    gid = before["a/cc_opt"]
    assert len(set(before.values())) == 3
    assert r.dispatch("POST", "/api/groups/confirm", {}, {"group_id": gid, "name": ""})["group_id"] == gid
    assert of() == before
    new = r.dispatch("POST", "/api/groups/move", {}, {"calc_key": "a/aa_2", "new_group_name": "別の分子"})["group_id"]
    after = of()
    assert new not in before.values() and after == {**before, "a/aa_2": new}
    # あとから増えた計算は、残った仲間・確定したグループの仲間に入る
    put("a/aa_3.log", log(charge=0))
    put("a/cc_2.log", log(charge=-1))
    scan(conn, root)
    assert of() == {**after, "a/aa_3": before["a/aa_opt"], "a/cc_2": gid}


def test_summary_names_the_calculation(folder):
    """要約の主語は、その計算の名前。推定のグループの名前（仲間の別の計算から付けたもの）で呼ばないこと。"""
    root, conn, put = folder
    for n in ("mol_TS", "mol_TS_RE", "mol_TS2"):
        put(f"a/{n}.log", log())
    scan(conn, root)
    assert len({r["group_id"] for r in conn.execute("SELECT group_id FROM calculations")}) == 1
    for n in ("mol_TS", "mol_TS_RE", "mol_TS2"):
        assert row(conn, n)["summary"].startswith(f"{n}（電荷 0・一重項）を ")
    # ユーザーが確定したグループの名前は、分子名として添える
    ug = conn.execute("INSERT INTO user_groups(name, confirmed, created_at) VALUES ('錯体A', 1, 0)").lastrowid
    conn.executemany("INSERT INTO group_assign VALUES (?, ?)", [(k, ug) for k in ids(conn)])
    assemble.build(conn, root)
    assert row(conn, "mol_TS_RE")["summary"].startswith("mol_TS_RE（錯体A、電荷 0・一重項）を ")


def test_reason_of_an_automatic_group():
    """まとめた理由は、本当に使った理由だけを書くこと（系譜がないのに「系譜でつながる」と出さない）。"""
    def c(name, formula="C6H6", t=0):
        return {"key": name, "name": name, "formula": formula, "charge": 0, "is_copy": False, "sort_time": t}

    def rules(calcs, edges=()):
        return {g["name"]: g["rule"] for g in auto_groups(calcs, list(edges))}

    link = {"kind": "oldchk", "parent": "ring", "child": "prod", "decision": None}
    pair = [c("ring", t=1), c("prod", t=2)]
    assert rules(pair) == {"ring": "組成式と電荷が同じ"}
    assert rules([c("ring", t=1), c("prod", "C6H8", t=2)], [link]) == {"ring": "系譜（%oldchk など）でつながる"}
    assert rules(pair, [{**link, "decision": "rejected"}])["ring"] == "組成式と電荷が同じ"
    assert rules([c("ts_1"), c("ts_2", "C6H8")]) == {"ts": "名前の系列が同じ"}
    assert rules([c("ring")]) == {"ring": "1件のみ"}


def test_failed_rebuild_keeps_the_previous_tables(folder, monkeypatch):
    """まとめ直しの途中で失敗しても、前の表が残り、空の画面にならないこと。"""
    root, conn, put = folder
    put("a/x.log", log())
    scan(conn, root)
    before = ids(conn)
    put("a/y.log", log())

    def boom(*a, **k):
        raise RuntimeError("途中で失敗")
    with monkeypatch.context() as m:
        m.setattr(assemble, "build_summary", boom)
        with pytest.raises(RuntimeError):
            scan(conn, root)
    assert ids(conn) == before
    assert not conn.in_transaction
    scan(conn, root)
    assert set(ids(conn)) == {"a/x", "a/y"}


def test_missing_folder_does_not_empty_the_index(folder):
    """外付けドライブを外したなどでフォルダが見つからないときは、計算が全部消えたことにしないで、知らせること。"""
    root, conn, put = folder
    put("a/x.log", log())
    scan(conn, root)
    root.rename(root.with_name("moved"))
    with pytest.raises(FileNotFoundError):
        scan(conn, root)
    assert set(ids(conn)) == {"a/x"}


def test_unreadable_file_keeps_the_last_result(folder, monkeypatch):
    """使用中などで開けなかった log は、前に読んだ値を残し、次の再スキャンで（ファイルが同じでも）読み直すこと。"""
    from backend import scan as scan_mod
    root, conn, put = folder
    p = put("a/x.log", log(e=-76.4))
    scan(conn, root)
    p.write_text(log(e=-76.5), encoding="utf-8")
    os.utime(p, (1, 1))

    def locked(path):
        raise PermissionError(13, "ほかのプロセスが使用中", str(path))
    with monkeypatch.context() as m:
        m.setitem(scan_mod.PARSERS, ".log", locked)
        assert scan(conn, root)["n_errors"] == 1
    assert row(conn, "x")["e_scf"] == -76.4
    assert plan(conn, walk(root))["parse"] == ["a/x.log"]
    st = scan(conn, root)
    assert st["n_parsed"] == 1 and st["n_errors"] == 0 and row(conn, "x")["e_scf"] == -76.5
    assert scan(conn, root)["n_parsed"] == 0


def test_files_are_provided_one_at_a_time(folder):
    """ブラウザ版：読むファイルを直前に置き、読んだらすぐ片づける。置けなかったファイルがあっても止まらないこと。"""
    from backend import web_entry
    root, conn, put = folder
    texts = {f"a/{n}.log": log(e=-76.0 - i) for i, n in enumerate("xyz")}
    for k, t in texts.items():
        put(k, t)
    entries = walk(root)
    work = root.with_name("mem")
    work.mkdir()
    here = []

    def provide(path):
        if path == "a/y.log":
            raise RuntimeError("NotReadableError")
        q = work / path
        q.parent.mkdir(exist_ok=True)
        q.write_text(texts[path], encoding="utf-8")
        here.append(path)
        assert len(here) == 1

    def release(path):
        if path in here:
            here.remove(path)
            (work / path).unlink()

    def put_file(path):  # web_entry.scan_json と同じく、置く側の失敗を OSError にする
        try:
            provide(path)
        except RuntimeError as e:
            raise OSError(str(e)) from None
    st = scan(conn, work, found=entries, hashes={}, provide=put_file, release=release)
    assert st["n_parsed"] == 3 and st["n_errors"] == 1 and not here
    assert row(conn, "x")["e_scf"] == -76.0 and row(conn, "z")["e_scf"] == -78.0
    assert web_entry.scan_json.__defaults__ == (None, None)


# ---- log と .com の食い違い、chk からの引き継ぎ ----

def test_log_conditions_win_over_edited_com(folder):
    """計算したあとに .com を書き換えても、値と一緒に出す条件は実際に計算した log のものにして、違いを知らせること。"""
    root, conn, put = folder
    put("a/x.com", com("#p m06l/6-31g(d) opt freq scrf=(cpcm,solvent=water)", charge=1, mult=2))
    put("a/x.log", log("#p b3lyp/6-31g(d) opt freq scrf=(cpcm,solvent=benzene)"))
    put("a/same.com", com("#p b3lyp/6-31g(d)  Opt Freq"))
    put("a/same.log", log("#p b3lyp/6-31g(d) opt freq"))
    scan(conn, root)
    r = row(conn, "x")
    assert (r["method"], r["solvent"], r["charge"], r["multiplicity"]) == ("b3lyp", "benzene", 0, 1)
    note = r["detail"]["input_note"]
    assert all(w in note for w in ("汎関数", "溶媒", "電荷・多重度")) and "分散補正" not in note
    assert row(conn, "same")["detail"]["input_note"] is None


def test_conditions_of_a_log_without_values(folder):
    """入力の誤りで止まって値のない log では、直したあとの .com の条件を出して、log が古い入力のものだと知らせること。"""
    root, conn, put = folder
    dash = " " + "-" * 70 + "\n"
    put("a/x.com", com("#p m06l/6-31g(d) opt scrf=(cpcm,solvent=benzene)", charge=1, mult=2))
    put("a/x.log", f" Entering Gaussian System, Link 0=g16\n{dash} #p opt [[1.0 2.0] solvent=benzene\n{dash}"
        " QPErr --- A syntax error was detected in the input line.\n"
        " Error termination via Lnk1e in /g16/l1.exe at Mon Dec  1 10:00:00 2025.\n")
    scan(conn, root)
    r = row(conn, "x")
    assert (r["status"], r["method"], r["solvent"], r["charge"], r["multiplicity"]) == ("error", "m06l", "benzene", 1, 2)
    assert "値が出る前に止まった" in r["detail"]["input_note"]


def test_note_when_the_log_lacks_later_jobs(folder):
    """--Link1-- でつないだ入力のうち、log に最初の計算しかなければ知らせること。"""
    root, conn, put = folder
    two = com("#p b3lyp/6-31g(d) opt=modredundant") + "--Link1--\n" + com("#p b3lyp/6-31g(d) opt=ts freq geom=check", atoms=False)
    first, second = log("#p b3lyp/6-31g(d) opt=modredundant"), log("#p b3lyp/6-31g(d) opt=ts freq geom=check")
    put("a/half.com", two)
    put("a/half.log", first)
    put("a/full.com", two)
    put("a/full.log", first + second)
    scan(conn, root)
    assert "計算が 2 つ" in row(conn, "half")["detail"]["input_note"] and "1 つ目まで" in row(conn, "half")["detail"]["input_note"]
    assert row(conn, "full")["detail"]["input_note"] is None


def test_conditions_inherited_from_chk(folder):
    """scrf=check・chkbasis は、%oldchk でつながる親の計算の溶媒と基底を使い、親がなければ「不明」と書くこと。"""
    root, conn, put = folder
    route = "#p b3lyp/chkbasis geom=check guess=read scrf=check nmr"
    put("a/opt.com", com("#p b3lyp/6-311+g(d,p) opt scrf=(cpcm,solvent=benzene)", chk="opt.chk"))
    put("a/opt.log", log("#p b3lyp/6-311+g(d,p) opt scrf=(cpcm,solvent=benzene)"))
    put("a/child.com", com(route, chk="child.chk", oldchk="opt.chk", atoms=False))
    put("a/grand.com", com(route, chk="grand.chk", oldchk="child.chk", atoms=False))
    put("a/alone.com", com(route, chk="alone.chk", oldchk="lost.chk", atoms=False))
    scan(conn, root)
    p = row(conn, "opt")
    for n in ("child", "grand"):
        r = row(conn, n)
        assert (r["solvent_model"], r["solvent"], r["main_basis"]) == (p["solvent_model"], p["solvent"], p["main_basis"]) == \
            ("CPCM", "benzene", "6-311+G(d,p)"), n
    r = row(conn, "alone")
    assert "不明" in r["solvent"] and "不明" in r["main_basis"]
