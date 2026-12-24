"""ORCA の結果（.gbw / .molden.input）を Gaussian の .fchk に変換する（ローカル版だけ）。

手順：（.gbw しかなければ orca_2mkl <名前> -molden で）<名前>.molden.input → .fchk。
molden → fchk は計算ノートの中で行う（IOData ライブラリ。ORCA の molden の規格外の正規化・符号も直す）。
Multiwfn は入れなくてよい。IOData が使えないときだけ、入っていれば Multiwfn（100 → 2 → 7）を使う。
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


# def2 系の ECP（def2-ECP）で内殻として除く電子の数
def _def2_core(z: int) -> int:
    if 37 <= z <= 54:
        return 28
    if 55 <= z <= 57:
        return 46
    if 58 <= z <= 71:
        return 28
    if 72 <= z <= 86:
        return 60
    return 0


def builtin_available() -> bool:
    try:
        import iodata  # noqa: F401
        return True
    except Exception:
        return False


def molden_to_fchk(src: Path, dst: Path, charge: int | None = None, title: str | None = None) -> str:
    """molden（ORCA の .molden.input など）→ Gaussian の .fchk。戻り値はメモ（ECP の扱いなど）。"""
    import warnings
    import numpy as np
    from iodata import dump_one, load_one
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        d = load_one(str(src))
    note = ""
    nelec = float(d.mo.nelec)
    core = d.atcorenums.astype(float).copy()
    if charge is not None:
        missing = core.sum() - charge - nelec  # ECP で除いた内殻電子（molden には ECP の情報がない）
        if missing > 0.5:
            want = np.array([_def2_core(int(z)) if abs(c - z) < 1e-6 else 0 for z, c in zip(d.atnums, core)], float)
            if abs(want.sum() - missing) < 0.5:
                core = core - want
                els = sorted({int(z) for z, w in zip(d.atnums, want) if w})
                from .parsers.common import ELEMENTS
                note = "ECP の内殻電子を除いた核電荷にしました（" + "・".join(ELEMENTS[z] for z in els) + "）。"
            else:
                note = f"電子数と電荷が合いません（内殻 {missing:.0f} 電子分）。軌道の表示には影響しません。"
    d.atcorenums = core
    d.title = (title or src.name)[:72]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        dump_one(d, str(dst), fmt="fchk")
    return note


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


def convert(root: Path, name: str, gbw: Path | None, molden: Path | None, out_dir: Path, tools: dict,
            charge: int | None = None, out_name: str | None = None) -> dict:
    """1つの計算を .fchk にする。out_name は書き出すファイルの名前（拡張子なし、省略すると計算名）。戻り値：{ok, path, message, log}"""
    out_dir = Path(out_dir)
    if _inside(out_dir, root):
        return {"ok": False, "message": "変換先が読み込み中のフォルダの中です。計算フォルダには書き込まないので、別のフォルダを指定してください。"}
    if molden is None and gbw is None:
        return {"ok": False, "message": f"{name}.gbw も {name}.molden.input も手元にありません。"
                                        f"SQUID で「orca_2mkl {name} -molden」を実行して {name}.molden.input を取ってきてください。"}
    builtin = builtin_available()
    if not builtin and tools.get("multiwfn") is None:
        return {"ok": False, "message": "変換に使う部品（IOData）が入っていません。keisan-note.bat で起動し直すと自動で入ります"
                                        "（初回だけネット接続が必要）。"}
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
        note = ""
        if builtin:
            try:
                note = molden_to_fchk(mi, fch, charge, name)
                log.append("molden → fchk（計算ノートの中で変換）" + (f"：{note}" if note else ""))
            except Exception as e:  # 読めない molden など
                log.append(f"計算ノートの中での変換に失敗：{type(e).__name__}: {e}")
                if fch.exists():
                    fch.unlink()
        if not fch.is_file() and tools.get("multiwfn"):
            env = dict(os.environ)
            env.setdefault("Multiwfnpath", str(Path(tools["multiwfn"]).parent))  # settings.ini を見つけるため
            try:
                r = subprocess.run([tools["multiwfn"], str(mi)], cwd=td, input=MULTIWFN_STDIN.format(out=fch),
                                   capture_output=True, text=True, timeout=TIMEOUT_S, errors="replace", env=env)
                log.append(f"$ Multiwfn {mi.name}（100 → 2 → 7 → .fch）\n" + (r.stdout + r.stderr)[-2500:])
            except subprocess.TimeoutExpired:
                return {"ok": False, "log": "\n".join(log), "message": "Multiwfn が時間内に終わりませんでした。"}
        if not fch.is_file():
            return {"ok": False, "log": "\n".join(log), "message": ".fchk を作れませんでした。下のログを確認してください。"}
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"{out_name or name}.fchk"
        shutil.move(str(fch), dest)
    return {"ok": True, "path": str(dest), "log": "\n".join(log),
            "message": f"{dest.name} を作りました（GaussView で開けます）。" + (note or "")}


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)])
