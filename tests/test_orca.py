"""ORCA（6.x の書式）の合成ファイルでのテスト。実データは使わない。"""
from pathlib import Path

INP = """# water opt freq
! B3LYP D3BJ def2-SVP def2/J RIJCOSX Opt Freq CPCM(Water) TightSCF
%pal nprocs 4 end
%maxcore 2000
* xyz 0 1
O   0.000000   0.000000   0.117300
H   0.000000   0.757200  -0.469200
H   0.000000  -0.757200  -0.469200
*
"""

OUT = """
                                 *****************
                                 * O   R   C   A *
                                 *****************

                         Program Version 6.0.1 -   RELEASE  -

================================================================================
                                       INPUT FILE
================================================================================
NAME = water_orca.inp
|  1> # water opt freq
|  2> ! B3LYP D3BJ def2-SVP def2/J RIJCOSX Opt Freq CPCM(Water) TightSCF
|  3> %pal nprocs 4 end
|  4> %maxcore 2000
|  5> * xyz 0 1
|  6> O   0.000000   0.000000   0.117300
|  7> H   0.000000   0.757200  -0.469200
|  8> H   0.000000  -0.757200  -0.469200
|  9> *
| 10>
| 11>                          ****END OF INPUT****
================================================================================

                       *****************************
                       * Geometry Optimization Run *
                       *****************************

---------------------------------
CARTESIAN COORDINATES (ANGSTROEM)
---------------------------------
  O      0.000000    0.000000    0.117300
  H      0.000000    0.757200   -0.469200
  H      0.000000   -0.757200   -0.469200

Number of atoms                             ...      3
 Total Charge           Charge          ....    0
 Multiplicity           Mult            ....    1
 Number of Electrons    NEL             ....   10
 Hartree-Fock type      HFTyp           .... RHF

-------------------------   --------------------
FINAL SINGLE POINT ENERGY       -76.358000000000
-------------------------   --------------------

                                .--------------------.
          ----------------------|Geometry convergence|-------------------------
          Item                value                   Tolerance       Converged
          ---------------------------------------------------------------------
          RMS gradient        0.0100000000            0.0001000000      NO
          MAX gradient        0.0200000000            0.0003000000      NO
          RMS step            0.0150000000            0.0020000000      NO
          MAX step            0.0250000000            0.0040000000      NO
          ........................................................
          Max(Bonds)      0.0100      Max(Angles)    1.00
          ---------------------------------------------------------------------

-------------------------   --------------------
FINAL SINGLE POINT ENERGY       -76.360000000000
-------------------------   --------------------

                                .--------------------.
          ----------------------|Geometry convergence|-------------------------
          Item                value                   Tolerance       Converged
          ---------------------------------------------------------------------
          Energy change      -0.0020000000            0.0000050000      NO
          RMS gradient        0.0000500000            0.0001000000      YES
          MAX gradient        0.0001000000            0.0003000000      YES
          RMS step            0.0010000000            0.0020000000      YES
          MAX step            0.0020000000            0.0040000000      YES
          ........................................................
          Max(Bonds)      0.0010      Max(Angles)    0.10
          ---------------------------------------------------------------------

                    ***********************HURRAY********************
                    ***        THE OPTIMIZATION HAS CONVERGED     ***
                    *************************************************

---------------------------------
CARTESIAN COORDINATES (ANGSTROEM)
---------------------------------
  O      0.000000    0.000000    0.119000
  H      0.000000    0.761000   -0.476000
  H      0.000000   -0.761000   -0.476000

----------------
ORBITAL ENERGIES
----------------

  NO   OCC          E(Eh)            E(eV)
   0   2.0000     -19.135000      -520.6900
   1   2.0000      -1.005000       -27.3500
   2   2.0000      -0.520000       -14.1500
   3   2.0000      -0.370000       -10.0700
   4   2.0000      -0.290000        -7.8900
   5   0.0000       0.060000         1.6300
   6   0.0000       0.140000         3.8100

                    ********************************
                    * MULLIKEN POPULATION ANALYSIS *
                    ********************************

-------------------------   --------------------
FINAL SINGLE POINT ENERGY       -76.360100000000
-------------------------   --------------------

-----------------------
VIBRATIONAL FREQUENCIES
-----------------------

Scaling factor for frequencies =  1.000000000  (already applied!)

     0:         0.00 cm**-1
     1:         0.00 cm**-1
     2:         0.00 cm**-1
     3:         0.00 cm**-1
     4:         0.00 cm**-1
     5:         0.00 cm**-1
     6:      1620.11 cm**-1
     7:      3700.22 cm**-1
     8:      3800.33 cm**-1


------------
NORMAL MODES
------------

-----------
IR SPECTRUM
-----------

 Mode   freq       eps      Int      T**2         TX        TY        TZ
       cm**-1   L/(mol*cm) km/mol    a.u.
----------------------------------------------------------------------------
  6:   1620.11   0.012345   62.39  0.002345  ( 0.000000 -0.048426  0.000000)
  7:   3700.22   0.001000    5.10  0.000100  ( 0.000000  0.000000  0.010000)
  8:   3800.33   0.003000   15.20  0.000300  ( 0.000000  0.017000  0.000000)

* The epsilon (eps) is given for a Dirac delta lineshape.

--------------------------
THERMOCHEMISTRY AT 298.15K
--------------------------

Temperature         ...   298.15 K
Pressure            ...     1.00 atm
Total Mass          ...    18.02 AMU

Summary of contributions to the inner energy U:
Electronic energy                ...    -76.36010000 Eh
Zero point energy                ...      0.02100000 Eh      13.18 kcal/mol
Thermal vibrational correction   ...      0.00000500 Eh       0.00 kcal/mol
-----------------------------------------------------------------------
Total thermal energy                    -76.33600000 Eh

Total Enthalpy                    ...    -76.33500000 Eh

Final Gibbs free energy         ...    -76.35700000 Eh

                             ****ORCA TERMINATED NORMALLY****
TOTAL RUN TIME: 0 days 0 hours 1 minutes 23 seconds 456 msec
"""

# 2つ目：%moinp で前の .gbw を読み、xyzfile で前の構造から始める一点計算（UKS、SCF で失敗）
INP2 = """! UKS PBE0 D4 def2-TZVP MORead
%moinp "water_orca.gbw"
* xyzfile 1 2 water_orca.xyz
"""

OUT2 = """                                 * O   R   C   A *
                         Program Version 6.0.1 -   RELEASE  -
                                       INPUT FILE
NAME = water_cation.inp
|  1> ! UKS PBE0 D4 def2-TZVP MORead
|  2> %moinp "water_orca.gbw"
|  3> * xyzfile 1 2 water_orca.xyz
|  4>
|  5>                          ****END OF INPUT****
 Total Charge           Charge          ....    1
 Multiplicity           Mult            ....    2
 Hartree-Fock type      HFTyp           .... UHF
                       !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
                       !   SCF NOT CONVERGED AFTER 125 CYCLES   !
                       !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!

ORCA finished by error termination in SCF
Calling Command: /opt/orca/orca_scf_mpi water_cation.gbw b water_cation
[file orca_tools/qcmsg.cpp, line 394]:
  .... aborting the run
"""

# 3つ目：緩和スキャン（途中で切れた .out）
INP3 = """! r2SCAN-3c Opt
%geom Scan B 0 1 = 0.90, 1.10, 3 end end
* xyz 0 1
O   0.000000   0.000000   0.000000
H   0.000000   0.000000   0.960000
*
"""

OUT3 = """                                 * O   R   C   A *
                         Program Version 6.0.1 -   RELEASE  -
                                       INPUT FILE
|  1> ! r2SCAN-3c Opt
|  2> %geom Scan B 0 1 = 0.90, 1.10, 3 end end
|  3> * xyz 0 1
|  4> O   0.000000   0.000000   0.000000
|  5> H   0.000000   0.000000   0.960000
|  6> *
|  7>                          ****END OF INPUT****
         *************************************************************
         *               RELAXED SURFACE SCAN STEP   1               *
         *                                                           *
         *   Bond (  1,   0)  :   0.90000000                         *
         *************************************************************
FINAL SINGLE POINT ENERGY       -75.700000000000
                    ***        THE OPTIMIZATION HAS CONVERGED     ***
         *************************************************************
         *               RELAXED SURFACE SCAN STEP   2               *
         *                                                           *
         *   Bond (  1,   0)  :   1.00000000                         *
         *************************************************************
FINAL SINGLE POINT ENERGY       -75.720000000000
"""

SH = """#!/bin/bash
#PBS -q SQUID
#PBS -l elapstim_req=02:00:00
cd $PBS_O_WORKDIR
$ORCA_DIR/orca water_orca.inp > water_orca.out
$ORCA_DIR/orca_2mkl water_orca -molden
/opt/orca/orca water_cation.inp >& water_cation.out
"""

HESS = """
$orca_hessian_file

$vibrational_frequencies
9
    0        0.000000
    1        0.000000
    2        0.000000
    3        0.000000
    4        0.000000
    5        0.000000
    6     1620.110000
    7     3700.220000
    8     3800.330000

$atoms
3
 O     15.99900     0.000000     0.000000     0.224880
 H      1.00800     0.000000     1.438070    -0.899510
 H      1.00800     0.000000    -1.438070    -0.899510

$end
"""


def make(tmp: Path) -> Path:
    root = tmp / "orca"
    (root / "w").mkdir(parents=True)
    w = root / "w"
    (w / "water_orca.inp").write_text(INP.replace("\n", "\r\n"), encoding="utf-8")
    (w / "water_orca.out").write_text(OUT, encoding="utf-8")
    (w / "water_orca.xyz").write_text("3\nfinal\nO 0 0 0.119\nH 0 0.761 -0.476\nH 0 -0.761 -0.476\n", encoding="utf-8")
    (w / "water_orca.gbw").write_bytes(b"\x00\x01binary")
    (w / "water_orca.hess").write_text(HESS, encoding="utf-8")
    (w / "water_cation.inp").write_text(INP2, encoding="utf-8")
    (w / "water_cation.out").write_text(OUT2, encoding="utf-8")
    (w / "oh_scan.inp").write_text(INP3, encoding="utf-8")
    (w / "oh_scan.log").write_text(OUT3, encoding="utf-8")  # 拡張子 .log でも中身で ORCA と分かる
    (w / "run.sh").write_text(SH, encoding="utf-8")
    (w / "only_hess_freq.inp").write_text("! B3LYP def2-SVP Freq\n* xyz 0 1\nH 0 0 0\nH 0 0 0.74\n*\n", encoding="utf-8")
    return root


def test_parse_inp():
    from backend.parsers.orca import parse_orca_input_text
    r = parse_orca_input_text(INP)
    assert r["program"] == "orca"
    assert r["method"] == "b3lyp (orca)"
    assert r["basis_map"] == {"*": "def2-svp"}
    assert r["dispersion"] == "D3BJ"
    assert r["solvent_model"] == "CPCM" and r["solvent"] == "water"
    assert r["job_types"] == ["opt", "freq"]
    assert r["cpu"] == "4"
    assert (r["charge"], r["multiplicity"], r["n_atoms"], r["formula"]) == (0, 1, 3, "H2O")
    assert r["title"] == "water opt freq"

    r2 = parse_orca_input_text(INP2)
    assert r2["moinp"] == "water_orca.gbw" and r2["xyzfile"] == "water_orca.xyz"
    assert (r2["charge"], r2["multiplicity"]) == (1, 2)
    assert r2["method"] == "pbe0 (orca)" and r2["dispersion"] == "D4" and r2["guess_read"]

    r3 = parse_orca_input_text(INP3)
    assert r3["method"] == "r2scan-3c (orca)" and r3["dispersion"] == "D4 内蔵"
    assert r3["scan_defs"][0]["label"] == "R(1,2)" and "scan" in r3["job_types"]

    r4 = parse_orca_input_text('! B3LYP def2-TZVP\n%cpcm smd true\n SMDsolvent "toluene"\nend\n'
                               '%basis\n NewGTO Pd "def2-QZVP" end\nend\n* xyz 0 1\nPd 0 0 0\nC 0 0 2\n*\n')
    assert r4["solvent_model"] == "SMD" and r4["solvent"] == "toluene"
    assert r4["basis_map"] == {"*": "def2-tzvp", "Pd": "def2-qzvp"}
    assert r4["ecp_map"] == {}  # Pd は NewGTO で上書きしているので自動の ECP は付けない
    r5 = parse_orca_input_text("! PBE0 def2-SVP\n* xyz 0 1\nPd 0 0 0\nC 0 0 2\n*\n")
    assert r5["ecp_map"] == {"Pd": "def2-ecp"}


def test_parse_out():
    import tempfile
    from backend.parsers.log import parse_log
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.out"
        p.write_text(OUT, encoding="utf-8")
        r = parse_log(p)
    assert r["program"] == "orca" and r["version"] == "ORCA 6.0.1"
    assert r["status"] == "normal"
    assert r["e_scf"] == -76.3601
    assert r["scf_method"] == "RB3LYP"
    assert len(r["opt_steps"]) == 2 and r["opt_steps"][1]["flags"] == [False, True, True, True, True]
    assert r["opt_steps"][0]["max_force"] == 0.02 and r["opt_completed"] == 1
    assert r["geometry"][1]["y"] == 0.761 and r["formula"] == "H2O"
    assert r["homo_energy"] == -0.29 and r["lumo_energy"] == 0.06 and r["alpha_occ_n"] == 5
    assert r["frequencies"] == [1620.11, 3700.22, 3800.33] and r["ir_intensities"] == [62.39, 5.10, 15.20]
    assert r["n_imag"] == 0
    assert (r["zpe"], r["h"], r["g"], r["e_thermal"]) == (0.021, -76.335, -76.357, -76.336)
    assert (r["temperature"], r["pressure"]) == (298.15, 1.0)
    assert abs(r["elapsed_s"] - 83.456) < 1e-6
    assert r["job_types"] == ["opt", "freq"]
    assert (r["charge"], r["multiplicity"]) == (0, 1)


def test_parse_hess(tmp_path):
    from backend.parsers.orca import parse_orca_hess
    p = tmp_path / "a.hess"
    p.write_text(HESS, encoding="utf-8")
    r = parse_orca_hess(p)
    assert r["frequencies"] == [1620.11, 3700.22, 3800.33] and r["formula"] == "H2O"


def test_scan_orca_folder(tmp_path):
    from backend.model.db import connect
    from backend.scan import scan
    from test_synthetic import snapshot
    root = make(tmp_path)
    before = snapshot(root)
    conn = connect(root, tmp_path / "idx.sqlite")
    scan(conn, root)
    assert snapshot(root) == before  # 読み込むフォルダには何も書かない

    def calc(name):
        return conn.execute("SELECT * FROM calculations WHERE name=?", (name,)).fetchone()

    w = calc("water_orca")
    assert w["status"] == "normal" and w["method"] == "b3lyp (orca)" and w["main_basis"] == "def2-SVP"
    assert w["g"] == -76.357 and w["n_imag"] == 0 and w["solvent_model"] == "CPCM"
    assert w["chk"] == "water_orca.gbw"
    assert "B3LYP（ORCA）/def2-SVP" in w["summary"]
    roles = {r["name"]: r["role"] for r in conn.execute(
        "SELECT f.name, cf.role FROM calc_files cf JOIN files f ON f.id=cf.file_id WHERE cf.calc_id=?", (w["id"],))}
    assert roles == {"water_orca.inp": "input", "water_orca.out": "log", "water_orca.xyz": "orca",
                     "water_orca.gbw": "orca", "water_orca.hess": "orca", "run.sh": "script"}
    assert conn.execute("SELECT COUNT(*) FROM opt_steps WHERE calc_id=?", (w["id"],)).fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM frequencies WHERE calc_id=?", (w["id"],)).fetchone()[0] == 3

    c = calc("water_cation")
    assert c["status"] == "error" and "SCF が収束しなかった" in c["status_hint"]
    kinds = {r["kind"] for r in conn.execute("SELECT kind FROM edges WHERE child_id=? AND parent_id=?",
                                             (c["id"], w["id"]))}
    assert kinds == {"moinp"}
    assert "%moinp" in c["summary"]

    s = calc("oh_scan")
    assert s["status"] == "incomplete" and s["charge"] == 0
    pts = conn.execute("SELECT value, e_scf, converged, coord_label FROM scan_points WHERE calc_id=? ORDER BY idx",
                       (s["id"],)).fetchall()
    assert [tuple(p) for p in pts] == [(0.9, -75.7, 1, "R(2,1)"), (1.0, -75.72, 0, "R(2,1)")]

    h = calc("only_hess_freq")
    assert h["status"] == "not_run"

    # SQUID のスクリプトから ORCA の出力も「取ってくるファイル」として分かる
    exp = {r["expected_name"]: r["present_file_id"] is not None for r in conn.execute("SELECT * FROM expected_outputs")}
    assert exp == {"water_orca.out": True, "water_cation.out": True, "water_orca.molden.input": False}


def test_gaussian_unchanged(tmp_path):
    """Gaussian の .log は今まで通り Gaussian のパーサーで読む。"""
    from backend.parsers.log import parse_log
    from test_synthetic import LOG
    p = tmp_path / "g.log"
    p.write_text(LOG, encoding="utf-8")
    r = parse_log(p)
    assert r.get("program") is None and r["scf_method"] == "RB3LYP" and r["status"] == "normal"


def _fake_tool(path: Path, body: str) -> str:
    import stat
    import sys
    path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_convert_to_fchk(tmp_path):
    """orca_2mkl と Multiwfn の代わりの小さなスクリプトで、変換の流れと「計算フォルダに書かない」を確かめる。"""
    import os
    from backend.convert import convert
    from test_synthetic import snapshot
    root = make(tmp_path)
    before = snapshot(root)
    tools = {
        "orca_2mkl": _fake_tool(tmp_path / "orca_2mkl", "import sys\nopen(sys.argv[1] + '.molden.input', 'w').write('[Molden Format]\\n')\n"),
        "multiwfn": _fake_tool(tmp_path / "Multiwfn", "import sys\nassert open(sys.argv[1]).read().startswith('[Molden')\n"
                                                     "keys = sys.stdin.read().split('\\n')\nassert keys[:3] == ['100', '2', '7']\n"
                                                     "open(keys[3], 'w').write('fch\\n')\n"),
    }
    out = tmp_path / "out"
    r = convert(root, "water_orca", root / "w" / "water_orca.gbw", None, out, tools)
    assert r["ok"], r
    assert (out / "water_orca.fchk").read_text() == "fch\n"
    assert snapshot(root) == before

    # 変換先が計算フォルダの中なら断る
    r = convert(root, "water_orca", root / "w" / "water_orca.gbw", None, root / "w", tools)
    assert not r["ok"] and "書き込まない" in r["message"]
    # 中身のない molden で、Multiwfn もない → 作れない（計算フォルダには何も書かない）
    r = convert(root, "water_orca", root / "w" / "water_orca.gbw", None, tmp_path / "out2",
                {"orca_2mkl": tools["orca_2mkl"], "multiwfn": None})
    assert not r["ok"] and "作れませんでした" in r["message"]
    # .gbw も .molden.input もない
    r = convert(root, "water_cation", None, None, out, tools)
    assert not r["ok"] and "orca_2mkl water_cation -molden" in r["message"]
    assert snapshot(root) == before
    assert os.listdir(out) == ["water_orca.fchk"]


def _iodata_sample(name):
    import pytest
    iodata = pytest.importorskip("iodata")
    p = Path(iodata.__file__).parent / "test" / "data" / name
    if not p.is_file():
        pytest.skip("IOData の見本ファイルがありません")
    return p


def test_builtin_molden_to_fchk(tmp_path):
    """Multiwfn なしで、ORCA の molden（IOData 付属の見本）から .fchk を作る。"""
    import shutil
    from backend.convert import convert
    src = _iodata_sample("h2o.molden.input")  # orca_2mkl が作ったもの
    root = tmp_path / "calc"
    root.mkdir()
    shutil.copy(src, root / "h2o.molden.input")
    r = convert(root, "h2o", None, root / "h2o.molden.input", tmp_path / "out", {"orca_2mkl": None, "multiwfn": None},
                charge=0)
    assert r["ok"], r
    text = (tmp_path / "out" / "h2o.fchk").read_text()
    assert "Alpha MO coefficients" in text and "Shell types" in text
    ne = [ln for ln in text.splitlines() if ln.startswith("Number of electrons")][0]
    assert ne.split()[-1] == "10"


def test_ecp_core_charges(tmp_path):
    """molden には ECP の情報がないので、電荷と電子数から def2-ECP の内殻を除いた核電荷にする。"""
    import warnings
    from iodata import dump_one, load_one
    from backend.convert import molden_to_fchk
    src = _iodata_sample("orca_cuh_cc_pvqz_pure.molden")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        d = load_one(str(src))
    d.atnums = d.atnums.copy()
    d.atnums[0] = 74  # Cu を W に見立てる（電子は 30 のまま → 内殻 60 を除いた計算に相当）
    d.atcorenums = d.atcorenums.copy()
    d.atcorenums[0] = 74
    m = tmp_path / "w.molden"
    dump_one(d, str(m), fmt="molden")
    note = molden_to_fchk(m, tmp_path / "w.fchk", charge=74 + 1 - 30 - 60)
    assert "W" in note
    text = (tmp_path / "w.fchk").read_text().splitlines()
    i = next(k for k, ln in enumerate(text) if ln.startswith("Nuclear charges"))
    assert [float(x) for x in text[i + 1].split()] == [14.0, 1.0]


def test_fchk_api(tmp_path):
    from backend.api_core import build_routes
    from backend.model.db import connect
    from backend.scan import scan
    root = make(tmp_path)

    class St:
        pass
    st = St()
    st.conn = connect(root, tmp_path / "idx.sqlite")
    st.root, st.root_label = root, str(root)
    scan(st.conn, root)
    r = build_routes(st)
    cid = st.conn.execute("SELECT id FROM calculations WHERE name='water_orca'").fetchone()[0]
    info = r.dispatch("GET", f"/api/calcs/{cid}/fchk")
    assert info["local"] is False and info["gbw"]["name"] == "water_orca.gbw"
    assert info["commands"]["squid"] == "orca_2mkl water_orca -molden"
    st.local = True
    r.dispatch("PUT", "/api/settings", body={"fchk_out_dir": str(tmp_path / "o")})
    info = r.dispatch("GET", f"/api/calcs/{cid}/fchk")
    assert info["out_dir"] == str(tmp_path / "o") and "tools" in info


def test_web_scipy_shim_matches_scipy():
    """ブラウザ版で scipy の代わりに使う小さな部品が、IOData の使う範囲で scipy と同じ値を返すこと。"""
    import importlib.util
    import pytest
    np = pytest.importorskip("numpy")
    spc = pytest.importorskip("scipy.constants")
    import scipy.linalg as sl
    import scipy.special as ss

    def load(n):
        spec = importlib.util.spec_from_file_location("shim_" + n, Path("backend/webshim/scipy") / f"{n}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    c, s, li = load("constants"), load("special"), load("linalg")
    for k, v in c._VALUES.items():
        assert v == pytest.approx(spc.value(k), rel=1e-8), k
    for n in range(-3, 16):
        assert s.factorial2(n) == ss.factorial2(n, exact=True), n
    arr = np.array([-1, 0, 1, 2, 5, 7])
    assert (s.factorial2(arr) == ss.factorial2(arr, exact=True)).all()
    assert all(s.binom(n, k) == ss.binom(n, k) for n in range(12) for k in range(n + 1))
    rng = np.random.default_rng(0)
    a = rng.random((6, 6))
    a = a + a.T
    b = rng.random((6, 6))
    b = b @ b.T + 6 * np.eye(6)
    w1, _ = sl.eigh(a, b)
    w2, v2 = li.eigh(a, b)
    assert np.allclose(w1, w2) and np.allclose(a @ v2, b @ v2 * w2)


def test_web_entry_molden_to_fchk(tmp_path):
    """ブラウザ版の入口からも、ローカル版と同じ .fchk ができること。"""
    import pytest
    pytest.importorskip("iodata")
    from backend import web_entry
    from backend.convert import molden_to_fchk
    src = _iodata_sample("h2o.molden.input")
    web_entry.molden_to_fchk(str(src), str(tmp_path / "web.fchk"), 0, "h2o")
    molden_to_fchk(src, tmp_path / "local.fchk", charge=0, title="h2o")
    assert (tmp_path / "web.fchk").read_bytes() == (tmp_path / "local.fchk").read_bytes()
