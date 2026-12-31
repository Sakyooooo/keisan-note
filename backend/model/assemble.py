"""ファイル → 計算へのまとめ（設計書 7.1）と、派生テーブルの作り直し。

- 基本は stem の一致。同じフォルダを優先し、なければルート全体で一意なら採用
- .sh の入出力名もキーにする（log も com もない計算は .sh から「log未取得」の計算として作る）
- 「 - コピー」「-1」などの付いた名前は別計算として扱い、整理候補に出す
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

from ..parsers.log import split_jobs
from ..parsers.route import basis_size_score, parse_route, pretty_basis, pretty_method
from .groups import auto_groups, is_copy_name
from .lineage import build_edges, chk_base
from .status import decide, hint
from .summary import build_summary, main_basis, solvent_text

CALC_EXTS = (".log", ".out", ".com", ".gjf", ".inp", ".fchk", ".fch")
# ORCA が計算名（%base）の後ろに付けて書き出すファイル
ORCA_AUX = (".molden.input", ".molden", ".gbw", ".hess", ".engrad", ".opt", "_trj.xyz", ".xyz", ".property.txt", "_property.txt", ".densities",
            ".densitiesinfo", ".cpcm", ".cpcm_corr", ".bibtex", ".uno", ".qro", ".loc", ".nbo", ".interp",
            ".allxyz", ".scfp", ".scfr", ".scfgrad", ".mdrestart", "_scanprocess.xyz", ".relaxscanact.dat",
            ".relaxscanscf.dat", ".spectrum", ".out.engrad")
LINK_KINDS = ("oldchk", "geom_check", "manual", "moinp", "xyzfile")
CUBE_RE = re.compile(r"_mo\d+.*$", re.I)


def _load_files(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM files ORDER BY path"):
        d = dict(r)
        d["parsed"] = json.loads(d["parsed_json"]) if d["parsed_json"] else None
        del d["parsed_json"]
        out.append(d)
    return out


class Assembler:
    def __init__(self, files: list[dict]):
        self.files = files
        self.calcs: list[dict] = []
        self.by_key: dict[str, dict] = {}

    # --- 計算の作成と検索 ---
    def new_calc(self, name: str, d: str) -> dict:
        key = (d + "/" if d else "") + name
        if key in self.by_key:
            return self.by_key[key]
        c = {"key": key, "name": name, "dir": d, "files": [], "log": None, "com": None, "fchk": None, "shs": [],
             "cubes": [], "chks": [], "generated_from": None, "script_dir": None, "is_copy": is_copy_name(name),
             "expected_chk": None}
        self.calcs.append(c)
        self.by_key[key] = c
        return c

    def find(self, name: str, d: str, need=None) -> dict | None:
        """同じフォルダを優先し、なければルート全体で一意なら採用。"""
        k = (d + "/" if d else "") + name
        c = self.by_key.get(k)
        if c is not None and (need is None or need(c)):
            return c
        cands = [c for c in self.calcs if c["name"] == name and (need is None or need(c))]
        if len(cands) == 1:
            return cands[0]
        return None

    def attach(self, c: dict, f: dict, role: str) -> None:
        c["files"].append((f, role))

    def run(self) -> None:
        files = self.files
        logs = [f for f in files if f["ext"] in (".log", ".out")]
        coms = [f for f in files if f["ext"] in (".com", ".gjf", ".inp")]
        shs = [f for f in files if f["ext"] == ".sh"]
        fchks = [f for f in files if f["ext"] in (".fchk", ".fch")]
        chks = [f for f in files if f["ext"] == ".chk"]
        cubes = [f for f in files if f["ext"] in (".cub", ".cube")]

        for f in logs:
            c = self.new_calc(f["stem"], f["dir"])
            c["log"] = f
            self.attach(c, f, "log")
        for f in coms:
            c = self.find(f["stem"], f["dir"], need=lambda c: c["com"] is None and c["log"] is not None)
            if c is None:
                c = self.new_calc(f["stem"], f["dir"])
                if c["com"] is not None:  # 同名の別ファイル（まれ）
                    c = self.new_calc(f["stem"] + f" ({f['ext']})", f["dir"])
            c["com"] = f
            self.attach(c, f, "input")
        for f in shs:
            p = f["parsed"] or {}
            gen_map = {g["output"]: g["source"] for g in p.get("generated", [])}
            for job in p.get("jobs", []):
                stem = job["input"].rsplit(".", 1)[0]
                c = self.find(stem, f["dir"])
                if c is None:
                    c = self.new_calc(stem, f["dir"])
                    c["stub_from_sh"] = True
                c["shs"].append(f)
                self.attach(c, f, "script")
                if job.get("program"):
                    c["stub_program"] = job["program"]
                if job["input"] in gen_map:
                    c["generated_from"] = gen_map[job["input"]]
                    c["script_dir"] = f["dir"]
                    c["gen_input"] = next(g for g in p.get("generated", []) if g["output"] == job["input"])
            for fc in p.get("formchk", []):
                stem = fc["chk"].rsplit(".", 1)[0]
                c = self.find(stem, f["dir"])
                if c is not None and not c.get("expected_chk"):
                    c["expected_chk"] = fc["chk"]
        for f in fchks:
            c = self.find(f["stem"], f["dir"], need=lambda c: c["fchk"] is None)
            if c is None:
                c = self.new_calc(f["stem"], f["dir"])
                if c["fchk"] is not None:
                    c = self.new_calc(f["stem"] + " (fchk)", f["dir"])
            c["fchk"] = f
            self.attach(c, f, "fchk")
        for f in chks:
            c = self.find(f["stem"], f["dir"])
            if c is not None:
                self.attach(c, f, "chk")
        self.orphans = []
        for f in cubes:
            base = CUBE_RE.sub("", f["stem"])
            c = self.find(base, f["dir"])
            if c is None:
                # 同じフォルダの fchk/com の名前の頭と一致するものを探す
                cands = [x for x in self.calcs if x["dir"] == f["dir"] and f["stem"].startswith(x["name"])]
                c = max(cands, key=lambda x: len(x["name"])) if cands else None
            if c is not None:
                c["cubes"].append(f)
                self.attach(c, f, "cube")
            else:
                self.orphans.append(f)
        # .sh だけから作った計算で .com がないとき、同じ %chk を持つ「コピー」の .com を入力として借りる
        for c in self.calcs:
            if c.get("stub_from_sh") and c["com"] is None:
                want = chk_base(c.get("expected_chk") or c["name"] + ".chk")
                for x in self.calcs:
                    if x["is_copy"] and x["com"] is not None and chk_base(((x["com"].get("parsed") or {}).get("chk"))) == want:
                        c["borrowed_com"] = x["com"]
                        break
        self._attach_orca_aux()
        for c in self.calcs:
            self.merge(c)

    def _attach_orca_aux(self) -> None:
        """ORCA の計算に、同じフォルダの「計算名 + .gbw / .hess / .xyz / _trj.xyz …」を付ける。"""
        orca = {}
        for c in self.calcs:
            if _program(c) != "orca":
                continue
            base = ((c["com"] or {}).get("parsed") or {}).get("base") or c["name"]
            orca[(c["dir"], base)] = c
            c["hess"] = None
        if not orca:
            return
        names = {(c["dir"], c["name"]) for c in self.calcs}
        used = {f["id"] for c in self.calcs for f, _ in c["files"]}
        for f in self.files:
            if f["id"] in used:
                continue
            for suf in sorted(ORCA_AUX, key=len, reverse=True):
                if f["name"].lower().endswith(suf):
                    stem = f["name"][: len(f["name"]) - len(suf)]
                    c = orca.get((f["dir"], stem))
                    if c is not None and not (suf == ".xyz" and (f["dir"], f["stem"]) in names and c["name"] != stem):
                        self.attach(c, f, "orca")
                        if suf == ".hess":
                            c["hess"] = f
                    break

    # --- 1つの計算の値をまとめる ---
    def merge(self, c: dict) -> None:
        com = (c["com"] or {}).get("parsed") or {}
        c["input_note"] = None
        if not com and c.get("borrowed_com"):
            com = c["borrowed_com"].get("parsed") or {}
            c["input_note"] = f"入力は「{c['borrowed_com']['name']}」から推定（同じ %chk）"
        elif not com and c.get("gen_input") and c["gen_input"].get("route"):
            g = c["gen_input"]
            com = {**parse_route(g["route"]), "basis_map": g.get("basis_map") or {}, "ecp_map": g.get("ecp_map") or {},
                   "chk": g.get("chk")}
            c["input_note"] = "入力は .sh 内のスクリプトが生成（route と基底はスクリプトから読み取り）"
        log = (c["log"] or {}).get("parsed") or {}
        fk = (c["fchk"] or {}).get("parsed") or {}
        # --Link1-- で条件の違う計算をつなげた入力では、log の代表の計算（エネルギーの出どころ）と同じ番号の条件を使う
        k = log.get("main_job") or 0
        if k and len(com.get("more_jobs") or []) >= k:
            com = {**com, **com["more_jobs"][k - 1]}
        c["_com"], c["_log"], c["_fchk"] = com, log, fk
        c["program"] = _program(c)
        if c["program"] == "orca" and not com.get("route") and log.get("input"):
            com = log["input"]  # .inp がなくても、.out の先頭に入力のエコーがある
            c["input_note"] = "入力は .out の先頭（INPUT FILE）から読み取り"
        rinfo = {}
        ran = (log.get("route_info") or {}) if c["program"] == "gaussian" else {}
        has_value = log.get("e_scf") is not None
        if com.get("route"):
            diff = _cond_diff(com, ran, log) if ran.get("route") else []
            name = c["com"]["name"] if c["com"] else None
            if diff and has_value:
                # 値は log のものなので、条件も log（実際に計算した route）に合わせる。計算したあとで .com を書き換えると食い違う
                if name:
                    c["input_note"] = f"いまの {name} は log と条件が違います（{'、'.join(diff)}）。ここには、値と同じ log の条件を出しています"
                keep = com.get("route_basis") == ran.get("route_basis")  # gen の中身は .com にしか書いていない
                com = {**com, **ran, "basis_map": com.get("basis_map") if keep else {}, "ecp_map": com.get("ecp_map") if keep else {}}
            elif diff and name:  # 入力の誤りなどで、値が出る前に止まった log
                c["input_note"] = f"log は、いまの {name} と違う入力で計算して、値が出る前に止まったものです。ここには、いまの {name} の条件を出しています"
            rinfo = com
            more = com.get("more_jobs") or []
            n_log = len(split_jobs(log["steps"])) if more and log.get("steps") else 0
            if 0 < n_log <= len(more):
                c["input_note"] = "。".join(filter(None, [
                    c["input_note"], f"入力には計算が {len(more) + 1} つ（--Link1--）ありますが、log には {n_log} つ目までしかありません"]))
        elif log.get("route"):
            rinfo = log.get("route_info") or {}
        elif fk.get("route"):
            rinfo = parse_route(fk["route"])
        c["route"] = rinfo.get("route") or ""
        jt = list(log.get("job_types") or [])
        for j in rinfo.get("job_types", []):
            if j not in jt:
                jt.append(j)
        if "modredundant" in jt:
            jt.remove("modredundant")
        if not jt and fk.get("job_type"):
            jt = [fk["job_type"].lower()]
        c["job_types"] = jt
        method = rinfo.get("method")
        if not method and log.get("scf_method"):
            m = log["scf_method"].lower()
            method = m[1:] if m[:1] in ("r", "u") else m
        if not method and fk.get("method"):
            m = fk["method"].lower()
            method = m[1:] if m[:1] in ("r", "u") else m
        c["method"] = method
        bm = com.get("basis_map") or {}
        if not bm and rinfo.get("route_basis") and rinfo["route_basis"] not in ("gen", "genecp") and not rinfo.get("basis_check"):
            bm = {"*": rinfo["route_basis"]}
        if not bm and fk.get("basis") and fk["basis"].lower() not in ("gen", "genecp"):
            bm = {"*": fk["basis"]}
        # chk から引き継ぐ指定。親の計算が分かってから埋める（_inherit_chk）
        c["scrf_check"], c["basis_check"] = bool(rinfo.get("scrf_check")), bool(rinfo.get("basis_check")) and not bm
        c["basis_unknown"] = not bm and (rinfo.get("route_basis") in ("gen", "genecp") or c["basis_check"]
                                         or (fk.get("basis") or "").lower() in ("gen", "genecp"))
        _set_basis(c, bm, com.get("ecp_map") or {})
        c["solvent_model"], c["solvent"] = rinfo.get("solvent_model"), rinfo.get("solvent")
        if c["scrf_check"]:
            c["solvent_model"], c["solvent"] = "SCRF", "chk から引き継ぎ・不明"
        c["dispersion"] = rinfo.get("dispersion")
        c["geom_check"] = rinfo.get("geom_check", False)
        for k in ("charge", "multiplicity"):
            c[k] = next((x[k] for x in ((log, com, fk) if has_value else (com, log, fk)) if x.get(k) is not None), None)
        c["title"] = com.get("title") or log.get("title") or fk.get("title") or ""
        link0 = log.get("link0") or {}
        c["chk"] = com.get("chk") or link0.get("chk") or c.get("expected_chk")
        if not c["chk"] and c.get("stub_from_sh"):
            c["chk"] = c["name"] + ".chk"
        c["oldchk"] = com.get("oldchk") or link0.get("oldchk")
        c["xyzfile"] = com.get("xyzfile")
        if c["program"] == "orca":
            # ORCA の「chk」は計算名（%base）.gbw。%moinp で読む .gbw を親として扱う
            c["chk"] = (com.get("base") or c["name"]) + ".gbw"
        c["n_bq"] = com.get("n_bq") or len([a for a in (log.get("geometry") or []) if a["el"] == "Bq"])

        has_sh = bool(c["shs"])
        c["status"] = decide(log or None, fk or None, bool(c["com"]), has_sh)
        c["error_link"] = log.get("error_link")
        req = None
        for s in c["shs"]:
            r = (s.get("parsed") or {}).get("elapstim_req_s")
            if r:
                req = r
        c["elapstim_req_s"] = req
        c["status_hint"] = hint(c["status"], log or None, c["log"]["mtime"] if c["log"] else None,
                                max((s["mtime"] for s in c["shs"]), default=None), req)
        c["messages"] = log.get("messages") or []

        c["e_scf"] = log.get("e_scf") if log.get("e_scf") is not None else fk.get("scf_energy") or fk.get("total_energy")
        c["scf_method"] = log.get("scf_method") or (fk.get("method") if fk else None)
        for k in ("zpe", "h", "g", "n_imag", "lowest_freq", "s2_before", "s2_after", "temperature", "pressure", "d_type"):
            c[k] = log.get(k)
        if c["s2_after"] is None and fk.get("s2") is not None:
            c["s2_after"] = fk.get("s2")
        if log.get("alpha_occ_n"):
            c["homo_index"], c["homo_energy"], c["lumo_energy"] = log["alpha_occ_n"], log.get("homo_energy"), log.get("lumo_energy")
        elif fk.get("homo_index"):
            c["homo_index"], c["homo_energy"], c["lumo_energy"] = fk["homo_index"], fk.get("homo_energy"), fk.get("lumo_energy")
        else:
            c["homo_index"] = c["homo_energy"] = c["lumo_energy"] = None
        c["cpu_time_s"] = log.get("cpu_time_s") or None
        c["elapsed_s"] = log.get("elapsed_s") or None
        c["finished_at"] = log.get("finished_at")
        c["n_atoms"] = log.get("n_atoms") or fk.get("n_atoms") or com.get("n_atoms")
        c["formula"] = log.get("formula") or fk.get("formula") or com.get("formula")
        if log.get("geometry") and c["program"] == "orca":
            c["structure"], c["structure_source"] = log["geometry"], "ORCA 出力の最終構造"
        elif log.get("geometry"):
            c["structure"], c["structure_source"] = log["geometry"], f"log の最終構造（{'Standard' if log.get('geometry_kind') == 'standard' else 'Input'} orientation）"
        elif fk.get("atoms"):
            c["structure"], c["structure_source"] = fk["atoms"], "fchk の構造"
        elif com.get("atoms"):
            c["structure"], c["structure_source"] = com["atoms"], (".inp の初期構造" if c["program"] == "orca" else ".com の初期構造")
        else:
            c["structure"], c["structure_source"] = None, None
        c["opt_steps"] = log.get("opt_steps") or []
        c["scan_points"] = log.get("scan_points") or []
        c["scan_label"] = log.get("scan_label") or ((com.get("scan_defs") or [{}])[0].get("label") if com.get("scan_defs") else None)
        c["frequencies"] = log.get("frequencies") or []
        c["ir_intensities"] = log.get("ir_intensities") or []
        hs = (c.get("hess") or {}).get("parsed") or {}
        if not c["frequencies"] and hs.get("frequencies"):  # .out に振動がなければ .hess から
            c["frequencies"] = hs["frequencies"]
            c["n_imag"] = hs.get("n_imag")
            c["lowest_freq"] = min(hs["frequencies"])
            if "freq" not in c["job_types"]:
                c["job_types"].append("freq")
        c["nmr"] = log.get("nmr") or []
        times = [f["mtime"] for f, _ in c["files"] if f["ext"] in (".log", ".out", ".fchk", ".com", ".inp")]
        c["sort_time"] = max(times) if times else max((f["mtime"] for f, _ in c["files"]), default=0)
        c["display_name"] = c["name"]


def _set_basis(c: dict, basis_map: dict, ecp_map: dict) -> None:
    c["basis_map"], c["ecp_map"] = basis_map, ecp_map
    mb = main_basis(basis_map, ecp_map)
    c["main_basis"] = pretty_basis(mb) if mb else None
    if not mb and c["basis_unknown"]:
        c["main_basis"] = ("chk の基底（不明）" if c["basis_check"] else
                           "genecp（基底の指定なし）" if c["com"] else "genecp（.com なし）")


def _cond_diff(com: dict, ran: dict, log: dict) -> list[str]:
    """.com と log で違う計算条件（「溶媒：水 → ベンゼン」のような文）。chk から引き継ぐ指定は比べない。"""
    items = [("汎関数", pretty_method(com.get("method")), pretty_method(ran.get("method"))),
             ("基底", com.get("route_basis"), ran.get("route_basis")),
             ("分散補正", com.get("dispersion") or "なし", ran.get("dispersion") or "なし")]
    if not (com.get("scrf_check") or ran.get("scrf_check")):
        items.append(("溶媒", solvent_text(com.get("solvent_model"), com.get("solvent")),
                      solvent_text(ran.get("solvent_model"), ran.get("solvent"))))
    out = [f"{name}：.com は {a or 'なし'}、log は {b or 'なし'}" for name, a, b in items if a != b]
    cm, lg = [(x.get("charge"), x.get("multiplicity")) for x in (com, log)]
    if None not in cm + lg and cm != lg:
        out.append(f"電荷・多重度：.com は {cm[0]}・{cm[1]}、log は {lg[0]}・{lg[1]}")
    return out


def _inherit_chk(calcs: list[dict], by_key: dict, parents_of: dict) -> None:
    """chk から引き継ぐ指定（scrf=check・chkbasis）の条件を、親の計算から写す。親も引き継いでいれば、その親から先に埋まる。"""
    todo = [c for c in calcs if c["scrf_check"] or c["basis_check"]]
    for _ in range(len(todo)):
        changed = False
        for c in todo:
            for e in parents_of.get(c["key"], []):
                p = by_key[e["parent"]]
                if e["kind"] not in ("oldchk", "geom_check", "manual"):
                    continue
                if c["scrf_check"] and not p["scrf_check"]:
                    c["solvent_model"], c["solvent"], c["scrf_check"] = p["solvent_model"], p["solvent"], False
                    changed = True
                if c["basis_check"] and p["basis_map"]:
                    _set_basis(c, p["basis_map"], p["ecp_map"])
                    c["basis_check"], c["basis_unknown"], changed = False, False, True
        if not changed:
            break


def _keep_ids(conn: sqlite3.Connection, calcs: list[dict], groups: dict[str, dict]) -> tuple[dict, dict]:
    """計算とグループの番号を、作り直す前の表から引き継ぐ（{計算の key: 番号}, {グループの gkey: 番号}）。
    画面は番号で「選んでいる計算」「開いているグループ」を覚えているので、再スキャンで番号がずれると別の計算を指してしまう。
    新しいものには、一度も使っていない番号を付ける。グループは確定や計算の追加で gkey が変わるので、
    gkey が同じ → 仲間がいちばん多く重なる、の順で前の番号を決める。"""
    old = {r["key"]: (r["id"], r["group_id"]) for r in conn.execute("SELECT key, id, group_id FROM calculations")}
    old_g = {r["gkey"]: r["id"] for r in conn.execute("SELECT gkey, id FROM groups")}
    row = conn.execute("SELECT value FROM scan_meta WHERE key='last_ids'").fetchone()
    last_c, last_g = json.loads(row["value"]) if row else (0, 0)
    last_c = max([last_c] + [i for i, _ in old.values()])
    last_g = max([last_g] + list(old_g.values()))

    cid = {}
    for c in calcs:
        if c["key"] in old:
            cid[c["key"]] = old[c["key"]][0]
        else:
            last_c += 1
            cid[c["key"]] = last_c

    gid = {k: old_g[k] for k in groups if k in old_g}
    free = set(old_g.values()) - set(gid.values())
    votes = []
    for k, g in groups.items():
        if k not in gid:
            n: dict[int, int] = {}
            for m in g["members"]:
                i = old.get(m, (None, None))[1]
                if i in free:
                    n[i] = n.get(i, 0) + 1
            votes += [(-v, k, i) for i, v in n.items()]
    for _, k, i in sorted(votes):
        if k not in gid and i in free:
            gid[k] = i
            free.discard(i)
    for k in groups:
        if k not in gid:
            last_g += 1
            gid[k] = last_g
    conn.execute("INSERT OR REPLACE INTO scan_meta(key, value) VALUES ('last_ids', ?)", (json.dumps([last_c, last_g]),))
    return cid, gid


def build(conn: sqlite3.Connection, root: str | Path) -> None:
    """計算・グループ・系譜などの表を作り直す。途中で失敗したら、前の表のまま残す。"""
    try:
        _build(conn)
    except BaseException:
        conn.rollback()
        raise


def _build(conn: sqlite3.Connection) -> None:
    files = _load_files(conn)
    A = Assembler(files)
    A.run()
    calcs = A.calcs

    # 同じ名前が別フォルダにある場合は表示名にフォルダを付ける
    names: dict[str, list] = {}
    for c in calcs:
        names.setdefault(c["name"], []).append(c)
    for n, cs in names.items():
        if len(cs) > 1:
            for c in cs:
                c["display_name"] = f"{c['name']}（{c['dir'] or 'ルート'}）"

    # 系譜
    edges = build_edges(calcs)
    decisions = {(r["parent_key"], r["child_key"], r["kind"]): r["decision"] for r in conn.execute("SELECT * FROM edge_decisions")}
    for e in edges:
        d = decisions.get((e["parent"], e["child"], e["kind"]))
        e["decision"] = d
        e["confirmed_by_user"] = 1 if d == "confirmed" else 0
    edges = [e for e in edges if e.get("decision") != "rejected"]
    keys = {c["key"] for c in calcs}
    for r in conn.execute("SELECT * FROM manual_edges"):
        if r["parent_key"] in keys and r["child_key"] in keys:
            edges.append({"parent": r["parent_key"], "child": r["child_key"], "kind": "manual", "confidence": "certain",
                          "note": "手動", "confirmed_by_user": 1})
    by_key = {c["key"]: c for c in calcs}
    parents_of: dict[str, list] = {}
    for e in edges:
        parents_of.setdefault(e["child"], []).append(e)

    _inherit_chk(calcs, by_key, parents_of)

    # geom=check で構造がない計算は親の構造を引き継ぐ（表示用）
    for _ in range(10):
        changed = False
        for c in calcs:
            if c["structure"] is None or (c["structure_source"] == ".com の初期構造" and c["geom_check"]):
                for e in parents_of.get(c["key"], []):
                    p = by_key[e["parent"]]
                    if p.get("structure") and e["kind"] in LINK_KINDS:
                        c["structure"] = p["structure"]
                        c["structure_source"] = f"親（{p['display_name']}）の構造を表示中"
                        changed = True
                        break
            if not c.get("formula"):
                for e in parents_of.get(c["key"], []):
                    p = by_key[e["parent"]]
                    if p.get("formula") and e["kind"] in LINK_KINDS:
                        c["formula"] = p["formula"]
                        c["n_atoms"] = c["n_atoms"] or p.get("n_atoms")
                        changed = True
                        break
        if not changed:
            break

    # グループ
    groups = auto_groups(calcs, edges)
    user_groups = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM user_groups")}
    assign = {r["calc_key"]: r["user_group_id"] for r in conn.execute("SELECT * FROM group_assign")}
    final: dict[str, dict] = {}  # gkey → {name, rule, confirmed, user_group_id, members}
    for g in groups:
        # ユーザーが決めた行き先。None は「自動のまとめに残す」（1 つだけ別のグループに移したときの、残りの計算）
        chosen = {k: assign[k] for k in g["members"] if k in assign and (assign[k] is None or assign[k] in user_groups)}
        votes = list(chosen.values())
        default_ug = max(set(votes), key=lambda v: (votes.count(v), v is None, -(v or 0))) if votes else None
        for k in g["members"]:
            ug = chosen.get(k, default_ug)
            if ug is not None:
                gk = f"u:{ug}"
                fg = final.setdefault(gk, {"gkey": gk, "name": user_groups[ug]["name"], "rule": "ユーザーが確定",
                                           "confirmed": 1, "user_group_id": ug, "members": []})
            else:
                gk = g["gkey"]
                fg = final.setdefault(gk, {"gkey": gk, "name": g["name"], "rule": g["rule"], "confirmed": 0,
                                           "user_group_id": None, "members": []})
            fg["members"].append(k)
    for ug, u in user_groups.items():  # 空の確定グループも残す
        final.setdefault(f"u:{ug}", {"gkey": f"u:{ug}", "name": u["name"], "rule": "ユーザーが確定", "confirmed": 1,
                                     "user_group_id": ug, "members": []})

    # 代表結果バッジ（7.5）：同じ分子（系譜でつながる同じ組成）・同じ電荷と多重度の中で選ぶ
    from .groups import UF
    uf = UF([c["key"] for c in calcs])
    for e in edges:
        if e["kind"] in LINK_KINDS:
            uf.union(e["parent"], e["child"])
    for g in final.values():
        bucket: dict[tuple, list] = {}
        for k in g["members"]:
            c = by_key[k]
            jt = c["job_types"]
            if c["e_scf"] is None or any(j in jt for j in ("scan", "nmr", "td")) or c["is_copy"]:
                continue
            bucket.setdefault((uf.find(k), c.get("formula"), c.get("charge"), c.get("multiplicity")), []).append(c)
        for cs in bucket.values():
            def rank(c):
                return (1 if c["status"] == "normal" else 0,
                        1 if ("freq" in c["job_types"] and c.get("n_imag") == 0) else 0,
                        basis_size_score(main_basis(c["basis_map"], c["ecp_map"])),
                        c.get("sort_time") or 0)
            best = max(cs, key=rank)
            best["is_representative"] = 1

    # --- 書き込み ---
    from .db import DERIVED_TABLES
    id_of, gid_of = _keep_ids(conn, calcs, final)
    for t in DERIVED_TABLES:
        conn.execute(f"DELETE FROM {t}")
    for g in final.values():
        gid = gid_of[g["gkey"]]
        conn.execute("INSERT INTO groups(id, gkey, name, rule, confirmed, user_group_id) VALUES (?,?,?,?,?,?)",
                     (gid, g["gkey"], g["name"], g["rule"], g["confirmed"], g["user_group_id"]))
        for k in g["members"]:
            by_key[k]["group_id"] = gid
            # 推定のグループの名前は、仲間の 1 つの計算から付けたもの（TS と中間体が同じグループのこともある）なので、分子名としては使わない
            by_key[k]["group_name"] = g["name"] if g["confirmed"] else None
    notes = {r["target_id"]: r["text"] for r in conn.execute("SELECT * FROM notes WHERE target='calc'")}
    for c in calcs:
        ps = [(by_key[e["parent"]]["display_name"], e["kind"]) for e in parents_of.get(c["key"], [])]
        gname = c.get("group_name")
        if gname and gname.endswith(" 系"):  # 接頭辞でまとめたグループは分子名にならない
            gname = None
        c["summary"] = build_summary(c, gname, ps)
        detail = {
            "messages": c["messages"], "title": c["title"], "n_bq": c["n_bq"], "scan_label": c["scan_label"],
            "geom_check": c["geom_check"], "is_stub": bool(c.get("stub_from_sh")),
            "basis_unknown": c["basis_unknown"], "input_note": c.get("input_note"), "cubes": [f["id"] for f in c["cubes"]],
            "steps": (c["_log"] or {}).get("steps"), "version": (c["_log"] or {}).get("version"),
            "run_date": (c["_log"] or {}).get("run_date"), "beta_homo_energy": (c["_log"] or {}).get("beta_homo_energy"),
            "beta_lumo_energy": (c["_log"] or {}).get("beta_lumo_energy"), "tail": (c["_log"] or {}).get("truncated_tail"),
            "orb": _orb_info(c), "mo_not_last": bool((c["_log"] or {}).get("mo_not_last")),
            "freq_conv": (c["_log"] or {}).get("freq_conv"),
            "program": c["program"], "error_module": (c["_log"] or {}).get("error_module"),
            "moinp": c["oldchk"] if c["program"] == "orca" else None, "xyzfile": c.get("xyzfile"),
        }
        cid = id_of[c["key"]]
        conn.execute(
            """INSERT INTO calculations(id, key, name, display_name, dir, group_id, chk, oldchk, route, job_types, method,
            basis_map, ecp_map, main_basis, solvent_model, solvent, dispersion, charge, multiplicity, title, status,
            error_link, status_hint, n_atoms, formula, e_scf, scf_method, zpe, h, g, n_imag, lowest_freq, s2_before,
            s2_after, homo_index, homo_energy, lumo_energy, cpu_time_s, elapsed_s, finished_at, elapstim_req_s,
            temperature, pressure, d_type, memo, is_representative, is_copy, summary, structure_json, structure_source,
            detail_json, sort_time)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (cid, c["key"], c["name"], c["display_name"], c["dir"], c.get("group_id"), c["chk"], c["oldchk"], c["route"],
             json.dumps(c["job_types"]), c["method"], json.dumps(c["basis_map"]), json.dumps(c["ecp_map"]),
             c["main_basis"], c["solvent_model"], c["solvent"], c["dispersion"], c["charge"], c["multiplicity"],
             c["title"], c["status"], c["error_link"], c["status_hint"], c["n_atoms"], c["formula"], c["e_scf"],
             c["scf_method"], c["zpe"], c["h"], c["g"], c["n_imag"], c["lowest_freq"], c["s2_before"], c["s2_after"],
             c["homo_index"], c["homo_energy"], c["lumo_energy"], c["cpu_time_s"], c["elapsed_s"], c["finished_at"],
             c["elapstim_req_s"], c["temperature"], c["pressure"], c["d_type"], notes.get(c["key"]), c.get("is_representative", 0),
             1 if c["is_copy"] else 0, c["summary"], json.dumps(c["structure"]) if c["structure"] else None,
             c["structure_source"], json.dumps(detail, ensure_ascii=False), c["sort_time"]))
        for f, role in c["files"]:
            conn.execute("INSERT INTO calc_files(calc_id, file_id, role) VALUES (?,?,?)", (cid, f["id"], role))
        conn.executemany(
            "INSERT INTO opt_steps(calc_id, step, e_scf, max_force, rms_force, max_disp, rms_disp, converged_flags) VALUES (?,?,?,?,?,?,?,?)",
            [(cid, s.get("step"), s.get("e_scf"), s.get("max_force"), s.get("rms_force"), s.get("max_disp"),
              s.get("rms_disp"), json.dumps(s.get("flags"))) for s in c["opt_steps"]])
        conn.executemany(
            "INSERT INTO scan_points(calc_id, idx, coord_label, value, e_scf, converged) VALUES (?,?,?,?,?,?)",
            [(cid, i + 1, c["scan_label"], p.get("value"), p.get("e_scf"), 1 if p.get("converged") else 0)
             for i, p in enumerate(c["scan_points"])])
        ir = c["ir_intensities"]
        conn.executemany(
            "INSERT INTO frequencies(calc_id, idx, freq, ir_intensity, raman) VALUES (?,?,?,?,NULL)",
            [(cid, i + 1, fr, ir[i] if i < len(ir) else None) for i, fr in enumerate(c["frequencies"])])
        conn.executemany(
            "INSERT INTO nics_points(calc_id, atom_index, iso, aniso, zz, axis) VALUES (?,?,?,?,?,?)",
            [(cid, n["atom_index"], n["iso"], n["aniso"], n.get("zz"), n.get("axis")) for n in c["nmr"] if n.get("el") == "Bq"])
    for e in edges:
        conn.execute("INSERT INTO edges(parent_id, child_id, kind, confidence, confirmed_by_user, note) VALUES (?,?,?,?,?,?)",
                     (id_of[e["parent"]], id_of[e["child"]], e["kind"], e["confidence"], e.get("confirmed_by_user", 0), e.get("note")))

    # SQUID 取得リスト用（7.8）
    by_name: dict[str, list[dict]] = {}
    for f in files:
        by_name.setdefault(f["name"], []).append(f)

    def present(name: str, d: str):
        fs = by_name.get(name, [])
        same = [f for f in fs if f["dir"] == d]
        return (same or fs or [None])[0]

    for s in [f for f in files if f["ext"] == ".sh"]:
        p = s["parsed"] or {}
        for job in p.get("jobs", []):
            stem = job["input"].rsplit(".", 1)[0]
            calc = A.find(stem, s["dir"])
            cid = id_of.get(calc["key"]) if calc else None
            dest = s["dir"]
            if calc and calc["com"]:
                dest = calc["com"]["dir"]
            elif calc and calc["log"]:
                dest = calc["log"]["dir"]
            pf = present(job["output"], dest)
            conn.execute("INSERT INTO expected_outputs VALUES (?,?,?,?,?,?)",
                         (s["id"], job["output"], dest, "log", pf["id"] if pf else None, cid))
        for fc in p.get("formchk", []):
            stem = fc["chk"].rsplit(".", 1)[0]
            calc = A.find(stem, s["dir"])
            cid = id_of.get(calc["key"]) if calc else None
            dest = calc["com"]["dir"] if calc and calc["com"] else s["dir"]
            pf = present(fc["fchk"], dest)
            conn.execute("INSERT INTO expected_outputs VALUES (?,?,?,?,?,?)",
                         (s["id"], fc["fchk"], dest, "fchk", pf["id"] if pf else None, cid))
        for g in p.get("generated", []):
            calc = A.find(g["output"].rsplit(".", 1)[0], s["dir"])
            cid = id_of.get(calc["key"]) if calc else None
            dest = calc["log"]["dir"] if calc and calc["log"] else s["dir"]
            pf = present(g["output"], dest)
            conn.execute("INSERT INTO expected_outputs VALUES (?,?,?,?,?,?)",
                         (s["id"], g["output"], dest, "generated_com", pf["id"] if pf else None, cid))
    conn.execute("INSERT OR REPLACE INTO scan_meta(key, value) VALUES ('orphan_files', ?)",
                 (json.dumps([f["id"] for f in A.orphans]),))
    conn.commit()


def _orb_info(c: dict) -> dict | None:
    """軌道の数え方：α・β の電子数と MO の数（開殻の cube の β 番号のずれ）。log を優先し、なければ fchk。"""
    lg, fk = c.get("_log") or {}, c.get("_fchk") or {}
    na = lg.get("n_alpha") or fk.get("n_alpha") or lg.get("alpha_occ_n")
    nb = lg.get("n_beta") if lg.get("n_beta") is not None else fk.get("n_beta")
    if nb is None:
        nb = lg.get("beta_occ_n")
    nmo = lg.get("n_mo") or fk.get("n_mo")
    if not na:
        return None
    if nb is None:
        nb = na
    mult = c.get("multiplicity")
    method = (c.get("scf_method") or c.get("method") or "").lower()
    unrestricted = bool(lg.get("beta_occ_n")) or method.startswith("u") or (na != nb and not method.startswith("ro"))
    return {"n_alpha": na, "n_beta": nb, "n_mo": nmo, "open_shell": na != nb or (mult or 1) > 1,
            "unrestricted": unrestricted}


def _program(c: dict) -> str:
    if c.get("stub_program") == "orca":
        return "orca"
    for f in (c.get("com"), c.get("log")):
        if f and (f.get("parsed") or {}).get("program") == "orca":
            return "orca"
    return "gaussian"
