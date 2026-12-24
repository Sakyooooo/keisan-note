"""ローカル版の FastAPI エントリ。読み込むフォルダは読み取り専用で扱う。

API の中身は api_core.py（ブラウザ版と共通）。ここはファイルの配信とスキャンだけを受け持つ。
"""
from __future__ import annotations

import re
import threading
import traceback
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from .api_core import ApiError, Text, build_routes
from .model.db import connect
from .scan import scan

STATIC = (Path(__file__).parent / "static").resolve()
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
# 動かすプログラムと書き出し先の設定。研究室で共有しているとき（--host 0.0.0.0）、ほかのパソコンからは変えられない
PC_SETTINGS = ("orca_2mkl_path", "multiwfn_path", "fchk_out_dir")
CONVERT_PATH = re.compile(r"^/api/(calcs/\d+/fchk|fchk/open)$")


class State:
    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = root
        self.root_label = str(root)
        self.conn = connect(root, db_path)
        self.lock = threading.RLock()
        self.scanning = False
        self.progress = None
        self.last_error = None
        self.last_status: dict = {}  # スキャン中に /api/status へ返す、直前の状態
        self.local = True  # ローカル版：外部ツール（orca_2mkl・Multiwfn）を動かせる

    def rescan(self, progress=None):
        with self.lock:
            self.scanning = True
            self.last_error = None
            try:
                def prog(i, n, path):
                    self.progress = {"i": i, "n": n, "path": path}
                    if progress:
                        progress(i, n, path)
                return scan(self.conn, self.root, prog)
            except Exception as e:
                self.last_error = f"{type(e).__name__}: {e}"
                raise
            finally:
                self.scanning = False
                self.progress = None


class Guard:
    """ほかのサイトを開いているときに、そのページから計算ノートを読んだり書き換えたりできないようにする（ASGI ミドルウェア）。"""

    def __init__(self, app, local_only: bool):
        self.app, self.local_only = app, local_only

    def _refuse(self, scope) -> str | None:
        head = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        host = head.get("host", "")
        try:
            name, origin = urlsplit("//" + host).hostname, urlsplit(head.get("origin", "")).netloc
        except ValueError:
            return "アドレスが正しくありません"
        if self.local_only and name not in LOCAL_HOSTS:
            return "このアドレスでは開けません。http://127.0.0.1 で開いてください。"
        if scope["method"] not in ("GET", "HEAD", "OPTIONS") and "origin" in head and origin != host:
            return "ほかのサイトからの操作は受け付けません"
        return None

    async def __call__(self, scope, receive, send):
        why = self._refuse(scope) if scope["type"] == "http" else None
        if why:
            await JSONResponse({"detail": why}, status_code=403)(scope, receive, send)
        else:
            await self.app(scope, receive, send)


def create_app(root: str | Path, db_path: str | Path | None = None, initial_scan: bool = True, local_only: bool = False,
               progress=None) -> FastAPI:
    """local_only：このパソコンのブラウザからだけ使う（127.0.0.1 で待ち受ける）とき。ほかの名前で来た要求は断る。"""
    root = Path(root).resolve()
    if not root.is_dir():
        raise SystemExit(f"フォルダが見つかりません: {root}")
    st = State(root, Path(db_path) if db_path else None)
    app = FastAPI(title="計算ノート")
    app.state.kn = st
    if initial_scan:
        st.rescan(progress)
    router = build_routes(st)

    app.add_middleware(Guard, local_only=local_only)

    @app.get("/api/files/{fid}/raw")
    def raw(fid: int, start: int | None = None, end: int | None = None):
        """ファイルの中身（読むだけ）。start・end を付けると、その範囲のバイトだけ返す（大きな fchk から軌道 1 本分を読むときなど）。"""
        f = st.conn.execute("SELECT path, name FROM files WHERE id=?", (fid,)).fetchone()
        if not f:
            raise HTTPException(404)
        p = (st.root / f["path"]).resolve()
        if st.root not in p.parents and p != st.root:
            raise HTTPException(403)
        if not p.is_file():
            raise HTTPException(404, f"{f['name']} が見つかりません。移動・削除したときは、再スキャンしてください。")
        if start is not None:
            size = p.stat().st_size
            a = max(0, min(start, size))
            b = size if end is None else max(a, min(end, size))
            with open(p, "rb") as fh:
                fh.seek(a)
                data = fh.read(b - a)
            return Response(data, media_type="application/octet-stream")
        return FileResponse(p, media_type="text/plain", filename=f["name"])

    def handle(method: str, path: str, query: dict, body, on_this_pc: bool):
        if st.scanning and path == "/api/status":
            return {**st.last_status, "scanning": True, "progress": st.progress}
        if not on_this_pc:
            if method == "POST" and CONVERT_PATH.match(path):
                raise ApiError(403, "この操作は、計算ノートを動かしているパソコンからだけできます")
            if path == "/api/settings" and isinstance(body, dict):
                body = {k: v for k, v in body.items() if k not in PC_SETTINGS}
        if path == "/api/rescan" or (method == "POST" and CONVERT_PATH.match(path)):
            return router.dispatch(method, path, query, body)  # 長くかかるので、ほかの操作を待たせない（rescan は中で lock を取る）
        with st.lock:
            res = router.dispatch(method, path, query, body)
            if path == "/api/status":
                st.last_status = res
            return res

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def api(path: str, request: Request):
        body = None
        if request.method in ("POST", "PUT"):
            try:
                body = await request.json()
            except Exception:
                body = None
        on_this_pc = local_only or request.client is None or request.client.host in LOCAL_HOSTS + ("testclient",)
        try:
            res = await run_in_threadpool(handle, request.method, "/api/" + path, dict(request.query_params), body, on_this_pc)
            return PlainTextResponse(str(res)) if isinstance(res, Text) else JSONResponse(res)
        except ApiError as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status)
        except Exception as e:
            traceback.print_exc()
            return JSONResponse({"detail": f"計算ノートの中でエラーが起きました（{type(e).__name__}: {e}）"}, status_code=500)

    if (STATIC / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/{path:path}", response_class=HTMLResponse)
        def spa(path: str):
            f = (STATIC / path).resolve()
            if STATIC in f.parents and f.is_file():  # /..%2f..%2f… で static の外のファイルを読ませない
                return FileResponse(f)
            return FileResponse(STATIC / "index.html")
    else:
        @app.get("/", response_class=HTMLResponse)
        def nofront():
            return "<p>画面のファイル（backend/static）がありません。frontend で npm run build を実行してください。</p>"

    return app
