"""ローカル版サーバー（backend/app.py）のテスト。合成データだけを使う。"""
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from test_synthetic import make  # noqa: E402


def client(tmp_path: Path, **kw):
    from fastapi.testclient import TestClient
    from backend.app import create_app
    app = create_app(make(tmp_path), tmp_path / "idx.sqlite", **kw)
    return app, TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)


@pytest.fixture
def static(tmp_path, monkeypatch):
    """画面のファイルの代わり（index.html と icon.png だけ）と、その外に置いた読ませてはいけないファイル。"""
    from backend import app as app_mod
    d = tmp_path / "static"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text("<p>INDEX</p>", encoding="utf-8")
    (d / "icon.png").write_bytes(b"PNG")
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    monkeypatch.setattr(app_mod, "STATIC", d.resolve())
    return d


def test_static_stays_inside(tmp_path, static):
    _, c = client(tmp_path)
    assert c.get("/icon.png").content == b"PNG"
    assert "INDEX" in c.get("/some/page").text
    full = str((tmp_path / "secret.txt").resolve())
    for url in ("/..%2fsecret.txt", "/%2e%2e%2fsecret.txt", "/assets%2f..%2f..%2fsecret.txt",
                "/" + full.replace("/", "%2F"), "//" + full.lstrip("/"), "/..%5csecret.txt"):
        assert "SECRET" not in c.get(url).text, url


def test_only_local_browser(tmp_path, static):
    """127.0.0.1 で使うときは、ほかの名前で来た要求（DNS を細工したサイト）と、ほかのサイトからの書き込みを断る。"""
    _, c = client(tmp_path, local_only=True)
    assert c.get("/api/status").status_code == 200
    assert c.get("/api/status", headers={"host": "localhost:8765"}).status_code == 200
    assert c.get("/api/status", headers={"host": "evil.example:8765"}).status_code == 403
    note = {"target": "folder", "target_id": "x", "text": "t"}
    assert c.put("/api/notes", json=note, headers={"origin": "http://evil.example"}).status_code == 403
    assert c.post("/api/rescan", content="{}", headers={"origin": "null"}).status_code == 403
    assert c.put("/api/notes", json=note, headers={"origin": "http://127.0.0.1:8765"}).status_code == 200


def test_shared_server_keeps_pc_settings(tmp_path, static):
    """研究室で共有しているとき、ほかのパソコンからは、動かすプログラムの設定と .fchk の変換を触れない。"""
    from fastapi.testclient import TestClient
    app, here = client(tmp_path)
    there = TestClient(app, base_url="http://192.0.2.1:8765", client=("192.0.2.7", 5000))
    assert here.put("/api/settings", json={"orca_2mkl_path": "C:/orca/orca_2mkl.exe"}).json()["orca_2mkl_path"] == "C:/orca/orca_2mkl.exe"
    r = there.put("/api/settings", json={"orca_2mkl_path": "//192.0.2.7/x/bad.exe", "squid_host": "u@h"}).json()
    assert r["orca_2mkl_path"] == "C:/orca/orca_2mkl.exe" and r["squid_host"] == "u@h"
    assert there.post("/api/calcs/1/fchk").status_code == 403
    assert there.get("/api/groups").status_code == 200


def test_status_while_scanning(tmp_path, static, monkeypatch):
    """再スキャンのあいだも、進み具合が返る（ほかの操作は終わるまで待つ）。"""
    from backend import app as app_mod
    app, c = client(tmp_path)
    n = c.get("/api/status").json()["n_files"]
    go, started = threading.Event(), threading.Event()

    def slow_scan(conn, root, progress):
        progress(2, 10, "a.log")
        started.set()
        assert go.wait(10)
        return {"n_files": n}
    monkeypatch.setattr(app_mod, "scan", slow_scan)
    out = {}
    t = threading.Thread(target=lambda: out.update(r=c.post("/api/rescan").json()))
    t.start()
    assert started.wait(10)
    s = c.get("/api/status").json()
    assert s["scanning"] and s["progress"] == {"i": 2, "n": 10, "path": "a.log"} and s["n_files"] == n
    assert c.post("/api/rescan").json()["ok"] is False
    go.set()
    t.join(10)
    assert out["r"]["ok"] and c.get("/api/status").json()["scanning"] is False


def test_errors_are_readable(tmp_path, static, monkeypatch):
    from backend import app as app_mod
    app, c = client(tmp_path)

    def broken(*a):
        raise PermissionError("使用中です")
    monkeypatch.setattr(app_mod, "scan", broken)
    r = c.post("/api/rescan")
    assert r.status_code == 500 and "使用中です" in r.json()["detail"]
    assert "使用中です" in c.get("/api/status").json()["last_error"]
    assert c.get("/api/calcs/99999").status_code == 404
    # スキャンのあとで消えたファイル
    f = next(x for g in c.get("/api/groups").json() for x in c.get(f"/api/groups/{g['id']}").json()["rows"])
    fid = c.get(f"/api/calcs/{f['id']}").json()["files"][0]
    (tmp_path / "calc" / fid["path"]).unlink()
    r = c.get(f"/api/files/{fid['id']}/raw")
    assert r.status_code == 404 and "見つかりません" in r.json()["detail"]
