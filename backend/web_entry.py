"""ブラウザ版（Pyodide）の入口。frontend/public/kn-worker.js から呼ばれる。

ブラウザ版では、選んだフォルダのファイルは JS がその場で読み、パースが要るものだけ 1 つずつ
Pyodide のメモリ上（/data）に一時的に置く。索引は /persist（ブラウザの IndexedDB）に保存する。
どのファイルもネットワークには送らない。
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

os.environ.setdefault("KEISAN_NOTE_WEB", "1")

from .api_core import ApiError, Text, build_routes  # noqa: E402
from .model.db import connect  # noqa: E402
from .scan import entry, plan, scan  # noqa: E402

DATA = Path("/data")


class WebState:
    def __init__(self, db_path: str, label: str):
        self.root = DATA
        self.root_label = label
        self.conn = connect(DATA, db_path)
        self.lock = threading.RLock()
        self.scanning = False
        self.progress = None
        self.last_error = None
        self.router = build_routes(self)

    def rescan(self):
        raise ApiError(400, "ブラウザ版では画面の「再スキャン」から読み直します")


_st: WebState | None = None


def open_db(db_path: str, label: str) -> None:
    global _st
    DATA.mkdir(parents=True, exist_ok=True)
    if _st is not None:
        _st.conn.close()
    _st = WebState(db_path, label)


def set_label(label: str) -> None:
    if _st is not None:
        _st.root_label = label


def _entries(entries_json: str) -> list[dict]:
    return [entry(e["path"], int(e["size"]), float(e["mtime"])) for e in json.loads(entries_json)]


def plan_json(entries_json: str) -> str:
    return json.dumps(plan(_st.conn, _entries(entries_json)))


def scan_json(entries_json: str, hashes_json: str, provide=None, release=None) -> str:
    """provide(path)・release(path) は JS の関数：読むファイルを /data に置く・片づける。"""
    hashes = {k: tuple(v) for k, v in json.loads(hashes_json).items()}

    def put(path: str) -> None:
        try:
            provide(path)
        except Exception as e:  # JS 側の失敗（ファイルが使用中・移動されたなど）は、パーサの失敗と区別する
            raise OSError(f"読めませんでした（{str(e).splitlines()[0] if str(e) else type(e).__name__}）") from None
    _st.scanning = True
    _st.last_error = None
    try:
        stats = scan(_st.conn, DATA, found=_entries(entries_json), hashes=hashes, provide=put if provide else None, release=release)
    except Exception as e:
        _st.last_error = f"{type(e).__name__}: {e}"
        raise
    finally:
        _st.scanning = False
    return json.dumps(stats)


def api(method: str, path: str, query_json: str, body_json: str) -> str:
    try:
        res = _st.router.dispatch(method, path, json.loads(query_json or "{}"),
                                  json.loads(body_json) if body_json else None)
    except ApiError as e:
        return json.dumps({"status": e.status, "detail": e.detail})
    if isinstance(res, Text):
        return json.dumps({"status": 200, "text": str(res)})
    return json.dumps({"status": 200, "body": res}, ensure_ascii=False)


def molden_to_fchk(src: str, dst: str, charge, title: str) -> str:
    """ORCA の molden → .fchk（ブラウザ版）。numpy・IOData はワーカーが変換のときだけ読み込む。
    scipy は読み込まず、IOData が使う分だけを用意した backend/webshim/scipy を使う。戻り値はメモ。"""
    import sys
    try:
        import scipy  # noqa: F401
    except ImportError:
        shim = str(Path(__file__).parent / "webshim")
        if shim not in sys.path:
            sys.path.append(shim)
    from .convert import molden_to_fchk as conv
    return conv(Path(src), Path(dst), charge=None if charge is None else int(charge), title=title)
