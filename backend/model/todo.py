"""要対応画面のデータ：SQUID 取得リスト（7.8）、未完了・エラー、整理候補（7.9）。"""
from __future__ import annotations

import json
import re
import sqlite3

from .db import get_setting
from .groups import is_copy_name

HOST_PLACEHOLDER = "[SQUIDのホスト]"
DIR_PLACEHOLDER = "[作業ディレクトリ]"


def _children(conn, calc_id):
    return [r["display_name"] for r in conn.execute(
        "SELECT c.display_name FROM edges e JOIN calculations c ON c.id=e.child_id WHERE e.parent_id=? ORDER BY c.sort_time",
        (calc_id,))]


def squid_list(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        """SELECT eo.*, f.name AS script_name, f.path AS script_path, f.mtime AS script_mtime,
                  c.display_name AS calc_name, c.status AS calc_status, c.id AS cid
           FROM expected_outputs eo JOIN files f ON f.id = eo.script_file_id
           LEFT JOIN calculations c ON c.id = eo.calc_id
           WHERE eo.present_file_id IS NULL ORDER BY eo.kind, eo.expected_dir, eo.expected_name""").fetchall()
    seen = set()
    items = []
    for r in rows:
        k = (r["expected_dir"], r["expected_name"])
        if k in seen:
            continue
        seen.add(k)
        why = []
        if r["kind"] == "log":
            kids = _children(conn, r["cid"]) if r["cid"] else []
            if kids:
                why.append("子の計算: " + "、".join(kids[:4]) + (" ほか" if len(kids) > 4 else ""))
            else:
                why.append("最適化の経過と最終構造の確認")
        elif r["kind"] == "fchk":
            why.append("軌道・構造を見るとき（大容量）")
        else:
            why.append(".sh 内のスクリプトが生成した入力")
        items.append({
            "name": r["expected_name"], "dir": r["expected_dir"], "kind": r["kind"], "script": r["script_path"],
            "calc": r["calc_name"], "calc_id": r["cid"], "why": "。".join(why),
        })
    counts = {k: sum(1 for i in items if i["kind"] == k) for k in ("log", "fchk", "generated_com")}
    return {"items": items, "counts": counts,
            "host": get_setting(conn, "squid_host") or "",
            "workdir": get_setting(conn, "squid_workdir") or ""}


def scp_commands(items: list[dict], host: str, workdir: str, root: str, windows: bool = True) -> str:
    host = host or HOST_PLACEHOLDER
    workdir = (workdir or DIR_PLACEHOLDER).rstrip("/")
    lines = []
    for it in items:
        if windows:
            # 最後に \ を付けない（"…\" だと、\" が引用符の打ち消しと読まれて、コマンドプロンプトで失敗する）
            dest = root.rstrip("\\/") + ("\\" + it["dir"].replace("/", "\\") if it["dir"] else "")
        else:
            dest = root.rstrip("/") + ("/" + it["dir"] if it["dir"] else "") + "/"
        lines.append(f'scp "{host}:{workdir}/{it["name"]}" "{dest}"')
    return "\n".join(lines)


def bad_list(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM calculations WHERE status IN ('error','incomplete') ORDER BY status DESC, sort_time"):
        kids = _children(conn, r["id"])
        h = r["status_hint"] or ""
        if kids:
            h += "。" if h else ""
            h += "引き継ぎ先: " + "、".join(kids[:3])
        out.append({"id": r["id"], "name": r["display_name"], "status": r["status"], "error_link": r["error_link"],
                    "hint": h, "dir": r["dir"]})
    return out


def cleanup_list(conn: sqlite3.Connection) -> list[dict]:
    out = []
    files = [dict(r) for r in conn.execute("SELECT id, path, dir, name, stem, ext, size, full_hash FROM files")]
    # 1. 重複（中身が完全一致）
    by_hash: dict[str, list] = {}
    for f in files:
        if f["full_hash"]:
            by_hash.setdefault(f["full_hash"], []).append(f)
    for h, fs in by_hash.items():
        if len(fs) > 1:
            sz = fs[0]["size"]
            size_txt = f"{sz / 1024 / 1024:.0f} MB" if sz >= 1024 * 1024 else f"{sz / 1024:.1f} KB"
            names_ = {f["name"] for f in fs}
            if len(names_) == 1:
                title = f"{fs[0]['name']} が {len(fs)} か所に（{size_txt}、中身は完全一致）"
                detail = "、".join((f["dir"] or "ルート") + "/" for f in fs)
            else:
                title = f"中身が完全に同じファイルが {len(fs)} つ（{size_txt}）"
                detail = "、".join(f["path"] for f in fs)
            out.append({"kind": "duplicate", "title": title, "detail": detail, "files": [f["path"] for f in fs],
                        "size": sz})
    # 2. コピー名のファイル
    names = {(f["dir"], f["name"]) for f in files}
    all_names = {f["name"] for f in files}
    for f in files:
        if is_copy_name(f["stem"]):
            orig = re.sub(r"(\s*-\s*コピー(\s*\(\d+\))?|\s*-\s*Copy|\s*\(\d+\)|-1)$", "", f["stem"], flags=re.I) + f["ext"]
            if orig in all_names:
                where = "同じフォルダ" if (f["dir"], orig) in names else "別のフォルダ"
                out.append({"kind": "copy", "title": f"「{f['name']}」はコピー名（元の {orig} は{where}にある）",
                            "detail": f["dir"] or "ルート", "files": [f["path"]]})
            else:
                out.append({"kind": "copy_orphan", "title": f"「{f['name']}」だけがあり、元の {orig} がない",
                            "detail": f["dir"] or "ルート", "files": [f["path"]]})
    # 3. .com と .log が別フォルダ
    split = []
    for r in conn.execute(
            """SELECT c.display_name, fi.dir AS idir, fl.dir AS ldir FROM calculations c
               JOIN calc_files a ON a.calc_id=c.id AND a.role='input' JOIN files fi ON fi.id=a.file_id
               JOIN calc_files b ON b.calc_id=c.id AND b.role='log' JOIN files fl ON fl.id=b.file_id
               WHERE fi.dir != fl.dir"""):
        split.append(r)
    pairs: dict[tuple, list] = {}
    for r in split:
        pairs.setdefault((r["idir"], r["ldir"]), []).append(r["display_name"])
    for (idir, ldir), ns in pairs.items():
        out.append({"kind": "split", "title": f".com は {idir or 'ルート'}/、対応する .log は {ldir or 'ルート'}/ に分かれている（{len(ns)}件）",
                    "detail": "、".join(ns), "files": []})
    # 4. ルートに散った .sh
    root_sh = [f["name"] for f in files if f["ext"] == ".sh" and f["dir"] == ""]
    if root_sh:
        out.append({"kind": "root_sh", "title": f"ルートに .sh が {len(root_sh)} 件",
                    "detail": "、".join(sorted(root_sh)), "files": root_sh})
    # 5. 計算にひもづかない cube
    orphan = json.loads((conn.execute("SELECT value FROM scan_meta WHERE key='orphan_files'").fetchone() or {"value": "[]"})["value"])
    if orphan:
        fs = [f for f in files if f["id"] in orphan]
        out.append({"kind": "orphan_cube", "title": f"計算にひもづかない .cub が {len(fs)} 件",
                    "detail": "、".join(f["path"] for f in fs), "files": [f["path"] for f in fs]})
    out.sort(key=lambda x: -(x.get("size") or 0) if x["kind"] == "duplicate" else 0)
    return out


def counts(conn: sqlite3.Connection) -> dict:
    sq = squid_list(conn)
    return {
        "squid_log": sq["counts"].get("log", 0),
        "incomplete": conn.execute("SELECT COUNT(*) FROM calculations WHERE status='incomplete'").fetchone()[0],
        "error": conn.execute("SELECT COUNT(*) FROM calculations WHERE status='error'").fetchone()[0],
        "cleanup": len(cleanup_list(conn)),
        "parse_errors": conn.execute("SELECT COUNT(*) FROM files WHERE parse_error IS NOT NULL").fetchone()[0],
    }
