"""log・.com・.sh の読み取りのテスト。Gaussian の書き方をまねた合成データだけを使う。"""
import pytest

from backend.parsers.com import parse_com_text
from backend.parsers.log import parse_log
from backend.parsers.route import parse_route
from backend.parsers.sh import parse_sh_text

DASH = " " + "-" * 70 + "\n"
START = " Entering Gaussian System, Link 0=g16\n"
END = " Normal termination of Gaussian 16 at Mon Dec  1 10:00:00 2025.\n"
NEXT = " Link1:  Proceeding to internal job step number  2.\n"  # opt のあとの freq と、--Link1-- の次の計算の前に出る行
ROUTE = "#p m06l/genecp opt=(ts,calcfc,noeigentest) freq scrf=(cpcm,solvent=benzene) empiricaldispersion=gd3 int=ultrafine"
ATOMS = [(8, 0.0, 0.0, 0.119), (1, 0.0, 0.761, -0.476), (1, 0.0, -0.761, -0.476)]


def wrap(text, strip=False):
    """Gaussian と同じ折り返し：単語の途中でも 70 文字で切り、行の頭に空白を 1 つ付ける。"""
    lines = [" " + text[i:i + 70] for i in range(0, len(text), 70)]
    return "".join((ln.rstrip() if strip else ln) + "\n" for ln in lines)


def geometry(z=0.0):
    rows = "".join(f"{i:7d}{an:11d}           0     {x:12.6f}{y:12.6f}{zz + z:12.6f}\n" for i, (an, x, y, zz) in enumerate(ATOMS, 1))
    return ("                         Standard orientation:                         \n" + DASH +
            " Center     Atomic      Atomic             Coordinates (Angstroms)\n"
            " Number     Number       Type             X           Y           Z\n" + DASH + rows + DASH)


def freq_block(freqs, g, h):
    neg = sum(f < 0 for f in freqs)
    head = f" ******    {neg} imaginary frequencies (negative Signs) ****** \n" if neg else ""
    return (head + " Harmonic frequencies (cm**-1), IR intensities (KM/Mole), Raman scattering\n"
            "                      1                      2                      3\n"
            " Frequencies --" + "".join(f"{f:12.4f}           " for f in freqs).rstrip() + "\n"
            " IR Inten    --" + "".join(f"{1.5:12.4f}           " for _ in freqs).rstrip() + "\n"
            " Temperature   298.150 Kelvin.  Pressure   1.00000 Atm.\n"
            " Zero-point correction=                           0.021345 (Hartree/Particle)\n"
            f" Sum of electronic and thermal Enthalpies=              {h:.6f}\n"
            f" Sum of electronic and thermal Free Energies=           {g:.6f}\n")


def job(route, e, title="water", scf="RB3LYP", charge=0, mult=1, homo=-0.29, extra="", strip=False, end=END):
    return (DASH + wrap(route, strip) + DASH + " 1/38=1/1;\n" + DASH + wrap(title, strip) + DASH +
            f" Charge =  {charge} Multiplicity = {mult}\n"
            "     5 alpha electrons        5 beta electrons\n" + geometry() +
            f" SCF Done:  E({scf}) =  {e:.9f}     A.U. after   10 cycles\n"
            f" Alpha  occ. eigenvalues --  -19.10000  -1.00000  -0.50000  -0.35000   {homo:.5f}\n"
            " Alpha virt. eigenvalues --    0.06500   0.15000\n" + extra + end)


def write(tmp_path, text, name="a.log"):
    p = tmp_path / name
    p.write_text(START + text, encoding="utf-8")
    return p


# ---- route ----

@pytest.mark.parametrize("strip", [False, True])
def test_wrapped_route_and_title(tmp_path, strip):
    """長い route とタイトルは単語の途中で折り返される。どこで切れても、元の 1 行に戻して読むこと。"""
    title = "A long title that is folded over two lines in the output because it is longer than seventy characters"
    want = parse_route(ROUTE)
    for n in range(0, 70):
        route = ROUTE.replace("#p ", "#p " + "x" * n + " " if n else "#p ")  # 折り返しの位置を 1 文字ずつずらす
        r = parse_log(write(tmp_path, job(route, -76.4, title=title, strip=strip)))
        got = r["route_info"]
        for k in ("method", "route_basis", "solvent_model", "solvent", "dispersion"):
            assert got[k] == want[k], (n, k, r["route"])
        assert "ts" in r["job_types"] and "freq" in r["job_types"], n
        assert r["title"] == title
    assert (want["solvent_model"], want["solvent"], want["dispersion"]) == ("CPCM", "benzene", "GD3")


@pytest.mark.parametrize("route, want", [
    ("#p m06l/6-31g(d) iop(3/124=40) opt", {"method": "m06l", "route_basis": "6-31g(d)", "dispersion": None}),
    ("#p M06-2X/def2TZVP em=gd3 scrf=(smd,solvent=toluene)", {"method": "m062x", "route_basis": "def2tzvp", "dispersion": "GD3",
                                                             "solvent_model": "SMD", "solvent": "toluene"}),
    ("# ub3lyp/6-31g(d) empiricaldispersion=gd3bj scrf=solvent=thf", {"method": "b3lyp", "dispersion": "GD3BJ",
                                                                     "solvent_model": "PCM", "solvent": "thf"}),
    ("#p m06l/gen/auto opt = ( ts , calcfc )", {"method": "m06l", "route_basis": "gen"}),
    ("#p b3lyp/chkbasis geom=allcheck guess=read scrf=check freq", {"basis_check": True, "scrf_check": True, "geom_check": True,
                                                                   "solvent": None, "solvent_model": None}),
    ("#n b3lyp/6-31g(d) scrf", {"solvent_model": "PCM", "solvent": "water", "scrf_check": False}),
    ("#p wb97xd/6-31g(d) opt", {"method": "wb97xd", "dispersion": "wB97X-D 内蔵", "solvent_model": None}),
])
def test_route_forms(route, want):
    got = parse_route(route)
    assert {k: got[k] for k in want} == want


# ---- log ----

def test_truncated_log_has_no_partial_numbers(tmp_path):
    """計算の途中や転送の途中で切れた log は、どこで切れていてもエラーにならず、桁の欠けた数字を出さないこと。"""
    text = (DASH + wrap(ROUTE) + DASH + " 1/38=1/1;\n" + DASH + wrap("water") + DASH + " Charge =  0 Multiplicity = 1\n" + geometry()
            + " SCF Done:  E(RM06L) =  -76.408953312     A.U. after   10 cycles\n"
            + freq_block([-1234.5678, 1500.1234, 3700.4321], g=-76.401234, h=-76.383456) + END)
    p = tmp_path / "cut.log"
    whole = START + text
    ok = {"e_scf": {None, -76.408953312}, "g": {None, -76.401234}, "h": {None, -76.383456}, "zpe": {None, 0.021345},
          "lowest_freq": {None, -1234.5678}, "temperature": {None, 298.15}, "n_imag": {None, 1}}
    for cut in range(0, len(whole)):
        p.write_text(whole[:cut], encoding="utf-8")
        r = parse_log(p)
        for k, allowed in ok.items():
            assert r[k] in allowed, (cut, k, r[k])
        assert all(f in (-1234.5678, 1500.1234, 3700.4321) for f in r["frequencies"]), (cut, r["frequencies"])
    p.write_text(whole, encoding="utf-8")
    r = parse_log(p)
    assert (r["e_scf"], r["g"], r["n_imag"], r["lowest_freq"]) == (-76.408953312, -76.401234, 1, -1234.5678)


def test_linked_jobs_keep_values_and_conditions_together(tmp_path):
    """--Link1-- で「最適化＋振動」のあとに別の条件の一点計算を続けた log は、G のある計算の値と条件を出し、混ぜないこと。"""
    opt = "#p b3lyp/6-31g(d) opt freq scrf=(cpcm,solvent=benzene)"
    sp = "#p m06l/def2tzvp scrf=(smd,solvent=water) geom=check guess=read"
    inner = "#N Geom=AllCheck Guess=TCheck SCRF=Check GenChk RB3LYP/6-31G(d) Freq"  # Gaussian が自分で続ける freq
    freq = freq_block([1500.0, 3600.0, 3700.0], g=-76.38, h=-76.36)
    text = job(opt, -76.4) + NEXT + job(inner, -76.4, extra=freq) + NEXT + job(sp, -76.9, scf="RM06L", homo=-0.21)
    r = parse_log(write(tmp_path, text))
    assert r["main_job"] == 0 and r["g"] == -76.38
    assert r["e_scf"] == -76.4 and r["scf_method"] == "RB3LYP" and r["homo_energy"] == -0.29
    assert (r["route_info"]["method"], r["route_info"]["solvent"]) == ("b3lyp", "benzene")
    assert r["n_imag"] == 0 and len(r["steps"]) == 3

    # 逆の順（一点計算のあとに最適化＋振動）でも、2 つの log を 1 つのファイルに続けて書いても、G のある計算のほうを使う
    for sep in (NEXT, START):
        text = job(sp, -76.9, scf="RM06L", homo=-0.21) + sep + job(opt, -76.4) + NEXT + job(inner, -76.4, extra=freq)
        r = parse_log(write(tmp_path, text))
        assert r["main_job"] == 1 and r["e_scf"] == -76.4 and r["route_info"]["method"] == "b3lyp" and r["homo_energy"] == -0.29


def test_post_scf_energies(tmp_path):
    """MP2・二重混成汎関数・CCSD(T) では、SCF の値でなく、あとの行に出る全エネルギーを E とすること。"""
    mp2 = " E2 =    -0.2000000000D+00 EUMP2 =    -0.76250000000000D+02\n"
    dh = " E2(B2PLYPD3) =    -0.1000000000D+00 E(B2PLYPD3) =    -0.76330000000000D+02\n"
    cc = " DE(Corr)= -0.21000000 E(CORR)= -0.76260000000000D+02 NORM(A)= 0.10D+01\n CCSD(T)= -0.76270000000000D+02\n"
    for route, scf, extra, e in (("#p mp2/6-31g(d)", "RHF", mp2, -76.25), ("#p b2plypd3/def2tzvp", "RB2PLYPD3", dh, -76.33),
                                 ("#p ccsd(t)/cc-pvtz", "RHF", mp2 + cc, -76.27), ("#p b3lyp/6-31g(d)", "RB3LYP", "", -76.05)):
        r = parse_log(write(tmp_path, job(route, -76.05, scf=scf, extra=extra)))
        assert abs(r["e_scf"] - e) < 1e-9, route


# ---- .com ----

def test_com_with_link1():
    """--Link1-- の 2 つ目の計算の条件も読み、chk から引き継ぐ指定は前の計算と同じ条件にすること。"""
    text = ("%chk=a.chk\n#p b3lyp/6-31g(d) opt scrf=(cpcm,solvent=benzene)\n\nt\n\n1 2\nO 0.0 0.0 0.1\nH 0.0 0.7 -0.4\nH 0.0 -0.7 -0.4\n\n"
            "--Link1--\n%chk=a.chk\n#p b3lyp/chkbasis geom=check guess=read scrf=check freq\n\nt2\n\n1 2\n\n--Link1--\n")
    r = parse_com_text(text)
    assert r["method"] == "b3lyp" and r["n_atoms"] == 3 and len(r["more_jobs"]) == 1
    m = r["more_jobs"][0]
    assert (m["solvent_model"], m["solvent"], m["charge"], m["multiplicity"]) == ("CPCM", "benzene", 1, 2)
    assert m["job_types"] == ["freq"] and m["basis_map"] == r["basis_map"]


# ---- .sh ----

def jobs(text):
    return [(j["input"], j["output"]) for j in parse_sh_text(text)["jobs"]]


@pytest.mark.parametrize("text, want", [
    ("g16 < a.com > a.log", [("a.com", "a.log")]),
    ('g16 < "a - コピー.com" > "a - コピー.log"', [("a - コピー.com", "a - コピー.log")]),
    ("job=a_TS\ng16 < ${job}.com > $job.log", [("a_TS.com", "a_TS.log")]),
    ('for f in a b_1 "c"; do\n  g16 < $f.com > $f.log\ndone\ng16 < z.com > z.log', [("a.com", "a.log"), ("b_1.com", "b_1.log"),
                                                                                   ("c.com", "c.log"), ("z.com", "z.log")]),
    ("for f in a.com b.com; do g16 < $f > ${f%.com}.log; done", [("a.com", "a.log"), ("b.com", "b.log")]),
    ('files=(p q)\nfor f in "${files[@]}"\ndo\n  $g16root/g16 < $PBS_O_WORKDIR/$f.com >& ./$f.log\ndone', [("p.com", "p.log"), ("q.com", "q.log")]),
    ("for i in {1..2}; do g16 < s$i.com > s$i.log; done", [("s1.com", "s1.log"), ("s2.com", "s2.log")]),
    ("for a in A B; do for b in 1 2; do g16 < $a$b.com > $a$b.log; done; done", [(f"{x}.com", f"{x}.log") for x in ("A1", "A2", "B1", "B2")]),
    ("g16 name.com", [("name.com", "name.log")]),
    ("# g16 < old.com > old.log\ng16 < new.com > new.log  # g16 < x.com > x.log", [("new.com", "new.log")]),
    # どのファイルか分からないもの（*.com・未定義の変数）から、ありもしない計算を作らない
    ("for f in *.com; do g16 < $f > ${f%.com}.log; done", []),
    ("while read x; do g16 < $x.com > $x.log; done < list.txt", []),
    ("export GAUSS_SCRDIR=/scr\nmodule load g16/RevC.02", []),
    ("cat > note.txt <<EOT\ng16 < bogus.com > bogus.log\nEOT", []),
    ("while true; do\ndone\nfor i in {1..100000}; do for j in {1..100000}; do echo $i; done; done\n", []),
])
def test_sh_jobs(text, want):
    assert jobs(text) == want


# ---- NICS・収束・d 関数・軌道 ----

def tilted_ring(deg):
    """z 軸から deg 度傾いた 6 員環（炭素）と、その法線の上の Bq 3 個（中心と上下 1 Å）。法線も返す。"""
    import math
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    rot = lambda x, y, z: (c * x + s * z, y, -s * x + c * z)
    ring = [(6, *rot(1.39 * math.cos(k * math.pi / 3), 1.39 * math.sin(k * math.pi / 3), 0.0)) for k in range(6)]
    return ring + [(0, *rot(0.0, 0.0, z)) for z in (0.0, 1.0, -1.0)], rot(0.0, 0.0, 1.0)


def oriented(atoms, kind="Input"):
    rows = "".join(f"{i:7d}{z:11d}           0     {x:12.6f}{y:12.6f}{w:12.6f}\n" for i, (z, x, y, w) in enumerate(atoms, 1))
    return f"                          {kind} orientation:                          \n" + DASH + " Center\n Number\n" + DASH + rows + DASH


def shielding(atoms, n, para, perp):
    """法線 n の方向が para、それに垂直な方向が perp のテンソル（Gaussian の並べ方）"""
    out = " SCF GIAO Magnetic shielding tensor (ppm):\n"
    t = [[(para - perp) * n[a] * n[b] + (perp if a == b else 0.0) for b in range(3)] for a in range(3)]
    for i, (z, *_) in enumerate(atoms, 1):
        out += f"{i:7d}  {'Bq' if z == 0 else 'C ':2s}   Isotropic = {(para + 2 * perp) / 3:10.4f}   Anisotropy = {para - perp:10.4f}\n"
        out += "".join("   " + "   ".join(f"{'XYZ'[b]}{'XYZ'[a]}={t[a][b]:10.4f}" for b in range(3)) + "\n" for a in range(3))
        out += "   Eigenvalues:     1.0000     2.0000     3.0000\n"
    return out


@pytest.mark.parametrize("deg", [0, 9, 60])
def test_nics_zz_is_along_the_ring_normal(tmp_path, deg):
    """環が log の z 軸に対して傾いていても、NICS(zz) は環の法線方向の成分にすること。"""
    atoms, n = tilted_ring(deg)
    atoms.append((9, *(3.2 * x + 0.1 for x in n)))  # 環の上にいる別の原子（対イオンなど）は、環の原子に数えない
    text = job("#p nmr=giao b3lyp/6-31g(d) nosymm", -230.0, extra=oriented(atoms) + shielding(atoms, n, 30.0, -12.0))
    bq = [x for x in parse_log(write(tmp_path, text))["nmr"] if x["el"] == "Bq"]
    assert len(bq) == 3
    for x in bq:
        assert x["axis"] == "normal" and abs(x["zz"] - 30.0) < 0.001 and x["iso"] == 2.0


def test_nics_without_a_normal_keeps_the_log_axis(tmp_path):
    """向きが決められないとき（Bq が 1 個、または環の面の中に並ぶ）は、log の z 軸の成分のままにして、その印を付けること。"""
    atoms, n = tilted_ring(30)
    single = atoms[:7]
    in_plane = atoms[:7] + [(0, 0.0, 1.0, 0.0), (0, 0.0, 2.0, 0.0)]
    for case in (single, in_plane):
        text = job("#p nmr=giao b3lyp/6-31g(d) nosymm", -230.0, extra=oriented(case) + shielding(case, n, 30.0, -12.0))
        bq = [x for x in parse_log(write(tmp_path, text))["nmr"] if x["el"] == "Bq"]
        assert [x["axis"] for x in bq] == ["z"] * len(bq)
        assert abs(bq[0]["zz"] - (42.0 * n[2] ** 2 - 12.0)) < 0.001


def conv(force, ok, pred="-1.500000D-04"):
    return ("         Item               Value     Threshold  Converged?\n"
            f" Maximum Force            {force:.6f}     0.000450     {ok}\n RMS     Force            0.000100     0.000300     YES\n"
            " Maximum Displacement     0.050000     0.001800     NO \n RMS     Displacement     0.010000     0.001200     NO \n"
            f" Predicted change in Energy={pred}\n")


def test_freq_convergence_table_is_not_an_opt_step(tmp_path):
    """振動計算が出す収束の表は、最適化のステップに数えず、力の確認として別に読むこと。"""
    opt = job("#p opt freq b3lyp/6-31g(d)", -76.4, extra=conv(0.0001, "YES", "-1.0D-08"), end=END) + NEXT
    freq = job("#N Geom=AllCheck Guess=TCheck SCRF=Check GenChk RB3LYP/6-31G(d) Freq", -76.4,
               extra=freq_block([1600.0, 3600.0, 3700.0], -76.39, -76.37) + conv(0.0015, "NO"))
    r = parse_log(write(tmp_path, opt + freq))
    assert len(r["opt_steps"]) == 1 and r["opt_steps"][0]["max_force"] == 0.0001
    assert r["freq_conv"]["flags"] == [False, True, False, False] and r["freq_conv"]["max_force"] == 0.0015
    assert abs(r["freq_conv"]["predicted"] + 1.5e-4) < 1e-12


def test_d_function_type(tmp_path):
    for text, want in ((" Standard basis: 6-31G(d) (6D, 7F)\n", "6D"), (" General basis read from cards:  (5D, 7F)\n", "5D"), ("", None)):
        assert parse_log(write(tmp_path, job("#p b3lyp/6-31g(d)", -76.4, extra=text)))["d_type"] == want


def test_orbitals_of_an_unfinished_optimization(tmp_path):
    """途中で止まった最適化では、軌道は最初の構造、E は最後の構造のものになる。そのことが分かるようにすること。"""
    more = geometry(0.1) + " SCF Done:  E(RB3LYP) =  -76.410000000     A.U. after   10 cycles\n"
    stopped = parse_log(write(tmp_path, job("#p opt b3lyp/6-31g(d)", -76.4, extra=more, end="")))
    assert stopped["e_scf"] == -76.41 and stopped["mo_not_last"]
    pop = " Alpha  occ. eigenvalues --  -19.10000  -1.00000  -0.50000  -0.35000  -0.28000\n Alpha virt. eigenvalues --    0.07000\n"
    done = parse_log(write(tmp_path, job("#p opt b3lyp/6-31g(d)", -76.4, extra=more + pop)))
    assert not done["mo_not_last"] and done["homo_energy"] == -0.28


def test_last_structure_when_a_later_job_has_no_symmetry(tmp_path):
    """nosymm の計算には Standard orientation が出ない。前の計算の古い構造を残さないこと。"""
    second = job("#p b3lyp/6-31g(d) nosymm", -76.5).replace("Standard", "Input").replace(f"{0.761:12.6f}", f"{0.800:12.6f}", 1)
    r = parse_log(write(tmp_path, job("#p opt b3lyp/6-31g(d)", -76.4) + NEXT + second))
    assert r["geometry_kind"] == "input" and r["geometry"][1]["y"] == 0.8
