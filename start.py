"""計算ノートの起動スクリプト（Windows では keisan-note.bat から呼ばれる）。

初回だけ .venv を作って必要なパッケージを入れ、そのあと keisan-note を起動する。
読み込むフォルダは root.txt の1行目（--root で上書きできる）。
"""
import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = HERE / ".venv"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main() -> int:
    if sys.version_info < (3, 11):
        print("Python 3.11 以上が必要です（今は %d.%d）。python.org から入れてください。" % sys.version_info[:2])
        return 1
    py = venv_python()
    stamp = VENV / ".installed"
    needs = (HERE / "pyproject.toml").stat().st_mtime  # 入れるパッケージの一覧。backend は -e で入れるので、変わっても入れ直しは要らない
    if not py.exists():
        print("初回セットアップ中（1〜2分）…")
        venv.create(VENV, with_pip=True)
    if not stamp.exists() or stamp.stat().st_mtime < needs:
        r = subprocess.call([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-e", str(HERE)])
        if r == 0:
            stamp.write_text("ok")
        else:
            # ネットがないときなど。前に入れた分で起動を続ける（足りない機能だけ使えない）
            print("パッケージの更新に失敗しました（ネット接続を確認してください）。今ある分で起動します。")
    args = sys.argv[1:]
    if not any(a == "--root" or a.startswith("--root=") for a in args):
        rt = HERE / "root.txt"
        lines = rt.read_text(encoding="utf-8-sig").strip().splitlines() if rt.exists() else []
        if not lines:
            print("読み込むフォルダを root.txt の1行目に書いてください（例：C:\\Users\\あなた\\Desktop\\DFT）。")
            return 1
        args = ["--root", lines[0].strip()] + args
    return subprocess.call([str(py), "-m", "backend.cli"] + args)


if __name__ == "__main__":
    sys.exit(main())
