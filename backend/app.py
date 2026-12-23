"""ローカル版の FastAPI エントリ。読み込むフォルダは読み取り専用で扱う。

API の中身は api_core.py（ブラウザ版と共通）。ここはファイルの配信とスキャンだけを受け持つ。
"""
from __future__ import annotations

import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from . import word
from .api_core import ApiError, Text, build_routes
from .model.db import connect
from .scan import scan

STATIC = Path(__file__).parent / "static"


class State:
    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = root
        self.root_label = str(root)
        self.conn = connect(root, db_path)
        self.lock = threading.RLock()
        self.scanning = False
        self.progress = None
        self.last_error = None
        self.local = True  # ローカル版：外部ツール（orca_2mkl・Multiwfn）を動かせる

    def rescan(self):
        with self.lock:
            self.scanning = True
            self.last_error = None
            try:
                def prog(i, n, path):
                    self.progress = {"i": i, "n": n, "path": path}
                return scan(self.conn, self.root, prog)
            except Exception as e:
                self.last_error = f"{type(e).__name__}: {e}"
                raise
            finally:
                self.scanning = False
                self.progress = None


def create_app(root: str | Path, db_path: str | Path | None = None, initial_scan: bool = True) -> FastAPI:
    root = Path(root).resolve()
    if not root.is_dir():
        raise SystemExit(f"フォルダが見つかりません: {root}")
    st = State(root, Path(db_path) if db_path else None)
    app = FastAPI(title="計算ノート")
    app.state.kn = st
    if initial_scan:
        st.rescan()
    router = build_routes(st)

    @app.get("/api/files/{fid}/raw")
    def raw(fid: int, start: int | None = None, end: int | None = None):
        """ファイルの中身（読むだけ）。start・end を付けると、その範囲のバイトだけ返す（大きな fchk から軌道 1 本分を読むときなど）。"""
        f = st.conn.execute("SELECT path, name FROM files WHERE id=?", (fid,)).fetchone()
        if not f:
            raise HTTPException(404)
        p = (st.root / f["path"]).resolve()
        if st.root not in p.parents and p != st.root:
            raise HTTPException(403)
        if start is not None:
            size = p.stat().st_size
            a = max(0, min(start, size))
            b = size if end is None else max(a, min(end, size))
            with open(p, "rb") as fh:
                fh.seek(a)
                data = fh.read(b - a)
            return Response(data, media_type="application/octet-stream")
        return FileResponse(p, media_type="text/plain", filename=f["name"])

    def word_ok(request: Request) -> bool:
        return word.allowed(request.client.host if request.client else None, request.headers.get("host"), request.headers.get("origin"))

    @app.get("/api/word")
    def word_available(request: Request):
        """このパソコンの Word にコピーさせられるか（Windows のローカル版を、同じパソコンで開いているとき）"""
        return {"available": word.available() and word_ok(request)}

    @app.post("/api/word/copy")
    async def word_copy(request: Request):
        """送られた .docx を Word に開かせて、全体をコピーした状態にする"""
        if not word.available() or not word_ok(request):
            raise HTTPException(403, "この操作は、計算ノートを動かしている Windows のパソコンでだけ使えます")
        if request.headers.get("content-type") != word.DOCX_TYPE:
            raise HTTPException(415, "Word ファイルを送ってください")
        if int(request.headers.get("content-length") or 0) > word.MAX_BYTES:
            raise HTTPException(413, "図が大きすぎます")
        data = await request.body()
        try:
            return {"word": await run_in_threadpool(word.copy_with_word, data)}
        except word.WordError as e:
            raise HTTPException(500, str(e))

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def api(path: str, request: Request):
        body = None
        if request.method in ("POST", "PUT"):
            try:
                body = await request.json()
            except Exception:
                body = None
        try:
            res = router.dispatch(request.method, "/api/" + path, dict(request.query_params), body)
        except ApiError as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status)
        if isinstance(res, Text):
            return PlainTextResponse(str(res))
        return JSONResponse(res)

    if STATIC.exists() and (STATIC / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/{path:path}", response_class=HTMLResponse)
        def spa(path: str):
            f = STATIC / path
            if path and f.is_file():
                return FileResponse(f)
            return FileResponse(STATIC / "index.html")
    else:
        @app.get("/", response_class=HTMLResponse)
        def nofront():
            return "<p>画面のファイル（backend/static）がありません。frontend で npm run build を実行してください。</p>"

    return app
