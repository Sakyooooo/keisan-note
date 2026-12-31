"""Gaussian 出力ファイル（.log / .out）のパーサー。

ファイルは1行ずつストリームで読み、必要な値だけを拾う（大きな log でもメモリを使いすぎない）。
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .common import formula_from_symbols, open_stream, parse_duration, symbol
from .route import parse_route

_FLOAT = re.compile(r"-?\d+\.\d+")
_SCF = re.compile(r"SCF Done:\s+E\((\S+)\)\s+=\s+(-?\d+\.\d+)")
_ERR_LINK = re.compile(r"Error termination via Lnk1e in .*?l(\d+)\.exe")
_ERR_REQ = re.compile(r"Error termination request processed by link (\d+)")
_CHARGE = re.compile(r"Charge\s*=\s*(-?\d+)\s+Multiplicity\s*=\s*(\d+)")
_NIMAG = re.compile(r"(\d+)\s+imaginary frequencies \(negative Signs\)")
_S2 = re.compile(r"S\*\*2 before annihilation\s+(-?[\d.]+),\s+after\s+(-?[\d.]+)")
_S2_PLAIN = re.compile(r"<S\*\*2>=\s*(-?[\d.]+)")
_ISO = re.compile(r"^\s*(\d+)\s+(\S+)\s+Isotropic\s*=\s*(-?[\d.]+)\s+Anisotropy\s*=\s*(-?[\d.]+)")
_TENSOR = re.compile(r"[XYZ][XYZ]=\s*(-?[\d.]+)")
# 「Standard basis: 6-31G(d) (6D, 7F)」「General basis read from cards:  (5D, 7F)」：d 関数を 6 個使うか 5 個か
_D_TYPE = re.compile(r"basis.*\((5D|6D), *(?:7F|10F)\)")
_PRED = re.compile(r"Predicted change in Energy=\s*(-?\d+\.\d+)D([+-]\d+)")
_SCAN_INIT = re.compile(r"!\s+\S+\s+([RADL]\([\d,]+\))\s+(-?[\d.]+)\s+Scan")
_TEMP = re.compile(r"Temperature\s+(-?[\d.]+)\s+Kelvin\.\s+Pressure\s+(-?[\d.]+)\s+Atm")
_DATE = re.compile(r"^\s+(\d{1,2}-[A-Za-z]{3}-\d{4})\s*$")
# MP2・二重混成汎関数・CCSD・CCSD(T) の全エネルギー（SCF Done のあとに別の行で出る）
_POST_SCF = re.compile(r"(?:EUMP2|^\s*E2\([^)]*\)\s*=\s*\S+\s+E\([^)]*\)|(?<![A-Za-z])E\(CORR\)|CCSD\(T\))\s*=\s*(-?\d+\.\d+)D([+-]\d+)")

# 失敗理由のヒントになるメッセージ（log の中から拾う）
NOTABLE_MESSAGES = (
    "Bend failed", "Tors failed", "Linear angle in", "FormBX had a problem", "Number of steps exceeded",
    "Convergence failure", "Problem with the distance matrix", "Small interatomic distances",
    "Atoms too close", "could not allocate memory", "Erroneous write", "Erroneous read",
    "Inaccurate quadrature", "Optimization stopped", "Wanted an Integer", "QPErr",
    "End of file in ZSymb", "Illegal", "malloc failed", "Out-of-memory", "No such file",
    "Error in internal coordinate system", "Linear search skipped", "Unable to Allocate",
)


def _is_dashes(line: str) -> bool:
    s = line.strip()
    return len(s) >= 5 and set(s) == {"-"}


def _unwrap(lines: list[str], width: int) -> str:
    """route とタイトルを元の 1 行に戻す。Gaussian は単語の途中でも決まった幅（70 文字）で折り返すので、空白を足さずに
    つなぐ。行末の空白が消えている行は、幅まで空白を補う。"""
    if not lines:
        return ""
    return "".join(s.ljust(width) for s in lines[:-1]) + lines[-1]


def split_jobs(steps: list[dict]) -> list[list[dict]]:
    """ステップを、入力に書いた計算ごとにまとめる。opt freq のように Gaussian が自分で続ける計算（guess=tcheck）は前と同じ組"""
    jobs: list[list[dict]] = []
    for s in steps:
        internal = "guess=tcheck" in (s["route"] or "").lower().replace(" ", "")
        if jobs and (internal or not s["route"]):
            jobs[-1].append(s)
        else:
            jobs.append([s])
    return jobs


def _main_job(jobs: list[list[dict]]) -> int:
    """この log を代表する計算の番号。--Link1-- で条件の違う計算をつなげたとき、値と条件を取り違えないために決める。
    G のある計算 → 構造最適化 → 最初の計算の順。"""
    for want in (lambda s: s["g"] is not None, lambda s: "opt" in parse_route(s["route"] or "")["job_types"]):
        hits = [i for i, j in enumerate(jobs) if any(want(s) and s["e_scf"] is not None for s in j)]
        if hits:
            return hits[-1]
    return 0


def _bq_normals(atoms: list) -> dict[int, tuple]:
    """NICS 用に縦に並べた Bq（環の中心と、その上下など）の、並びの向き＝環の法線（原子番号 → 単位ベクトル）。
    atoms は (原子番号 Z, x, y, z)。近い Bq が 1 直線に並び、まわりの環の原子がその直線に垂直な面にあるときだけ返す。"""
    pos = [a[1:] for a in atoms]
    bqs = [i for i, a in enumerate(atoms) if a[0] <= 0]

    def sub(a, b):
        return tuple(x - y for x, y in zip(a, b))

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    out: dict[int, tuple] = {}
    for i in bqs:
        near = [j for j in bqs if j != i and 0.05 < math.dist(pos[i], pos[j]) <= 3.2]
        if not near:
            continue
        far = max(near, key=lambda j: math.dist(pos[i], pos[j]))
        v = sub(pos[far], pos[i])
        n = tuple(x / math.sqrt(dot(v, v)) for x in v)
        if any(abs(dot(sub(pos[j], pos[i]), n)) < 0.99 * math.dist(pos[i], pos[j]) for j in near):
            continue  # 面や格子に並べた Bq では向きが決まらない
        # 環の原子：重原子にいちばん近い Bq（環の中心）から見て、いちばん近い重原子と同じくらいの距離にあるもの
        heavy = [q for z, *q in atoms if z > 1]
        if len(heavy) < 3:
            continue
        lo, mid = min((min(math.dist(q, pos[j]) for q in heavy), pos[j]) for j in (i, *near))
        ring = [q for q in heavy if math.dist(q, mid) <= 1.4 * lo + 0.1]
        if len(ring) < 3:
            continue
        hs = [dot(sub(q, pos[i]), n) for q in ring]
        rs = [math.sqrt(max(math.dist(q, pos[i]) ** 2 - h * h, 0.0)) for q, h in zip(ring, hs)]
        mean = sum(hs) / len(hs)
        if min(rs) >= 0.5 and math.sqrt(sum((h - mean) ** 2 for h in hs) / len(hs)) <= 0.35 * max(rs):
            out[i + 1] = n
    return out


def _nics_zz(nmr: list[dict], atoms: list | None) -> None:
    """Bq の遮蔽テンソルから NICS(zz) 用の成分を決める。環の法線が分かればその方向（axis＝normal）、分からなければ
    log の座標の z 軸の成分のまま（axis＝z）。構造が z 軸にそろっていない計算（nosymm など）では、この 2 つは違う値になる。"""
    normals = _bq_normals(atoms or [])
    for x in nmr:
        t = x.pop("_t", None) or []
        if len(t) != 9:
            continue
        x["zz"], x["axis"] = t[8], "z"
        n = normals.get(x["atom_index"])
        if n and x["el"] == "Bq":
            x["zz"] = round(sum(n[a] * t[3 * a + b] * n[b] for a in range(3) for b in range(3)), 4)
            x["axis"] = "normal"


def parse_log(path: str | Path) -> dict:
    from .orca import is_orca_output, parse_orca_out
    if is_orca_output(path):  # .out / .log が ORCA の出力なら ORCA のパーサーへ
        return parse_orca_out(path)
    steps: list[dict] = []
    step = None

    def new_step():
        nonlocal step
        step = {"route": None, "normal": False, "error_link": None, "charge": None, "multiplicity": None,
                "scf_method": None, "e_scf": None, "g": None, "d_type": None, "freq_conv": None,
                # 軌道エネルギー（占有・空、α・β）と電子数。あとで代表の計算のものを取り出す
                "_occ": {"Alpha": [], "Beta": []}, "_virt": {"Alpha": [], "Beta": []}, "_mo_scf": 0, "_last_scf": 0}
        steps.append(step)

    new_step()

    res: dict = {
        "version": None, "run_date": None, "link0": {}, "title": None,
        "charge": None, "multiplicity": None, "stoichiometry": None, "n_atoms": None,
        "scf_method": None, "e_scf": None, "n_scf": 0,
        "opt_steps": [], "opt_completed": 0, "opt_stopped": 0,
        "frequencies": [], "ir_intensities": [], "n_imag": None,
        "zpe": None, "e_thermal": None, "h": None, "g": None, "temperature": None, "pressure": None,
        "s2_before": None, "s2_after": None,
        "alpha_occ_n": None, "homo_energy": None, "lumo_energy": None,
        "beta_occ_n": None, "beta_homo_energy": None, "beta_lumo_energy": None,
        "n_alpha": None, "n_beta": None, "n_mo": None,
        "mo_not_last": False, "d_type": None, "freq_conv": None,
        "nmr": [], "cpu_time_s": 0.0, "elapsed_s": 0.0, "finished_at": None,
        "messages": [], "scan_label": None, "scan_initial": None, "scan_points": [],
        "geometry": None, "geometry_kind": None, "truncated_tail": None,
    }
    messages: dict[str, str] = {}
    last_scf = None
    conv_left = 0
    conv_cur: dict = {}
    conv_to: list = []  # 読んでいる収束の表を入れる先（最適化のステップか、振動計算の表）
    freq_convs: list = []
    # route / title
    prev_dash = False
    route_buf: list[str] | None = None
    after_route = False
    title_buf: list[str] | None = None
    title_done = False
    # 方位ブロック
    orient_kind = None
    orient_skip = 0
    orient_rows: list = []
    last_std = None
    last_inp = None
    n_imag_next = None
    # NMR
    nmr_cur = None
    nmr_left = 0
    nmr_atoms = None
    # scan
    param_table = False
    pending_point = None
    saw_header = False
    n_lines = 0

    with open_stream(path) as fh:
        for line in fh:
            n_lines += 1
            if not line.endswith("\n") and "termination" not in line:
                break  # 途中で切れた log の最後の行。数字が欠けているかもしれないので使わない
            # --- 進行中のブロック ---
            if orient_kind is not None:
                if orient_skip > 0:
                    orient_skip -= 1
                    continue
                if _is_dashes(line):
                    if orient_kind == "std":
                        last_std = orient_rows
                    else:
                        # 新しい構造の始まり。Standard orientation はこのあとに出る（nosymm の計算では出ない）ので、前のものは使わない
                        last_inp, last_std = orient_rows, None
                    orient_kind = None
                    continue
                p = line.split()
                if len(p) >= 6:
                    try:
                        orient_rows.append((int(p[1]), float(p[3]), float(p[4]), float(p[5])))
                    except ValueError:
                        pass
                continue
            if route_buf is not None:
                if _is_dashes(line):
                    step["route"] = _unwrap(route_buf, len(line.strip())).strip()
                    route_buf = None
                    after_route = True
                    prev_dash = True
                else:
                    route_buf.append(line.rstrip("\r\n")[1:])
                continue
            if title_buf is not None:
                if _is_dashes(line):
                    res["title"] = _unwrap(title_buf, len(line.strip())).strip()
                    title_buf = None
                    title_done = True
                else:
                    title_buf.append(line.rstrip("\r\n")[1:])
                continue
            if conv_left > 0:
                p = line.split()
                if len(p) >= 4 and p[-1] in ("YES", "NO"):
                    name = " ".join(p[:-3]).lower()
                    try:
                        val = float(p[-3].replace("D", "E"))
                    except ValueError:
                        val = None
                    if name.startswith("maximum force"):
                        conv_cur["max_force"] = val
                    elif name.startswith("rms     force") or name.startswith("rms force"):
                        conv_cur["rms_force"] = val
                    elif name.startswith("maximum displacement"):
                        conv_cur["max_disp"] = val
                    elif name.startswith("rms     displacement") or name.startswith("rms displacement"):
                        conv_cur["rms_disp"] = val
                    conv_cur.setdefault("flags", []).append(p[-1] == "YES")
                    conv_left -= 1
                    if conv_left == 0:
                        conv_to.append(conv_cur)
                    continue
                conv_left = 0
                conv_to.append(conv_cur)
            if nmr_left > 0:
                nmr_left -= 1
                if nmr_cur is not None:
                    nmr_cur["_t"].extend(float(v) for v in _TENSOR.findall(line))
                continue

            # --- 1行ごとの判定 ---
            if after_route and not title_done:
                s = line.strip()
                if _is_dashes(line):
                    title_buf = []
                    after_route = False
                    continue
                if s and not re.match(r"^\d+/", s):
                    after_route = False
            if line.startswith(" #") and prev_dash and step["route"] is None:
                route_buf = [line.rstrip("\r\n")[1:]]
                prev_dash = False
                continue
            prev_dash = _is_dashes(line)
            if prev_dash:
                if param_table and pending_point is not None and pending_point.get("_rows"):
                    param_table = False
                continue

            if "SCF Done" in line:
                m = _SCF.search(line)
                if m:
                    last_scf = float(m.group(2))
                    step["scf_method"], step["e_scf"] = m.group(1), last_scf
                    res["n_scf"] += 1
                    step["_last_scf"] = res["n_scf"]
                continue
            if "D+" in line and step["e_scf"] is not None and ("EUMP2 =" in line or line.startswith(" E2(") or "E(CORR)=" in line
                                                               or "CCSD(T)=" in line):
                m = _POST_SCF.search(line)
                if m:
                    step["e_scf"] = last_scf = round(float(m.group(1)) * 10 ** int(m.group(2)), 10)
                continue
            if "Converged?" in line and "Threshold" in line:
                conv_left = 4
                if step["route"] is None or "opt" in step["route"].lower():
                    conv_cur, conv_to = {"step": len(res["opt_steps"]) + 1, "e_scf": last_scf}, res["opt_steps"]
                else:  # 振動計算：同じ構造で力を計算し直した結果。最適化のステップには数えない
                    conv_cur, conv_to = {}, freq_convs
                continue
            if "Predicted change in Energy=" in line:
                m = _PRED.search(line)
                if m and conv_to is freq_convs and freq_convs:
                    freq_convs[-1]["predicted"] = float(m.group(1)) * 10 ** int(m.group(2))
                    step["freq_conv"] = freq_convs[-1]
                continue
            if line.startswith(" Optimization completed") or line.startswith(" Optimization stopped"):
                ok = "completed" in line
                if ok:
                    res["opt_completed"] += 1
                else:
                    res["opt_stopped"] += 1
                if res["scan_label"] and step is steps[0]:
                    pending_point = {"converged": ok, "e_scf": last_scf, "value": None, "_rows": 0}
                    res["scan_points"].append(pending_point)
                if not ok:
                    messages.setdefault("Optimization stopped", line.strip())
                continue
            if param_table:
                if line.startswith(" !") and "Definition" not in line:
                    pending_point["_rows"] += 1
                    if res["scan_label"] and (" " + res["scan_label"] + " ") in line:
                        p = line.split()
                        try:
                            pending_point["value"] = float(p[3])
                        except (IndexError, ValueError):
                            pass
                        param_table = False
                continue
            if "Optimized Parameters" in line and pending_point is not None and pending_point["value"] is None:
                param_table = True
                continue
            if "orientation:" in line:
                if "Standard orientation:" in line:
                    orient_kind, orient_skip, orient_rows = "std", 4, []
                elif "Input orientation:" in line:
                    orient_kind, orient_skip, orient_rows = "inp", 4, []
                continue
            if "eigenvalues --" in line:
                vals = [float(x) for x in _FLOAT.findall(line.split("--", 1)[1])]
                spin = "Beta" if " Beta " in line else "Alpha"
                if " occ." in line:
                    if step["_virt"][spin]:  # 空軌道まで読んだあとの占有軌道は、次の構造の新しい表
                        step["_occ"][spin], step["_virt"][spin] = [], []
                    step["_occ"][spin].extend(vals)
                    step["_mo_scf"] = res["n_scf"]
                elif " virt." in line:
                    step["_virt"][spin].extend(vals)
                continue
            if "Isotropic =" in line:
                m = _ISO.match(line)
                if m:
                    nmr_cur = {"atom_index": int(m.group(1)), "el": m.group(2), "iso": float(m.group(3)),
                               "aniso": float(m.group(4)), "zz": None, "_t": []}
                    res["nmr"].append(nmr_cur)
                    nmr_left = 3
                continue
            if "Magnetic shielding tensor" in line:
                res["nmr"], nmr_atoms = [], last_std or last_inp
                continue
            if step["d_type"] is None and ("5D," in line or "6D," in line):
                m = _D_TYPE.search(line)
                if m:
                    step["d_type"] = m.group(1)
                continue
            if " Frequencies --" in line and "---" not in line:
                res["frequencies"].extend(float(x) for x in _FLOAT.findall(line.split("--", 1)[1]))
                continue
            if " IR Inten    --" in line:
                res["ir_intensities"].extend(float(x) for x in _FLOAT.findall(line.split("--", 1)[1]))
                continue
            if "Harmonic frequencies (cm**-1)" in line:
                res["frequencies"], res["ir_intensities"] = [], []
                res["n_imag"], n_imag_next = n_imag_next, None
                continue
            if "imaginary frequencies" in line:
                m = _NIMAG.search(line)
                if m:
                    n_imag_next = int(m.group(1))  # この行は「Harmonic frequencies」の前に出る。虚振動がなければ出ない
                continue
            if "Zero-point correction=" in line:
                v = _FLOAT.findall(line)
                if v:
                    res["zpe"] = float(v[0])
                continue
            if "Sum of electronic and thermal" in line:
                v = _FLOAT.findall(line)
                if not v:
                    continue
                v = float(v[-1])
                if "Free Energies" in line:
                    res["g"] = step["g"] = v
                elif "Enthalpies" in line:
                    res["h"] = v
                else:
                    res["e_thermal"] = v
                continue
            if " Temperature " in line and "Kelvin" in line:
                m = _TEMP.search(line)
                if m:
                    res["temperature"], res["pressure"] = float(m.group(1)), float(m.group(2))
                continue
            if "S**2" in line:
                m = _S2.search(line)
                if m:
                    step["s2_before"], step["s2_after"] = float(m.group(1)), float(m.group(2))
                continue
            if "Charge =" in line and "Multiplicity" in line:
                m = _CHARGE.search(line)
                if m and step["charge"] is None:
                    step["charge"], step["multiplicity"] = int(m.group(1)), int(m.group(2))
                continue
            if "Stoichiometry" in line:
                p = line.split()
                if len(p) >= 2:
                    res["stoichiometry"] = p[1]
                continue
            if "NBsUse=" in line:
                m = re.search(r"NBsUse=\s*(\d+)", line)
                if m:
                    step["n_mo"] = int(m.group(1))  # 開殻の cube では β の MO 番号がこの数だけずれる
                continue
            if "alpha electrons" in line and "beta electrons" in line:
                m = re.search(r"(\d+)\s+alpha electrons\s+(\d+)\s+beta electrons", line)
                if m:
                    step["n_alpha"], step["n_beta"] = int(m.group(1)), int(m.group(2))
                continue
            if res["n_atoms"] is None and "NAtoms=" in line:
                m = re.search(r"NAtoms=\s*(\d+)", line)
                if m:
                    res["n_atoms"] = int(m.group(1))
                continue
            if "Scan" in line and line.startswith(" !") and res["scan_label"] is None:
                m = _SCAN_INIT.search(line)
                if m:
                    res["scan_label"] = m.group(1)
                    res["scan_initial"] = float(m.group(2))
                continue
            if "termination" in line:
                if "Normal termination" in line:
                    step["normal"] = True
                    m = re.search(r" at (.+?)\.?\s*$", line)
                    res["finished_at"] = m.group(1) if m else None
                    continue
                m = _ERR_LINK.search(line) or _ERR_REQ.search(line)
                if m and step["error_link"] is None:
                    step["error_link"] = int(m.group(1))
                    continue
            if ("Link1:" in line and "Proceeding to internal job step" in line) or (
                    "Entering Gaussian System" in line and step["route"] is not None):  # 2 つの log をつなげたファイル（>> など）
                new_step()
                prev_dash = False
                continue
            if "Job cpu time" in line:
                d = parse_duration(line)
                if d:
                    res["cpu_time_s"] += d
                continue
            if "Elapsed time" in line:
                d = parse_duration(line)
                if d:
                    res["elapsed_s"] += d
                continue
            if not saw_header:
                if line.startswith(" Gaussian ") and ":" in line and "Rev" in line:
                    res["version"] = line.split(":", 1)[1].split()[0]
                    continue
                m = _DATE.match(line)
                if m and res["version"]:
                    res["run_date"] = m.group(1)
                    continue
                if line.startswith(" %"):
                    s = line.strip()[1:]
                    if "=" in s:
                        k, v = s.split("=", 1)
                        res["link0"][k.strip().lower()] = v.strip()
                    continue
                if step["route"] is not None:
                    saw_header = True
            for msg in NOTABLE_MESSAGES:
                if msg in line and msg not in messages and "polarization" not in line:
                    messages[msg] = line.strip()
                    break

    # 末尾の数行（途中で切れた log の確認用）
    try:
        with open(path, "rb") as fb:
            fb.seek(0, 2)
            size = fb.tell()
            fb.seek(max(0, size - 600))
            tail_txt = fb.read().decode("utf-8", errors="replace").replace("\r", "")
            res["truncated_tail"] = tail_txt.strip().split("\n")[-3:]
    except OSError:
        pass

    # 代表の計算（--Link1-- で条件の違う計算が続くときは、値も条件もこの計算のものにそろえる）
    jobs = split_jobs(steps)
    res["main_job"] = _main_job(jobs)
    main = jobs[res["main_job"]]
    for k in ("e_scf", "scf_method", "charge", "multiplicity", "s2_before", "s2_after", "n_alpha", "n_beta", "n_mo",
              "d_type", "freq_conv"):
        res[k] = next((s[k] for s in reversed(main) if s.get(k) is not None), None)
    _nics_zz(res["nmr"], nmr_atoms)
    occ = next((s for s in reversed(main) if s["_occ"]["Alpha"]), None)
    if occ:
        # 最適化の途中で止まった log には、最初の構造の軌道しか出ていない（E と構造は最後のもの）
        res["mo_not_last"] = occ["_mo_scf"] < max(s["_last_scf"] for s in main)
        for spin, pre in (("Alpha", ""), ("Beta", "beta_")):
            o, v = occ["_occ"][spin], occ["_virt"][spin]
            if o:
                res["alpha_occ_n" if spin == "Alpha" else "beta_occ_n"] = len(o)
                res[pre + "homo_energy"] = o[-1]
            if v:
                res[pre + "lumo_energy"] = v[0]
    # 終了状態
    res["steps"] = [{k: v for k, v in s.items() if not k.startswith("_")} for s in steps]
    n_normal = sum(1 for s in steps if s["normal"])
    err = next((s["error_link"] for s in steps if s["error_link"] is not None), None)
    if err is not None:
        status = "error"
    elif n_normal == 0:
        status = "incomplete"
    elif n_normal < len(steps):
        status = "incomplete"
    else:
        status = "normal"
    res["status"] = status
    res["error_link"] = err
    res["n_steps"] = len(steps)
    res["n_normal"] = n_normal
    res["messages"] = list(messages.values())

    # route（代表の計算）。ジョブの種類は全部のステップから集める
    route = main[0]["route"] or ""
    rinfo = parse_route(route) if route else {}
    job_types = list(rinfo.get("job_types", []))
    for s in steps:
        if s["route"] and s is not main[0]:
            for j in parse_route(s["route"]).get("job_types", []):
                if j not in job_types and j != "sp":
                    job_types.append(j)
    if res["scan_label"] and "scan" not in job_types:
        job_types.append("scan")
    res["route_info"] = rinfo
    res["route"] = route
    res["job_types"] = job_types

    # 構造：最後の Standard orientation（なければ Input orientation）
    geo = last_std or last_inp
    if geo:
        res["geometry_kind"] = "standard" if last_std else "input"
        res["geometry"] = [{"el": symbol(z) if z > 0 else "Bq", "x": x, "y": y, "z": zz} for z, x, y, zz in geo]
        if res["n_atoms"] is None:
            res["n_atoms"] = len([a for a in res["geometry"] if a["el"] != "Bq"])
    if res["stoichiometry"]:
        res["formula"] = re.sub(r"\(.*\)$", "", res["stoichiometry"])
    elif res["geometry"]:
        res["formula"] = formula_from_symbols([a["el"] for a in res["geometry"]])
    else:
        res["formula"] = None

    # 振動
    if res["frequencies"]:
        res["n_imag"] = max(res["n_imag"] or 0, sum(1 for f in res["frequencies"] if f < 0))
        res["lowest_freq"] = min(res["frequencies"])
    else:  # 振動数の表の手前で切れた log
        res["n_imag"], res["lowest_freq"] = n_imag_next if n_imag_next is not None else res["n_imag"], None

    for p in res["scan_points"]:
        p.pop("_rows", None)
    res["n_lines"] = n_lines
    return res
