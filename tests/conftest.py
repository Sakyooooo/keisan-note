"""受け入れテストの共通設定。

実データのフォルダは環境変数 KEISAN_NOTE_TEST_ROOT で指定する（なければ tests/fixtures/DFT）。
  Windows:  set KEISAN_NOTE_TEST_ROOT=C:\\path\\to\\DFT
            python -m pytest
テストは読み取りのみ。索引は一時フォルダに作る。
"""
import os
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

DATA = Path(os.environ.get("KEISAN_NOTE_TEST_ROOT", ROOT_DIR / "tests" / "fixtures" / "DFT"))


def need_data():
    if not DATA.is_dir():
        pytest.skip(f"実データのフォルダがありません: {DATA}（KEISAN_NOTE_TEST_ROOT を設定してください）")


@pytest.fixture(scope="session")
def data_root():
    need_data()
    return DATA


@pytest.fixture(scope="session")
def indexed(data_root, tmp_path_factory):
    """実フォルダを1回スキャンした索引。"""
    from backend.model.db import connect
    from backend.scan import scan
    db = tmp_path_factory.mktemp("idx") / "index.sqlite"
    conn = connect(data_root, db)
    stats = scan(conn, data_root)
    return conn, stats


def calc(conn, name, dir_=None):
    q = "SELECT * FROM calculations WHERE name=?"
    args = [name]
    if dir_ is not None:
        q += " AND dir=?"
        args.append(dir_)
    rows = conn.execute(q, args).fetchall()
    assert rows, f"計算 {name} が見つかりません"
    return rows[0]
