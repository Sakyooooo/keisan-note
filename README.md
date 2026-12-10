# 計算ノート（keisan-note）

**ブラウザ版：https://sakyooooo.github.io/keisan-note/** （Chrome / Edge 推奨。インストール不要）

Vercel 版：**https://keisan-note.vercel.app/** （同じもの。main への push で自動更新）

Gaussian 16 と ORCA（5.x / 6.x）の計算フォルダ（Gaussian の .com / .log / .sh / .fchk / .cub、ORCA の .inp / .out / .hess など）を**読み取り専用で**読み込んで、
系譜・自動要約・3D構造・最適化の収束・「SQUIDから取ってくるファイル」を一覧するローカル Web アプリです。

- 読み込むフォルダには**何も書き込みません**（テストで確認しています）。
- 索引・メモ・グループ名などは `%LOCALAPPDATA%\keisan-note\` の SQLite に保存します。

## ブラウザ版

URL を開いて「フォルダを選ぶ」で計算フォルダを選ぶだけで使えます。

- ファイルはブラウザの中（[Pyodide](https://pyodide.org/) で動く Python）で読むだけで、**どこにも送信しません**。
  通信はこのサイトのプログラムを読み込むときだけです。
- 索引・メモ・エネルギー図はそのブラウザの IndexedDB に保存されます。2回目からは変わったファイルだけ読み直します。
- 中身はローカル版と同じ Python のコード（backend/）です。

## 軌道の表示

- `.cub` があれば、その軌道を 3D 表示のボタンで表示します。
- `.fchk` があれば、cube を作っていなくても、3D 表示の「軌道を選ぶ（fchk から計算）」から HOMO−n〜LUMO+n（開殻は α・β）を選ぶと、
  その場で MO 係数から計算して表示します（frontend/src/orbital/）。読むのは fchk の先頭と軌道 1 本分の係数だけなので、数百 MB の fchk でもすぐ出ます。
  Gaussian の cubegen の cube と、値が cube の桁数の範囲で一致することを確認しています（球面調和の d・直交座標の d/f）。

## ローカル版の起動（Windows）

1. Python 3.11 以上を入れておく（python.org のインストーラで「py launcher」付き）。
2. このフォルダの `keisan-note.bat` をダブルクリック。
   - 初回だけ `.venv` を作ってパッケージを入れます（1〜2分、ネット接続が必要）。
   - ブラウザが自動で開きます。閉じるときは黒い画面で Ctrl+C。
3. 読み込むフォルダは `root.txt` の1行目に書きます（例：`C:\Users\あなた\Desktop\DFT`）。

コマンドで起動する場合：

```
py -3 start.py --root "C:\別のフォルダ"
```

オプション：`--port 8765`、`--no-browser`、`--scan-only`（索引だけ作って終了）。

## ORCA

- `.inp` を入力、`.out`（`.log` でも可。中身で ORCA か Gaussian かを判定）を出力として、Gaussian と同じ一覧・要約・系譜・比較に載せます。
  同じ名前の `.gbw` / `.hess` / `.xyz` / `_trj.xyz` などはその計算のファイルとしてまとめます。
- 読む値：入力のエコー（! 行・%ブロック）、FINAL SINGLE POINT ENERGY、最適化の収束、最終構造、軌道エネルギー、
  振動・IR、熱化学（G・H・ZPE）、〈S²〉、NMR、緩和スキャン、終了状態（ORCA TERMINATED NORMALLY / error termination）。
  `.out` に振動がなければ `.hess` から読みます。
- 系譜：`%moinp "x.gbw"` と `* xyzfile … x.xyz` を親子としてつなぎます。
- 手法名は「B3LYP（ORCA）」のように表示し、Gaussian の同名の汎関数とは別の条件として扱います
  （ORCA の B3LYP は VWN の種類が Gaussian と違うなど、同じ名前でもエネルギーを直接比べられないため）。
- .sh の `orca x.inp > x.out` の行から、SQUID から取ってくる .out も一覧します。
- **.fchk に変換**（ローカル版）：ORCA の計算の詳細にある「.fchk に変換」で `<名前>.fchk` を作ります（GaussView で開けます）。
  `<名前>.molden.input` から計算ノートの中で変換するので、Multiwfn などを入れる必要はありません
  （[IOData](https://github.com/theochem/iodata) を使用。ORCA の molden の正規化・符号の癖も直します。def2-ECP の内殻は電荷と電子数から除きます）。
  `.molden.input` は SQUID で `orca_2mkl <名前> -molden` を実行すると作れます（ジョブの .sh で orca の行の後に書いておくと毎回できます）。
  `.gbw` しかなく PC に ORCA があれば、orca_2mkl も計算ノートが実行します。元のファイルは一時フォルダにコピーしてから変換し、
  できた .fchk は計算フォルダの外（既定は `ドキュメント\keisan-note\fchk`）に置きます。ブラウザ版では変換できません。

## 画面

- **系譜**：分子グループごとに %oldchk / geom=check / 生成スクリプト / タイトルからの推定で親子をつないだ表。
  右に 3D 構造、自動要約、値、ファイル、最適化の収束グラフ、メモ。
- **要対応**：SQUID から取ってくる log（scp コマンドをコピーできる）、未完了・エラー終了とその原因の目安、整理候補（表示のみ）。
- **比較**：反応エネルギー図（ΔG / ΔH / ΔE、1 M 標準状態補正つき）。各状態は計算の足し算で、
  条件チェック（汎関数・元素ごとの基底・溶媒・分散補正・freq・虚振動・原子数・温度）と、一重項／三重項の比較を表示。
  図は SVG / PNG で書き出せます。図の定義は索引 DB に保存（フォルダには書きません）。
- スキャン・スペクトルの画面はまだです。

## 開発

公開リポジトリには計算データ（log / com / fchk など）、索引、個人の設定、実データを使うテストは入れません（.gitignore）。


```
pip install -e ".[test]"
KEISAN_NOTE_TEST_ROOT=<DFTフォルダ> python -m pytest -q
cd frontend && npm install && npm run build   # ローカル版：backend/static に出力
npm run build:web                             # ブラウザ版：frontend/dist-web に出力（gh-pages ブランチで公開）
```
