"""SQLite スキーマ。索引はアプリのデータフォルダに置き、読み込むフォルダには何も書かない。

スキャンのたびに作り直す表（files 以外の計算結果）と、ユーザーが入力して残す表
（notes, user_groups, group_assign, manual_edges, edge_decisions, settings）を分けている。
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY,
  path TEXT UNIQUE NOT NULL,      -- ルートからの相対パス（/ 区切り）
  dir TEXT NOT NULL,
  name TEXT NOT NULL,
  stem TEXT NOT NULL,
  ext TEXT NOT NULL,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  quick_hash TEXT,
  full_hash TEXT,
  parsed_at REAL,
  parse_error TEXT,
  parsed_json TEXT                -- パース結果のキャッシュ（size と mtime が変わらなければ再利用）
);

CREATE TABLE IF NOT EXISTS calculations (
  id INTEGER PRIMARY KEY,
  key TEXT UNIQUE NOT NULL,       -- 再スキャンしても変わらない識別子（フォルダ/名前）
  name TEXT NOT NULL,
  display_name TEXT NOT NULL,
  dir TEXT NOT NULL,
  group_id INTEGER,
  chk TEXT, oldchk TEXT,
  route TEXT, job_types TEXT,
  method TEXT, basis_map TEXT, ecp_map TEXT, main_basis TEXT,
  solvent_model TEXT, solvent TEXT, dispersion TEXT,
  charge INTEGER, multiplicity INTEGER, title TEXT,
  status TEXT, error_link INTEGER, status_hint TEXT,
  n_atoms INTEGER, formula TEXT,
  e_scf REAL, scf_method TEXT, zpe REAL, h REAL, g REAL, n_imag INTEGER, lowest_freq REAL,
  s2_before REAL, s2_after REAL,
  homo_index INTEGER, homo_energy REAL, lumo_energy REAL,
  cpu_time_s REAL, elapsed_s REAL, finished_at TEXT,
  elapstim_req_s INTEGER,
  temperature REAL, pressure REAL,
  d_type TEXT,                    -- log に出た d 関数の種類（5D / 6D）
  memo TEXT, is_representative INTEGER DEFAULT 0,
  is_copy INTEGER DEFAULT 0,
  summary TEXT,
  structure_json TEXT, structure_source TEXT,
  detail_json TEXT,
  sort_time REAL
);

CREATE TABLE IF NOT EXISTS calc_files (
  calc_id INTEGER, file_id INTEGER, role TEXT
);

CREATE TABLE IF NOT EXISTS edges (
  parent_id INTEGER, child_id INTEGER, kind TEXT, confidence TEXT, confirmed_by_user INTEGER DEFAULT 0,
  note TEXT
);

CREATE TABLE IF NOT EXISTS groups (
  id INTEGER PRIMARY KEY, gkey TEXT, name TEXT, rule TEXT, confirmed INTEGER DEFAULT 0, user_group_id INTEGER
);

CREATE TABLE IF NOT EXISTS opt_steps (
  calc_id INTEGER, step INTEGER, e_scf REAL, max_force REAL, rms_force REAL, max_disp REAL, rms_disp REAL,
  converged_flags TEXT
);

CREATE TABLE IF NOT EXISTS scan_points (
  calc_id INTEGER, idx INTEGER, coord_label TEXT, value REAL, e_scf REAL, converged INTEGER
);

CREATE TABLE IF NOT EXISTS frequencies (
  calc_id INTEGER, idx INTEGER, freq REAL, ir_intensity REAL, raman REAL
);

CREATE TABLE IF NOT EXISTS nics_points (
  calc_id INTEGER, atom_index INTEGER, iso REAL, aniso REAL, zz REAL,
  axis TEXT                       -- zz の向き：normal＝環の法線、z＝log の z 軸
);

CREATE TABLE IF NOT EXISTS expected_outputs (
  script_file_id INTEGER, expected_name TEXT, expected_dir TEXT, kind TEXT, present_file_id INTEGER,
  calc_id INTEGER
);

-- ここから下はユーザーの入力。スキャンで消さない。
CREATE TABLE IF NOT EXISTS notes (
  target TEXT, target_id TEXT, text TEXT, updated_at REAL, PRIMARY KEY (target, target_id)
);
CREATE TABLE IF NOT EXISTS user_groups (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, confirmed INTEGER DEFAULT 1, created_at REAL
);
CREATE TABLE IF NOT EXISTS group_assign (
  calc_key TEXT PRIMARY KEY, user_group_id INTEGER
);
CREATE TABLE IF NOT EXISTS manual_edges (
  parent_key TEXT, child_key TEXT, created_at REAL, PRIMARY KEY (parent_key, child_key)
);
CREATE TABLE IF NOT EXISTS edge_decisions (
  parent_key TEXT, child_key TEXT, kind TEXT, decision TEXT, PRIMARY KEY (parent_key, child_key, kind)
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE IF NOT EXISTS scan_meta (
  key TEXT PRIMARY KEY, value TEXT
);

CREATE INDEX IF NOT EXISTS idx_calc_files_calc ON calc_files(calc_id);
CREATE INDEX IF NOT EXISTS idx_calc_files_file ON calc_files(file_id);
CREATE INDEX IF NOT EXISTS idx_opt_steps_calc ON opt_steps(calc_id);
CREATE INDEX IF NOT EXISTS idx_freq_calc ON frequencies(calc_id);
"""

DERIVED_TABLES = ("calculations", "calc_files", "edges", "groups", "opt_steps", "scan_points", "frequencies",
                  "nics_points", "expected_outputs")


# 前の版で作った索引にない列（CREATE TABLE IF NOT EXISTS では増えない）
ADDED_COLUMNS = (("calculations", "d_type"), ("nics_points", "axis"))


def app_data_dir() -> Path:
    env = os.environ.get("KEISAN_NOTE_DATA")
    if env:
        p = Path(env)
    elif sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "keisan-note"
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "keisan-note"
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path_for_root(root: str | Path) -> Path:
    r = str(Path(root).resolve())
    h = hashlib.sha1(r.lower().encode("utf-8")).hexdigest()[:12]
    return app_data_dir() / f"index_{h}.sqlite"


def connect(root: str | Path, db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else db_path_for_root(root)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=" + ("DELETE" if os.environ.get("KEISAN_NOTE_WEB") else "WAL"))
    conn.executescript(SCHEMA)
    for table, col in ADDED_COLUMNS:
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
    conn.execute("INSERT OR REPLACE INTO scan_meta(key, value) VALUES ('root', ?)", (str(Path(root).resolve()),))
    conn.commit()
    return conn


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, value))
    conn.commit()
