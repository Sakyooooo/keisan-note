"""エネルギー図の .docx を、パソコンの Word に「コピーした状態」にさせる（Windows のローカル版だけ）。

ブラウザからは、クリップボードに画像と文字しか入れられない。構造を回せる 3D モデルのまま貼れるように、
Word 自身に文書を開かせ、全体をコピーさせる。開いている文書には触らない。
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_BYTES = 100_000_000
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

# Word が開いていればその Word に、なければ新しく開いて（空の文書を出して）コピーさせる。
# 開いたファイルは画面に出さず、コピーしたら保存せずに閉じる。
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$word = $null; $doc = $null; $state = 'running'
try {
  try { $word = [Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application') } catch { $word = $null }
  if ($null -ne $word -and -not $word.Visible) { $word = $null }
  if ($null -eq $word) {
    $word = New-Object -ComObject Word.Application
    $state = 'started'
    $word.Visible = $true
    [void]$word.Documents.Add()
  }
  $m = [Type]::Missing
  $doc = $word.Documents.Open($env:KN_DOCX, $false, $true, $false, $m, $m, $m, $m, $m, $m, $m, $false)
  $doc.Content.Copy()
  $doc.Close(0)
  $doc = $null
  Write-Output "OK:$state"
} catch {
  if ($null -ne $doc) { try { $doc.Close(0) } catch { } }
  Write-Output "ERR:$($_.Exception.Message)"
  exit 1
}
"""


class WordError(Exception):
    pass


def available() -> bool:
    return sys.platform == "win32"


def allowed(client: str | None, host: str | None, origin: str | None) -> bool:
    """このパソコンのブラウザで開いた計算ノートからの呼び出しか（ほかの PC や、ほかのサイトからは動かさない）。"""
    if client not in LOCAL_HOSTS or not host or urlsplit("//" + host).hostname not in LOCAL_HOSTS:
        return False
    return not origin or urlsplit(origin).netloc == host


def copy_with_word(data: bytes, timeout: float = 90) -> str:
    """docx の中身を Word にコピーさせる。返り値は "running"（開いていた Word）か "started"（新しく開いた Word）。"""
    if not data.startswith(b"PK\x03\x04"):
        raise WordError("Word ファイルではありません")
    fd, path = tempfile.mkstemp(prefix="keisan-note-", suffix=".docx")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        enc = base64.b64encode(SCRIPT.encode("utf-16-le")).decode()
        try:
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                capture_output=True, timeout=timeout, env={**os.environ, "KN_DOCX": path},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise WordError("Word が応答しませんでした。Word で確認の画面が開いていれば閉じて、もう一度押してください")
        except OSError as e:
            raise WordError(f"Word を呼び出せませんでした（{e}）")
        lines = r.stdout.decode("utf-8", "replace").strip().splitlines()
        last = lines[-1] if lines else ""
        if last.startswith("OK:"):
            return last[3:]
        raise WordError(last.removeprefix("ERR:") or "Word でコピーできませんでした")
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass  # Word がまだ開いているとき。一時フォルダなので残っても害はない
