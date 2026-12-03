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
