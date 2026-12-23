"""Word にコピーさせる処理：呼び出してよい相手の判定と、結果の読み取り（Word は使わない）。"""
import subprocess
from pathlib import Path

import pytest

from backend import word


@pytest.mark.parametrize("client,host,origin,ok", [
    ("127.0.0.1", "127.0.0.1:8765", "http://127.0.0.1:8765", True),
    ("127.0.0.1", "localhost:8765", None, True),
    ("127.0.0.1", "127.0.0.1:8765", "https://example.com", False),  # ほかのサイト
    ("127.0.0.1", "example.com:8765", "http://example.com:8765", False),  # 名前だけ差し替えたサイト
    ("192.168.0.5", "192.168.0.2:8765", None, False),  # ほかの PC
])
def test_allowed(client, host, origin, ok):
    assert word.allowed(client, host, origin) is ok


def _run(monkeypatch, out: str):
    seen = {}

    def fake(cmd, **kw):
        p = Path(kw["env"]["KN_DOCX"])
        seen.update(path=p, data=p.read_bytes())
        return subprocess.CompletedProcess(cmd, 0, out.encode(), b"")

    monkeypatch.setattr(word.subprocess, "run", fake)
    return seen


def test_copy(monkeypatch):
    seen = _run(monkeypatch, "OK:started\r\n")
    assert word.copy_with_word(b"PK\x03\x04abc") == "started"
    assert seen["data"] == b"PK\x03\x04abc" and not seen["path"].exists()


def test_copy_errors(monkeypatch):
    _run(monkeypatch, "ERR:だめでした\r\n")
    with pytest.raises(word.WordError, match="だめでした"):
        word.copy_with_word(b"PK\x03\x04abc")
    with pytest.raises(word.WordError):
        word.copy_with_word(b"not a docx")
