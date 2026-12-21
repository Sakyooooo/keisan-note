# Pyodide

このフォルダのファイルは [Pyodide](https://github.com/pyodide/pyodide) 0.26.4 の配布物（pyodide-core と sqlite3 モジュール）をそのまま置いたものです。
Pyodide は Mozilla Public License 2.0（https://www.mozilla.org/MPL/2.0/）で配布されています。ソースコードは上の GitHub リポジトリにあります。

## ORCA → .fchk 変換で使うもの（変換ボタンを押したときだけ読み込む）

- numpy-1.26.4-cp312-cp312-pyodide_2024_0_wasm32.whl・attrs-23.2.0-py3-none-any.whl・six-1.16.0-py2.py3-none-any.whl：
  Pyodide 0.26.4 の配布物（pyodide-0.26.4.tar.bz2）に含まれるものをそのまま置いたもの。
  numpy は BSD-3-Clause（https://github.com/numpy/numpy）、attrs は MIT（https://github.com/python-attrs/attrs）、
  six は MIT（https://github.com/benjaminp/six）。
- qc_iodata-1.0.1-py3-none-any.whl：PyPI の [qc-iodata](https://pypi.org/project/qc-iodata/) 1.0.1 をそのまま置いたもの。
  GNU Lesser General Public License v3.0（https://github.com/theochem/iodata）。変更はしていません。
  ブラウザ版では scipy の代わりに backend/webshim/scipy（IOData が使う関数だけを numpy で用意したもの）を使います。
