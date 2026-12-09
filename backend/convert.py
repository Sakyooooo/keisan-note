"""ORCA の結果（.gbw / .molden.input）を Gaussian の .fchk に変換する（ローカル版だけ）。

手順：orca_2mkl <名前> -molden → <名前>.molden.input → Multiwfn（100 → 2 → 7）で .fch → .fchk に名前を変える。
- 読み込むフォルダ（DFT）には何も書かない。元のファイルは一時フォルダにコピーしてから変換し、
  できた .fchk は「変換先フォルダ」（既定は ドキュメント\\keisan-note\\fchk）に置く。
- orca_2mkl・Multiwfn が見つからないときは、何をすればよいか（入れ方・SQUID で打つコマンド）を返す。
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

MOLDEN_SUFFIXES = (".molden.input", ".molden")
TIMEOUT_S = 900
# Multiwfn：100（その他の機能 1）→ 2（いろいろなファイルを書き出す）→ 7（.fch）→ 出力先 → 0（戻る）→ q（終了）
MULTIWFN_STDIN = "100\n2\n7\n{out}\n0\nq\n"


def default_out_dir() -> Path:
    return Path.home() / "Documents" / "keisan-note" / "fchk"


def _bases() -> list[Path]:
    home = Path.home()
    env = os.environ
    out = [Path("C:/"), Path(env.get("ProgramFiles", "C:/Program Files")), Path(env.get("ProgramFiles(x86)", "C:/Program Files (x86)")),
           home, home / "Desktop", home / "Downloads", home / "Documents", Path(env.get("LOCALAPPDATA", home / "AppData/Local")) / "Programs",
           Path("/opt"), Path("/usr/local")]
    return [b for b in out if b.is_dir()]


def _find(names: list[str], dir_globs: list[str], env_dirs: list[str]) -> str | None:
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    for ev in env_dirs:
        d = os.environ.get(ev)
        if d:
            for n in names:
                for cand in (Path(d) / n, Path(d) / (n + ".exe")):
                    if cand.is_file():
                        return str(cand)
    for b in _bases():
        for g in dir_globs:
            for n in names:
                for pat in (f"{g}/{n}", f"{g}/{n}.exe", f"{g}/*/{n}", f"{g}/*/{n}.exe"):
                    hits = sorted(glob.glob(str(b / pat)), reverse=True)  # 新しい版（名前の大きいもの）を優先
                    if hits:
                        return hits[0]
    return None


def find_tools(orca_2mkl: str | None = None, multiwfn: str | None = None) -> dict:
    """設定のパス → PATH → よくある置き場所 の順に探す。"""
    o = orca_2mkl if orca_2mkl and Path(orca_2mkl).is_file() else None
    m = multiwfn if multiwfn and Path(multiwfn).is_file() else None
    if o is None:
        o = _find(["orca_2mkl"], ["orca*", "ORCA*", "Orca*"], ["ORCA_DIR", "ORCA_PATH", "ORCADIR"])
    if m is None:
        m = _find(["Multiwfn_noGUI", "Multiwfn"], ["Multiwfn*", "multiwfn*"], ["Multiwfnpath", "MULTIWFNPATH"])
    return {"orca_2mkl": o, "multiwfn": m}


def commands(name: str) -> dict:
    """手で打つときのコマンド（ブラウザ版・ツールがないとき用）。"""
    return {
        "squid": f"orca_2mkl {name} -molden",
        "multiwfn": f"Multiwfn {name}.molden.input",
        "multiwfn_keys": "100 → 2 → 7 → （出力先を入力。Enter だけなら同じ場所に .fch）→ 0 → q",
        "rename": f"{name}.fch を {name}.fchk に名前を変える（中身は同じ形式）",
    }


def _inside(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def convert(root: Path, name: str, gbw: Path | None, molden: Path | None, out_dir: Path, tools: dict) -> dict:
    """1つの計算を .fchk にする。戻り値：{ok, path, message, log}"""
    out_dir = Path(out_dir)
    if _inside(out_dir, root):
        return {"ok": False, "message": "変換先が読み込み中のフォルダの中です。計算フォルダには書き込まないので、別のフォルダを指定してください。"}
    if molden is None and gbw is None:
        return {"ok": False, "message": f"{name}.gbw も {name}.molden.input も手元にありません。"
                                        f"SQUID で「orca_2mkl {name} -molden」を実行して {name}.molden.input を取ってきてください。"}
    if tools.get("multiwfn") is None:
        return {"ok": False, "message": "Multiwfn が見つかりません。入れてから、下の「ツールの場所」に Multiwfn.exe を指定してください。"}
    if molden is None and tools.get("orca_2mkl") is None:
        return {"ok": False, "message": "orca_2mkl（ORCA に付属）が見つかりません。PC に ORCA を入れるか、"
                                        f"SQUID で「orca_2mkl {name} -molden」を実行して {name}.molden.input を取ってきてください。"}
    log: list[str] = []
    safe = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_.+") else "_" for ch in name) or "calc"
    with tempfile.TemporaryDirectory(prefix="kn_fchk_") as td:
        tdp = Path(td)
        mi = tdp / f"{safe}.molden.input"
        if molden is not None:
            shutil.copyfile(molden, mi)
            log.append(f"{molden.name} を使います")
        else:
            shutil.copyfile(gbw, tdp / f"{safe}.gbw")
            r = subprocess.run([tools["orca_2mkl"], safe, "-molden"], cwd=td, capture_output=True, text=True,
                               timeout=TIMEOUT_S, errors="replace")
            log.append("$ orca_2mkl " + safe + " -molden\n" + (r.stdout + r.stderr)[-1500:])
            if not mi.is_file():
                return {"ok": False, "log": "\n".join(log),
                        "message": "orca_2mkl で .molden.input ができませんでした。.gbw を作った ORCA と orca_2mkl の版が"
                                   "同じか確認してください（ORCA 6 の .gbw は ORCA 6 の orca_2mkl が必要です）。"}
        fch = tdp / f"{safe}.fch"
        env = dict(os.environ)
        env.setdefault("Multiwfnpath", str(Path(tools["multiwfn"]).parent))  # settings.ini を見つけるため
        try:
            r = subprocess.run([tools["multiwfn"], str(mi)], cwd=td, input=MULTIWFN_STDIN.format(out=fch),
                               capture_output=True, text=True, timeout=TIMEOUT_S, errors="replace", env=env)
            log.append(f"$ Multiwfn {mi.name}（100 → 2 → 7 → .fch）\n" + (r.stdout + r.stderr)[-2500:])
        except subprocess.TimeoutExpired:
            return {"ok": False, "log": "\n".join(log), "message": "Multiwfn が時間内に終わりませんでした。"}
        if not fch.is_file():
            return {"ok": False, "log": "\n".join(log),
                    "message": "Multiwfn で .fch ができませんでした。下のログを確認してください。"}
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"{name}.fchk"
        shutil.move(str(fch), dest)
    return {"ok": True, "path": str(dest), "log": "\n".join(log),
            "message": f"{dest.name} を作りました（GaussView で開けます）。"}


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)])
