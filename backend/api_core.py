"""API の中身（フレームワークに依存しない）。

ローカル版（FastAPI, backend/app.py）とブラウザ版（Pyodide, frontend/src/web/）の両方がこれを呼ぶ。
"""
from __future__ import annotations

import inspect
import json
import re
import time
from typing import Any, Callable

from .model import compare as compare_mod
from .model import todo as todo_mod
from .model.db import get_setting, set_setting
from .model.summary import cautions


class ApiError(Exception):
    def __init__(self, status: int, detail: str = ""):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class Text(str):
    """プレーンテキストで返す値の目印。"""


class Model:
    """pydantic の代わりの最小限の入力クラス（クラス属性が既定値）。"""

    def __init__(self, data: dict | None = None):
        data = data or {}
        for k, v in type(self).__annotations__.items():
            if k in data:
                setattr(self, k, data[k])
            elif hasattr(type(self), k):
                setattr(self, k, getattr(type(self), k))
            else:
                raise ApiError(422, f"{k} がありません")


class Router:
    def __init__(self):
        self.routes: list[tuple[str, re.Pattern, list[str], Callable]] = []

    def _add(self, method: str, path: str):
        names = re.findall(r"\{(\w+)\}", path)
        pat = re.compile("^" + re.sub(r"\{\w+\}", r"([^/]+)", path) + "$")

        def deco(fn):
            self.routes.append((method, pat, names, fn))
            return fn
        return deco

    def get(self, path):
        return self._add("GET", path)

    def post(self, path):
        return self._add("POST", path)

    def put(self, path):
        return self._add("PUT", path)

    def delete(self, path):
        return self._add("DELETE", path)

    def dispatch(self, method: str, path: str, query: dict | None = None, body: Any = None):
        query = query or {}
        for m, pat, names, fn in self.routes:
            if m != method:
                continue
            mm = pat.match(path)
            if not mm:
                continue
            params = dict(zip(names, mm.groups()))
            kwargs = {}
            for pname, p in inspect.signature(fn).parameters.items():
                ann = p.annotation
                if isinstance(ann, str):
                    ann = {"int": int, "str": str, "dict": dict}.get(ann, fn.__globals__.get(ann, ann))
                if pname in params:
                    kwargs[pname] = int(params[pname]) if ann is int else params[pname]
                elif isinstance(ann, type) and issubclass(ann, Model):
                    kwargs[pname] = ann(body if isinstance(body, dict) else {})
                elif ann is dict:
                    kwargs[pname] = body if isinstance(body, dict) else {}
                elif pname in query:
                    kwargs[pname] = int(query[pname]) if ann is int else query[pname]
                elif p.default is not inspect.Parameter.empty:
                    kwargs[pname] = p.default
                else:
                    raise ApiError(422, f"{pname} がありません")
            return fn(**kwargs)
        raise ApiError(404, "そのような API はありません")


def _calc_row(r) -> dict:
    d = dict(r)
    for k in ("job_types", "basis_map", "ecp_map"):
        d[k] = json.loads(d[k]) if d.get(k) else ([] if k == "job_types" else {})
    d.pop("structure_json", None)
    d.pop("detail_json", None)
    return d


class NoteIn(Model):
    target: str = "calc"
    target_id: str
    text: str


class GroupConfirmIn(Model):
    group_id: int
    name: str


class GroupMoveIn(Model):
    calc_key: str
    user_group_id: int | None = None
    new_group_name: str | None = None


class EdgeDecisionIn(Model):
    parent_key: str
    child_key: str
    kind: str
    decision: str  # confirmed / rejected


class ManualEdgeIn(Model):
    parent_key: str
    child_key: str
    remove: bool = False


class SettingsIn(Model):
    squid_host: str | None = None
    squid_workdir: str | None = None
    local_root: str | None = None
    orca_2mkl_path: str | None = None
    multiwfn_path: str | None = None
    fchk_out_dir: str | None = None




def build_routes(st) -> Router:
    """st には conn・root（Path）・root_label（表示用）・scanning・progress・last_error・lock・rescan() が要る。"""
    r = Router()

    def conn():
        return st.conn

    @r.get("/api/status")
    def status():
        c = conn()
        last = c.execute("SELECT value FROM scan_meta WHERE key='last_scan'").fetchone()
        exts = {r["ext"]: r["n"] for r in c.execute("SELECT ext, COUNT(*) n FROM files GROUP BY ext ORDER BY n DESC")}
        errs = [dict(r) for r in c.execute("SELECT path, parse_error FROM files WHERE parse_error IS NOT NULL")]
        return {"root": st.root_label, "last_scan": json.loads(last["value"]) if last else None, "exts": exts,
                "n_files": sum(exts.values()), "total_size": c.execute("SELECT COALESCE(SUM(size),0) FROM files").fetchone()[0],
                "scanning": st.scanning, "progress": st.progress, "parse_errors": errs, "last_error": st.last_error,
                "todo": todo_mod.counts(c)}

    @r.post("/api/rescan")
    def rescan():
        if st.scanning:
            return {"ok": False, "message": "スキャン中です"}
        stats = st.rescan()
        return {"ok": True, "stats": stats}

    @r.get("/api/groups")
    def groups():
        c = conn()
        out = []
        orb = _orbitals(c)
        n_orb: dict[int, int] = {}
        dirs: dict[int, dict[str, int]] = {}
        for cid, gid, d in c.execute("SELECT id, group_id, dir FROM calculations"):
            if cid in orb:
                n_orb[gid] = n_orb.get(gid, 0) + 1
            dd = dirs.setdefault(gid, {})
            k = (d or "").replace("\\", "/").strip("/")
            dd[k] = dd.get(k, 0) + 1
        for g in c.execute("SELECT g.*, (SELECT COUNT(*) FROM calculations c WHERE c.group_id=g.id) n FROM groups g "
                           "ORDER BY g.confirmed DESC, LOWER(g.name), g.id"):
            d = dict(g)
            d["n_orb"] = n_orb.get(d["id"], 0)
            # 左の一覧をフォルダごとに折りたたむための、グループの計算がいちばん多いフォルダ
            dd = dirs.get(d["id"]) or {"": 0}
            d["folder"] = max(dd.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
            out.append(d)
        return out

    @r.get("/api/folder")
    def folder(dir: str = ""):
        """フォルダの一覧：そのフォルダに入れた（計算がいちばん多い）グループごとに、
        代表の計算の値・状態の内訳・最終更新を返す。"""
        want = (dir or "").replace("\\", "/").strip("/")
        c = conn()
        gs = {g["id"]: g for g in groups() if (g.get("folder") or "") == want}
        if not gs:
            return {"dir": want, "groups": []}
        q = ",".join("?" * len(gs))
        rows = [_calc_row(r) for r in c.execute(
            f"SELECT * FROM calculations WHERE group_id IN ({q}) ORDER BY sort_time", list(gs))]
        by_g: dict[int, list[dict]] = {}
        for x in rows:
            by_g.setdefault(x["group_id"], []).append(x)
        rank = {"normal": 0, "incomplete": 1, "error": 2, "fchk_only": 3}
        out = []
        for gid, g in gs.items():
            cs = by_g.get(gid, [])
            # 代表：★ の計算。なければ結果のある計算のうち正常終了→新しい順
            rep = next((x for x in cs if x.get("is_representative")), None)
            if rep is None and cs:
                rep = min(cs, key=lambda x: (x["e_scf"] is None, rank.get(x["status"], 9), -(x.get("sort_time") or 0)))
            counts: dict[str, int] = {}
            for x in cs:
                counts[x["status"]] = counts.get(x["status"], 0) + 1
            keep = ("id", "display_name", "status", "error_link", "e_scf", "g", "n_imag", "lowest_freq", "job_types",
                    "charge", "multiplicity", "formula", "main_basis", "method")
            out.append({
                "id": gid, "name": g["name"], "confirmed": g["confirmed"], "rule": g["rule"], "n": g["n"], "n_orb": g["n_orb"],
                "rep": {k: rep.get(k) for k in keep} if rep else None,
                "counts": counts,
                "updated": max((x.get("sort_time") or 0 for x in cs), default=0) or None,
            })
        out.sort(key=lambda x: x["name"].lower())
        return {"dir": want, "groups": out}

    @r.get("/api/orbitals")
    def orbitals():
        """cube（HOMO・LUMO など）がある計算の一覧。"""
        c = conn()
        orb = _orbitals(c)
        if not orb:
            return []
        q = ",".join("?" * len(orb))
        rows = c.execute(f"SELECT ca.id, ca.display_name, ca.group_id, g.name group_name FROM calculations ca "
                         f"LEFT JOIN groups g ON g.id=ca.group_id WHERE ca.id IN ({q}) ORDER BY g.name, ca.display_name", list(orb))
        return [{**dict(r), "orbitals": orb[r["id"]]} for r in rows]

    @r.get("/api/groups/{gid}")
    def group(gid: int):
        c = conn()
        g = c.execute("SELECT * FROM groups WHERE id=?", (gid,)).fetchone()
        if not g:
            raise ApiError(404, "グループがありません")
        calcs = [_calc_row(r) for r in c.execute("SELECT * FROM calculations WHERE group_id=? ORDER BY sort_time", (gid,))]
        orb = _orbitals(c, gid)
        for x in calcs:
            x["orbitals"] = orb.get(x["id"], [])
        ids = {x["id"] for x in calcs}
        edges = [dict(e) for e in c.execute(
            "SELECT e.*, p.key parent_key, ch.key child_key, p.display_name parent_name FROM edges e "
            "JOIN calculations p ON p.id=e.parent_id JOIN calculations ch ON ch.id=e.child_id")]
        edges_in = [e for e in edges if e["child_id"] in ids]
        # ツリーの並び（深さ優先）。親が別グループにある場合はその計算を根として扱う
        children: dict[int, list] = {}
        has_parent = set()
        for e in edges_in:
            if e["parent_id"] in ids:
                children.setdefault(e["parent_id"], []).append(e)
                has_parent.add(e["child_id"])
        by_id = {x["id"]: x for x in calcs}
        order = []
        visited = set()

        def visit(cid, depth, via):
            if cid in visited:
                return
            visited.add(cid)
            row = dict(by_id[cid])
            row["depth"] = depth
            row["via"] = via
            order.append(row)
            for e in sorted(children.get(cid, []), key=lambda e: by_id[e["child_id"]]["sort_time"] or 0):
                visit(e["child_id"], depth + 1, {"kind": e["kind"], "confidence": e["confidence"],
                                                 "confirmed": e["confirmed_by_user"]})

        roots = [x for x in calcs if x["id"] not in has_parent]
        for r in sorted(roots, key=lambda x: x["sort_time"] or 0):
            visit(r["id"], 0, None)
        for x in calcs:
            if x["id"] not in visited:
                visit(x["id"], 0, None)
        ext_parents = [e for e in edges_in if e["parent_id"] not in ids]
        common = _common_conditions(calcs)
        return {"group": dict(g), "rows": order, "external_parents": ext_parents, "common": common}

    @r.get("/api/calcs/{cid}")
    def calc(cid: int):
        c = conn()
        r = c.execute("SELECT * FROM calculations WHERE id=?", (cid,)).fetchone()
        if not r:
            raise ApiError(404, "計算がありません")
        d = _calc_row(r)
        d["structure"] = json.loads(r["structure_json"]) if r["structure_json"] else None
        d["detail"] = json.loads(r["detail_json"]) if r["detail_json"] else {}
        d["parents"] = [dict(x) for x in c.execute(
            "SELECT p.id, p.key, p.display_name, e.kind, e.confidence, e.confirmed_by_user, e.note FROM edges e "
            "JOIN calculations p ON p.id=e.parent_id WHERE e.child_id=?", (cid,))]
        d["children"] = [dict(x) for x in c.execute(
            "SELECT ch.id, ch.key, ch.display_name, e.kind, e.confidence, e.confirmed_by_user, e.note FROM edges e "
            "JOIN calculations ch ON ch.id=e.child_id WHERE e.parent_id=? ORDER BY ch.sort_time", (cid,))]
        d["files"] = [dict(x) for x in c.execute(
            "SELECT f.id, f.path, f.name, f.ext, f.size, f.mtime, f.parse_error, cf.role FROM calc_files cf "
            "JOIN files f ON f.id=cf.file_id WHERE cf.calc_id=? ORDER BY cf.role, f.path", (cid,))]
        d["missing"] = [dict(x) for x in c.execute(
            "SELECT expected_name, expected_dir, kind FROM expected_outputs WHERE calc_id=? AND present_file_id IS NULL",
            (cid,))]
        d["opt_steps"] = [dict(x) for x in c.execute("SELECT * FROM opt_steps WHERE calc_id=? ORDER BY step", (cid,))]
        d["scan_points"] = [dict(x) for x in c.execute("SELECT * FROM scan_points WHERE calc_id=? ORDER BY idx", (cid,))]
        d["n_freq"] = c.execute("SELECT COUNT(*) FROM frequencies WHERE calc_id=?", (cid,)).fetchone()[0]
        strongest = c.execute("SELECT freq, ir_intensity FROM frequencies WHERE calc_id=? ORDER BY ir_intensity DESC LIMIT 1",
                              (cid,)).fetchone()
        d["strongest_ir"] = dict(strongest) if strongest else None
        d["nics"] = [dict(x) for x in c.execute("SELECT * FROM nics_points WHERE calc_id=? ORDER BY atom_index", (cid,))]
        cubes = []
        for f in d["files"]:
            if f["role"] == "cube":
                pj = c.execute("SELECT parsed_json FROM files WHERE id=?", (f["id"],)).fetchone()["parsed_json"]
                cp = json.loads(pj) if pj else {}
                mo = (cp.get("mos") or [None])[0]
                info = _mo_info(mo, d.get("homo_index"), d["detail"].get("orb"))
                cubes.append({"file_id": f["id"], "name": f["name"], "mo": mo, "label": info["label"], "short": info["short"],
                              "spin": info["spin"], "somo": bool(info.get("somo")), "size": f["size"], "mtime": f["mtime"]})
        cubes.sort(key=lambda x: (x["spin"] == "beta", x["mo"] or 0))
        d["cubes"] = cubes
        sib = [_calc_row(x) for x in c.execute("SELECT * FROM calculations WHERE group_id=?", (r["group_id"],))]
        d["cautions"] = cautions(d, sib)
        g = c.execute("SELECT * FROM groups WHERE id=?", (r["group_id"],)).fetchone()
        d["group"] = dict(g) if g else None
        return d

    @r.get("/api/files/{fid}/info")
    def file_info(fid: int):
        f = conn().execute("SELECT id, path, name, size FROM files WHERE id=?", (fid,)).fetchone()
        if not f:
            raise ApiError(404)
        return dict(f)

    @r.get("/api/todo")
    def todo():
        c = conn()
        sq = todo_mod.squid_list(c)
        return {"squid": sq, "bad": todo_mod.bad_list(c), "cleanup": todo_mod.cleanup_list(c),
                "root": get_setting(c, "local_root") or st.root_label, "local_root": get_setting(c, "local_root") or ""}

    @r.post("/api/todo/scp")
    def scp(body: dict):
        c = conn()
        sq = todo_mod.squid_list(c)
        want = set(body.get("names") or [])
        items = [i for i in sq["items"] if f"{i['dir']}/{i['name']}" in want]
        return Text(todo_mod.scp_commands(items, sq["host"], sq["workdir"], get_setting(c, "local_root") or st.root_label,
                                                       windows=body.get("windows", True)))

    @r.get("/api/settings")
    def get_settings():
        c = conn()
        return {"squid_host": get_setting(c, "squid_host") or "", "squid_workdir": get_setting(c, "squid_workdir") or "",
                "local_root": get_setting(c, "local_root") or "",
                "orca_2mkl_path": get_setting(c, "orca_2mkl_path") or "", "multiwfn_path": get_setting(c, "multiwfn_path") or "",
                "fchk_out_dir": get_setting(c, "fchk_out_dir") or ""}

    @r.put("/api/settings")
    def put_settings(s: SettingsIn):
        c = conn()
        if s.squid_host is not None:
            set_setting(c, "squid_host", s.squid_host.strip())
        if s.squid_workdir is not None:
            set_setting(c, "squid_workdir", s.squid_workdir.strip())
        if s.local_root is not None:
            set_setting(c, "local_root", s.local_root.strip())
        for k in ("orca_2mkl_path", "multiwfn_path", "fchk_out_dir"):
            v = getattr(s, k)
            if v is not None:
                set_setting(c, k, v.strip().strip('"'))
        return get_settings()

    # ---- ORCA → .fchk（ローカル版はここで変換。ブラウザ版はワーカーが web_entry.molden_to_fchk で変換してダウンロード） ----
    def _fchk_src(cid: int):
        """（.fchk の名前、電荷、.gbw、.molden）。同じ名前の計算が別のフォルダにもあれば、書き出し先で上書きし合わないよう、フォルダ名を付ける。"""
        c = conn()
        r = c.execute("SELECT name, dir, charge, detail_json FROM calculations WHERE id=?", (cid,)).fetchone()
        if not r:
            raise ApiError(404, "計算がありません")
        if (json.loads(r["detail_json"] or "{}")).get("program") != "orca":
            raise ApiError(400, "ORCA の計算ではありません")
        fs = [dict(x) for x in c.execute("SELECT f.id, f.path, f.name, f.size FROM calc_files cf JOIN files f ON f.id=cf.file_id "
                                         "WHERE cf.calc_id=?", (cid,))]
        gbw = next((f for f in fs if f["name"].lower().endswith(".gbw")), None)
        molden = next((f for f in fs if f["name"].lower().endswith((".molden.input", ".molden"))), None)
        twins = c.execute("SELECT COUNT(*) FROM calculations WHERE LOWER(name)=LOWER(?)", (r["name"],)).fetchone()[0]
        out = "_".join((r["dir"] or "").split("/") + [r["name"]]).lstrip("_") if twins > 1 else r["name"]
        return {"name": r["name"], "out": out, "charge": r["charge"]}, gbw, molden

    def _out_dir():
        from pathlib import Path
        from .convert import default_out_dir
        v = get_setting(conn(), "fchk_out_dir")
        return Path(v) if v else default_out_dir()

    def _tools():
        from .convert import find_tools
        c = conn()
        return find_tools(get_setting(c, "orca_2mkl_path"), get_setting(c, "multiwfn_path"))

    @r.get("/api/calcs/{cid}/fchk")
    def fchk_info(cid: int):
        from .convert import commands
        src, gbw, molden = _fchk_src(cid)
        local = bool(getattr(st, "local", False))
        res = {"local": local, "name": src["name"], "gbw": gbw, "molden": molden, "commands": commands(src["name"]),
               "charge": src["charge"]}
        if local:
            out = _out_dir()
            from .convert import builtin_available
            res["tools"] = _tools()
            res["builtin"] = builtin_available()
            res["out_dir"] = str(out)
            done = out / f"{src['out']}.fchk"
            res["existing"] = str(done) if done.is_file() else None
        return res

    @r.post("/api/calcs/{cid}/fchk")
    def fchk_run(cid: int):
        from pathlib import Path
        from .convert import convert
        if not getattr(st, "local", False):
            raise ApiError(400, "ブラウザ版では変換できません（ローカル版を使うか、表示のコマンドを使ってください）")
        src, gbw, molden = _fchk_src(cid)
        root = Path(st.root)
        return convert(root, src["name"], root / gbw["path"] if gbw else None, root / molden["path"] if molden else None,
                       _out_dir(), _tools(), charge=src["charge"], out_name=src["out"])

    @r.post("/api/fchk/open")
    def fchk_open():
        from .convert import open_folder
        if not getattr(st, "local", False):
            raise ApiError(400)
        open_folder(_out_dir())
        return {"ok": True}

    @r.put("/api/notes")
    def put_note(n: NoteIn):
        c = conn()
        c.execute("INSERT OR REPLACE INTO notes(target, target_id, text, updated_at) VALUES (?,?,?,?)",
                  (n.target, n.target_id, n.text, time.time()))
        if n.target == "calc":
            c.execute("UPDATE calculations SET memo=? WHERE key=?", (n.text, n.target_id))
        c.commit()
        return {"ok": True}

    @r.get("/api/notes")
    def get_notes(target: str = "folder"):
        c = conn()
        return [dict(r) for r in c.execute("SELECT * FROM notes WHERE target=?", (target,))]

    @r.post("/api/groups/confirm")
    def confirm_group(b: GroupConfirmIn):
        c = conn()
        g = c.execute("SELECT * FROM groups WHERE id=?", (b.group_id,)).fetchone()
        if not g:
            raise ApiError(404)
        name = b.name.strip() or g["name"]
        if g["user_group_id"]:
            c.execute("UPDATE user_groups SET name=? WHERE id=?", (name, g["user_group_id"]))
            ug = g["user_group_id"]
        else:
            ug = c.execute("INSERT INTO user_groups(name, confirmed, created_at) VALUES (?,1,?)", (name, time.time())).lastrowid
        for r in c.execute("SELECT key FROM calculations WHERE group_id=?", (b.group_id,)).fetchall():
            c.execute("INSERT OR REPLACE INTO group_assign(calc_key, user_group_id) VALUES (?,?)", (r["key"], ug))
        c.commit()
        from .model.assemble import build
        build(c, st.root)
        new = c.execute("SELECT id FROM groups WHERE user_group_id=?", (ug,)).fetchone()
        return {"ok": True, "group_id": new["id"] if new else None}

    @r.post("/api/groups/move")
    def move(b: GroupMoveIn):
        c = conn()
        ug = b.user_group_id
        if ug is None:
            if not (b.new_group_name or "").strip():
                raise ApiError(400, "移動先がありません")
            ug = c.execute("INSERT INTO user_groups(name, confirmed, created_at) VALUES (?,1,?)",
                           (b.new_group_name.strip(), time.time())).lastrowid
        # 確定していないグループから 1 つだけ移すとき、残りの計算が仲間としてついて行かないように、残ることを記録しておく
        c.execute("INSERT OR IGNORE INTO group_assign(calc_key, user_group_id) SELECT o.key, NULL FROM calculations o "
                  "JOIN calculations m ON m.group_id=o.group_id JOIN groups g ON g.id=m.group_id "
                  "WHERE m.key=? AND o.key<>m.key AND g.user_group_id IS NULL", (b.calc_key,))
        c.execute("INSERT OR REPLACE INTO group_assign(calc_key, user_group_id) VALUES (?,?)", (b.calc_key, ug))
        c.commit()
        from .model.assemble import build
        build(c, st.root)
        new = c.execute("SELECT id FROM groups WHERE user_group_id=?", (ug,)).fetchone()
        return {"ok": True, "group_id": new["id"] if new else None}

    @r.post("/api/edges/decision")
    def edge_decision(b: EdgeDecisionIn):
        c = conn()
        c.execute("INSERT OR REPLACE INTO edge_decisions(parent_key, child_key, kind, decision) VALUES (?,?,?,?)",
                  (b.parent_key, b.child_key, b.kind, b.decision))
        c.commit()
        from .model.assemble import build
        build(c, st.root)
        return {"ok": True}

    @r.post("/api/edges/manual")
    def manual_edge(b: ManualEdgeIn):
        c = conn()
        if b.remove:
            c.execute("DELETE FROM manual_edges WHERE parent_key=? AND child_key=?", (b.parent_key, b.child_key))
        else:
            c.execute("INSERT OR REPLACE INTO manual_edges(parent_key, child_key, created_at) VALUES (?,?,?)",
                      (b.parent_key, b.child_key, time.time()))
        c.commit()
        from .model.assemble import build
        build(c, st.root)
        return {"ok": True}

    @r.get("/api/compare/diagrams")
    def diagrams():
        c = conn()
        with st.lock:
            return compare_mod.list_diagrams(c)

    @r.post("/api/compare/diagrams")
    def save_diagram(body: dict):
        c = conn()
        with st.lock:
            did = compare_mod.save_diagram(c, body.get("id"), body.get("title") or "反応エネルギー図", body.get("spec") or {},
                                           finished=body.get("finished"))
            return compare_mod.get_diagram(c, did)

    @r.delete("/api/compare/diagrams/{did}")
    def delete_diagram(did: int):
        compare_mod.delete_diagram(conn(), did)
        return {"ok": True}

    @r.post("/api/compare/compute")
    def compute(spec: dict):
        return compare_mod.compute(conn(), spec)

    @r.get("/api/compare/choices")
    def choices():
        return compare_mod.calc_choices(conn())

    @r.get("/api/compare/auto")
    def auto():
        from .model.autodiagram import find_systems, screening_rows
        c = conn()
        systems = find_systems(c)
        for s in systems:
            if s.get("screen"):
                s["screen"]["rows"] = screening_rows(c, s)
        return systems

    @r.get("/api/compare/auto/check")
    def auto_check():
        """完成形の図と自動で見つけた図の突き合わせ（一致率）"""
        from .model.autodiagram import find_systems
        from .model.autofeedback import check_finished
        c = conn()
        with st.lock:
            ds = compare_mod.list_diagrams(c)
        return check_finished(c, find_systems(c), ds)

    @r.get("/api/compare/feedback")
    def feedback_list():
        from .model.autofeedback import list_feedback
        c = conn()
        with st.lock:
            return list_feedback(c)

    @r.post("/api/compare/feedback")
    def feedback_add(body: dict):
        from .model.autofeedback import add_feedback
        c = conn()
        with st.lock:
            fid = add_feedback(c, body.get("kind") or "", body.get("sys_key") or "", body.get("data") or {},
                               body.get("label") or "")
        return {"ok": True, "id": fid}

    @r.delete("/api/compare/feedback/{fid}")
    def feedback_delete(fid: int):
        from .model.autofeedback import delete_feedback
        c = conn()
        with st.lock:
            delete_feedback(c, fid)
        return {"ok": True}

    @r.get("/api/compare/spin")
    def spin():
        return compare_mod.spin_pairs(conn())

    @r.get("/api/search")
    def search(q: str):
        c = conn()
        like = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"  # _ と % は文字そのものとして探す（LIKE では「任意の文字」の意味）
        cols = ("display_name", "title", "method", "main_basis", "memo", "formula")
        rows = c.execute(
            "SELECT id, display_name, group_id, status, method, main_basis FROM calculations WHERE "
            + " OR ".join(f"{k} LIKE ? ESCAPE '\\'" for k in cols) + " ORDER BY sort_time DESC LIMIT 50", (like,) * len(cols))
        return [dict(r) for r in rows]

    return r


def _orbitals(c, group_id: int | None = None) -> dict:
    """計算ごとの cube の軌道名（HOMO・LUMO…）。{calc_id: [名前, …]}"""
    sql = ("SELECT cf.calc_id, f.parsed_json, ca.homo_index, ca.detail_json FROM calc_files cf JOIN files f ON f.id=cf.file_id "
           "JOIN calculations ca ON ca.id=cf.calc_id WHERE cf.role='cube'")
    args: tuple = ()
    if group_id is not None:
        sql += " AND ca.group_id=?"
        args = (group_id,)
    out: dict[int, list] = {}
    for r in c.execute(sql, args):
        try:
            cp = json.loads(r["parsed_json"]) if r["parsed_json"] else {}
        except Exception:
            cp = {}
        mo = (cp.get("mos") or [None])[0]
        try:
            orb = (json.loads(r["detail_json"]) if r["detail_json"] else {}).get("orb")
        except Exception:
            orb = None
        info = _mo_info(mo, r["homo_index"], orb)
        key = (info["spin"] == "beta", info.get("k") or mo or 10**9)
        out.setdefault(r["calc_id"], []).append((key, info["short"]))
    return {k: [lab for _, lab in sorted(v)] for k, v in out.items()}


def _rel(prefix: str, k: int, top: int) -> str:
    """占有の一番上 top を基準にした HOMO−n / LUMO+n。"""
    d = k - top
    if d <= 0:
        return f"{prefix}HOMO" + (f"−{-d}" if d else "")
    return f"{prefix}LUMO" + (f"+{d - 1}" if d > 1 else "")


def _mo_info(mo: int | None, homo: int | None, orb: dict | None = None) -> dict:
    """cube の MO 番号を、軌道の名前にする。
    開殻（多重度 > 1）では α と β を分けて数える。非制限（U）計算の cube では β 軌道の番号が
    「MO の数（NBsUse）＋ β の番号」で書かれる（例：MO 2182 個の三重項で β HOMO 336 → mo=2518）。
    α の電子数 > β の電子数 のとき、β+1〜α 番目の α 軌道が SOMO（一電子占有軌道）。"""
    if mo is None:
        return {"short": "?", "label": "?", "spin": None}
    na = (orb or {}).get("n_alpha") or homo
    nb = (orb or {}).get("n_beta")
    nmo = (orb or {}).get("n_mo")
    if not na:
        return {"short": f"MO {mo}", "label": f"MO {mo}", "spin": None}
    if nb is None or (nb == na and not (orb or {}).get("open_shell")):
        sh = _rel("", mo, na)
        return {"short": sh, "label": f"{sh}（MO {mo}）", "spin": None}
    unres = (orb or {}).get("unrestricted", True)
    if unres and nmo and mo > nmo:
        k = mo - nmo
        sh = _rel("β ", k, nb)
        return {"short": sh, "label": f"{sh}（β の MO {k}、cube の番号 {mo}）", "spin": "beta", "k": k}
    a = "α " if unres else ""
    if nb < mo <= na:
        n_somo = na - nb
        sh = "SOMO" if n_somo == 1 else f"SOMO{mo - nb}"
        return {"short": sh, "label": f"{sh}（{_rel(a, mo, na)}、MO {mo}、一電子占有）", "spin": "alpha", "k": mo, "somo": True}
    sh = _rel(a, mo, na)
    return {"short": sh, "label": f"{sh}（MO {mo}）", "spin": "alpha", "k": mo}


def _mo_label(mo: int | None, homo: int | None, orb: dict | None = None) -> str:
    return _mo_info(mo, homo, orb)["label"]


def _common_conditions(calcs: list[dict]) -> dict:
    """グループ内で共通の計算条件（表の下に表示）。条件の分かる計算（route のあるもの）が全部同じときだけ「共通」とする。"""
    from .model.summary import solvent_text
    from .parsers.route import pretty_basis, pretty_method
    known = [c for c in calcs if c.get("route") or c.get("method")]

    def common(f):
        v = {f(c) for c in known}
        return v.pop() if len(v) == 1 else None

    out = {}
    m = common(lambda c: c.get("method"))
    if m:
        out["method"] = pretty_method(m)
    # ECP は使う元素だけに書くので、書いてある計算どうしで比べる（配位子や基質だけの計算には、もともとない）
    ecp = {json.dumps(c["ecp_map"], sort_keys=True) for c in known if c.get("ecp_map")}
    if len(ecp) == 1:
        out["ecp"] = "、".join(f"{k} = {pretty_basis(v)}" for k, v in json.loads(ecp.pop()).items())
    solv = common(lambda c: (c.get("solvent_model"), (c.get("solvent") or "").lower()))
    if solv and solv[0]:
        out["solvent"] = solvent_text(*solv)
    disp = common(lambda c: c.get("dispersion"))
    if disp:
        out["dispersion"] = disp
    return out
