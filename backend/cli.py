"""起動コマンド：keisan-note --root "<フォルダ>" でブラウザが開く。"""
from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _free_port(preferred: int) -> int:
    for p in [preferred] + list(range(preferred + 1, preferred + 20)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return preferred


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="keisan-note", description="計算ノート：Gaussian の計算結果を読み取り専用で整理・表示します")
    ap.add_argument("--root", required=True, help="計算結果のフォルダ（読み取りのみ。書き込みはしません）")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="研究室で共有するときは 0.0.0.0")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--scan-only", action="store_true", help="索引を作って結果を表示して終了")
    args = ap.parse_args(argv)

    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"フォルダが見つかりません: {root}")
        sys.exit(1)

    def show(i: int, n: int, path: str) -> None:
        print(f"\r{i + 1}/{n} {path[-60:]:60s}", end="", flush=True)

    if args.scan_only:
        from .model.db import connect, db_path_for_root
        from .scan import scan
        conn = connect(root)
        st = scan(conn, root, progress=show)
        print()
        print(f"{st['n_files']} ファイル、{st['total_size'] / 1e6:.0f} MB、{st['n_parsed']} 件をパース、{st['elapsed_s']} 秒")
        print(f"索引: {db_path_for_root(root)}")
        return

    import uvicorn
    from .app import LOCAL_HOSTS, create_app

    print(f"計算ノート：{root} を読み込み中…（読み取りのみ）")
    t0 = time.time()
    app = create_app(root, local_only=args.host in LOCAL_HOSTS, progress=show)
    print(f"\r読み込み完了（{time.time() - t0:.1f} 秒）{'':60s}")
    port = _free_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    print(f"ブラウザで {url} を開きます。終了するときはこの画面で Ctrl+C を押してください。")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
