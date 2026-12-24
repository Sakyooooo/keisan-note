"""フォルダの再帰スキャンと索引の増分更新。

- 読み込むフォルダは開いて読むだけ。書き込み・名前変更・削除は一切しない
- 2回目以降は size と mtime が変わったファイルだけを再パースする
- パースに失敗したファイルは parse_error に記録して先に進む
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import traceback
from pathlib import Path

from .parsers.com import parse_com
from .parsers.cube import parse_cube
from .parsers.fchk import parse_fchk
from .parsers.log import parse_log
from .parsers.orca import parse_orca_hess, parse_orca_inp
from .parsers.sh import parse_sh
from .parsers.structure import parse_structure

PARSERS = {
    ".com": parse_com, ".gjf": parse_com,
    ".sh": parse_sh,
    ".log": parse_log, ".out": parse_log,
    ".fchk": parse_fchk, ".fch": parse_fchk,
    ".cub": parse_cube, ".cube": parse_cube,
    ".inp": parse_orca_inp, ".hess": parse_orca_hess,
    ".mol": parse_structure, ".cif": parse_structure, ".xyz": parse_structure,
}
PARSER_VERSION = "10"
SKIP_DIRS = {".git", "__pycache__", ".ipynb_checkpoints"}
MB = 1024 * 1024


def walk(root: Path, unreadable: list[str] | None = None) -> list[dict]:
    """フォルダの中のファイルの一覧。開けなかったサブフォルダ（相対パス）は unreadable に入れる。"""
    if not root.is_dir():
        raise FileNotFoundError(f"フォルダが見つかりません：{root}")

    def failed(e: OSError) -> None:
        if not e.filename or Path(e.filename) == root:
            raise e
        if unreadable is not None:
            unreadable.append(Path(e.filename).relative_to(root).as_posix())
    out = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=failed):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            full = Path(dirpath) / fn
            try:
                st = full.stat()
            except OSError:
                continue
            rel = full.relative_to(root).as_posix()
            d = rel.rsplit("/", 1)[0] if "/" in rel else ""
            ext = full.suffix.lower()
            out.append({"path": rel, "dir": d, "name": fn, "stem": fn[: len(fn) - len(full.suffix)] if full.suffix else fn,
                        "ext": ext, "size": st.st_size, "mtime": st.st_mtime})
    return out


def quick_hash(path: Path, size: int) -> str:
    """先頭と末尾 1 MB のハッシュ。"""
    h = hashlib.sha1()
    with open(path, "rb") as f:
        h.update(f.read(MB))
        if size > 2 * MB:
            f.seek(size - MB)
            h.update(f.read(MB))
    h.update(str(size).encode())
    return h.hexdigest()


def full_hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            b = f.read(4 * MB)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def entry(rel: str, size: int, mtime: float) -> dict:
    """ブラウザ版など、ファイル一覧を外から渡すときの1件分。"""
    name = rel.rsplit("/", 1)[-1]
    d = rel.rsplit("/", 1)[0] if "/" in rel else ""
    dot = name.rfind(".")
    ext = name[dot:].lower() if dot > 0 else ""
    return {"path": rel, "dir": d, "name": name, "stem": name[:dot] if dot > 0 else name, "ext": ext,
            "size": size, "mtime": mtime}


def _changed(old: dict | None, f: dict) -> bool:
    """読み直しが要るか。前に読めなかったファイル（ほかのソフトが使用中だったなど）は、変わっていなくても読み直す。"""
    return (old is None or old["size"] != f["size"] or abs(old["mtime"] - f["mtime"]) > 1e-6
            or old["parse_error"] is not None)


def plan(conn: sqlite3.Connection, found: list[dict]) -> dict:
    """（ブラウザ版用）どのファイルを読む必要があるか：パースが要るもの・ハッシュが要る同サイズの組。"""
    existing = {r["path"]: dict(r) for r in conn.execute("SELECT path, size, mtime, parse_error, quick_hash, full_hash FROM files")}
    pv = conn.execute("SELECT value FROM scan_meta WHERE key='parser_version'").fetchone()
    force = (pv is None or pv["value"] != PARSER_VERSION)
    parse = [f["path"] for f in found if f["ext"] in PARSERS and (force or _changed(existing.get(f["path"]), f))]
    by_size: dict[int, list] = {}
    for f in found:
        if f["size"] > 0:
            by_size.setdefault(f["size"], []).append(f["path"])
    same_size = [ps for ps in by_size.values() if len(ps) > 1]
    known = {p: (o["quick_hash"], o["full_hash"]) for p, o in existing.items()
             if any(p in ps for ps in same_size)}
    return {"parse": parse, "same_size": same_size, "known_hashes": known}


def scan(conn: sqlite3.Connection, root: str | Path, progress=None, found: list[dict] | None = None,
         hashes: dict | None = None, provide=None, release=None) -> dict:
    """found を渡すと、フォルダを歩かずにその一覧を使う（ブラウザ版）。root はパーサが読む場所。
    hashes は {path: (quick, full)}（ブラウザ版で JS が計算したもの）。
    provide(path) は 1 つ読む直前に、release(path) は読んだ直後に呼ぶ（ブラウザ版で、読むファイルを 1 つずつメモリに置くため）。"""
    try:
        return _scan(conn, Path(root).resolve(), progress, found, hashes, provide, release)
    except BaseException:
        conn.rollback()  # 途中まで書いた内容を残さない（次の保存と一緒に確定してしまうのを防ぐ）
        raise


def _scan(conn: sqlite3.Connection, root: Path, progress, found: list[dict] | None, hashes: dict | None,
          provide, release) -> dict:
    t0 = time.time()
    unreadable: list[str] = []
    if found is None:
        found = walk(root, unreadable)
    existing = {r["path"]: dict(r) for r in conn.execute("SELECT id, path, size, mtime, parsed_at, parse_error, quick_hash, full_hash FROM files")}
    pv = conn.execute("SELECT value FROM scan_meta WHERE key='parser_version'").fetchone()
    force = (pv is None or pv["value"] != PARSER_VERSION)
    seen = set()
    n_parsed = 0
    n_errors = 0
    for i, f in enumerate(found):
        seen.add(f["path"])
        old = existing.get(f["path"])
        if not force and not _changed(old, f):
            continue
        parsed = None
        err = None
        parser = PARSERS.get(f["ext"])
        if parser is not None:
            if progress:
                progress(i, len(found), f["path"])
            n_parsed += 1
            try:
                if provide:
                    provide(f["path"])
                parsed = parser(root / f["path"])
            except Exception as e:  # 壊れたファイルでも止めない
                err = f"{type(e).__name__}: {e}"
                traceback.print_exc()
                n_errors += 1
                if isinstance(e, OSError) and old is not None:
                    # 開けないだけ（使用中・同期中など）なら、前に読んだ内容を残しておく。次の再スキャンで読み直す
                    conn.execute("UPDATE files SET parse_error=? WHERE id=?", (err, old["id"]))
                    continue
            finally:
                if release:
                    release(f["path"])
        pj = json.dumps(parsed, ensure_ascii=False) if parsed is not None else None
        if old is None:
            conn.execute(
                "INSERT INTO files(path, dir, name, stem, ext, size, mtime, parsed_at, parse_error, parsed_json)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f["path"], f["dir"], f["name"], f["stem"], f["ext"], f["size"], f["mtime"], time.time(), err, pj))
        else:
            conn.execute(
                "UPDATE files SET size=?, mtime=?, parsed_at=?, parse_error=?, parsed_json=?, quick_hash=NULL,"
                " full_hash=NULL WHERE id=?",
                (f["size"], f["mtime"], time.time(), err, pj, old["id"]))
    # 開けなかったフォルダの中のファイルは、なくなったのではないので残す
    kept = tuple(d + "/" for d in unreadable)
    removed = [p for p in existing if p not in seen and not p.startswith(kept)]
    for p in removed:
        conn.execute("DELETE FROM files WHERE path=?", (p,))
    conn.execute("INSERT OR REPLACE INTO scan_meta(key, value) VALUES ('parser_version', ?)", (PARSER_VERSION,))
    conn.commit()

    if hashes is not None:
        for pth, (q, fh) in hashes.items():
            conn.execute("UPDATE files SET quick_hash=COALESCE(?, quick_hash), full_hash=COALESCE(?, full_hash) "
                         "WHERE path=?", (q, fh, pth))
        conn.commit()
    else:
        _update_hashes(conn, root)

    from .model.assemble import build
    build(conn, root)
    elapsed = time.time() - t0
    stats = {"n_files": len(found), "n_parsed": n_parsed, "n_removed": len(removed), "n_errors": n_errors,
             "total_size": sum(f["size"] for f in found), "elapsed_s": round(elapsed, 2), "finished_at": time.time()}
    conn.execute("INSERT OR REPLACE INTO scan_meta(key, value) VALUES ('last_scan', ?)", (json.dumps(stats),))
    conn.commit()
    return stats


def _update_hashes(conn: sqlite3.Connection, root: Path) -> None:
    """重複の候補（同じ size のファイル）だけハッシュを取る。"""
    rows = conn.execute("SELECT id, path, size, quick_hash, full_hash FROM files WHERE size > 0").fetchall()
    by_size: dict[int, list] = {}
    for r in rows:
        by_size.setdefault(r["size"], []).append(r)
    for size, rs in by_size.items():
        if len(rs) < 2:
            continue
        qh = {}
        for r in rs:
            q = r["quick_hash"]
            if not q:
                try:
                    q = quick_hash(root / r["path"], size)
                except OSError:
                    continue
                conn.execute("UPDATE files SET quick_hash=? WHERE id=?", (q, r["id"]))
            qh.setdefault(q, []).append(r)
        for q, same in qh.items():
            if len(same) < 2:
                continue
            for r in same:
                if not r["full_hash"]:
                    try:
                        fh = full_hash(root / r["path"])
                    except OSError:
                        continue
                    conn.execute("UPDATE files SET full_hash=? WHERE id=?", (fh, r["id"]))
    conn.commit()
