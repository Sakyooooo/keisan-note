# 計算ノート（keisan-note）

**ブラウザ版：https://sakyooooo.github.io/keisan-note/** （Chrome / Edge 推奨。インストール不要）

Vercel 版：**https://keisan-note.vercel.app/** （同じもの。main への push で自動更新）

Gaussian 16 の計算フォルダ（.com / .log / .sh / .fchk / .cub など）を**読み取り専用で**読み込んで、
系譜・自動要約・3D構造・最適化の収束・「SQUIDから取ってくるファイル」を一覧するローカル Web アプリです。

- 読み込むフォルダには**何も書き込みません**（テストで確認しています）。
- 索引・メモ・グループ名などは `%LOCALAPPDATA%\keisan-note\` の SQLite に保存します。

## ブラウザ版

URL を開いて「フォルダを選ぶ」で計算フォルダを選ぶだけで使えます。

- ファイルはブラウザの中（[Pyodide](https://pyodide.org/) で動く Python）で読むだけで、**どこにも送信しません**。
  通信はこのサイトのプログラムを読み込むときだけです。
- 索引・メモ・エネルギー図はそのブラウザの IndexedDB に保存されます。2回目からは変わったファイルだけ読み直します。
- 中身はローカル版と同じ Python のコード（backend/）です。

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
