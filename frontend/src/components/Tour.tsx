import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { IS_WEB } from "../web/host";

// 初回の使い方ガイド：周りを暗くして、説明したいところだけを明るく見せる。
// どこからでも「スキップ」で閉じられ、ヘッダーの「使い方」からもう一度見られる。

export type TourView = "lineage" | "todo" | "compare" | "screen";
/** target が空なら画面の真ん中に出す。view があればその画面に切り替えてから示す */
export type TourStep = { target: string; title: string; body: string; points?: string[]; view?: TourView };

// 説明を書き直したら番号を上げる（前の説明を見た人にも、もう一度だけ出る）
export const TOUR_KEY = "keisan-note-tour-v2";

export const TOUR_STEPS: TourStep[] = [
  {
    target: "",
    title: "計算ノートへようこそ",
    body: IS_WEB
      ? "Gaussian・ORCA の計算フォルダを読み込んで、系譜・自動要約・3D 構造・エネルギー図にまとめます。"
      : "DFT フォルダの Gaussian・ORCA の計算を読み込んで、系譜・自動要約・3D 構造・エネルギー図にまとめます。",
    points: IS_WEB
      ? ["ファイルはこのブラウザの中で読むだけで、どこにも送りません。", "フォルダには何も書き込みません。メモ・名前・図はこのブラウザに保存します。", "画面の主なところを 10 ステップで案内します（約 1 分）。"]
      : ["DFT フォルダは読むだけで、何も書き込みません。", "メモ・自分で付けた名前・図は、この PC の索引に保存します。", "画面の主なところを 10 ステップで案内します（約 1 分）。"],
  },
  {
    target: "[data-tour=side]",
    view: "lineage",
    title: "フォルダ",
    body: "計算はフォルダごとにまとまっています。フォルダを押すと、真ん中にその中の分子が並びます。",
    points: ["✎ で自分の名前と色の目印を付けられます（フォルダ名は変わりません）。", "「軌道」は HOMO・LUMO の cube がある印です。", "いちばん下に、フォルダ全体のメモを書けます。"],
  },
  {
    target: "[data-tour=lineage]",
    view: "lineage",
    title: "分子の一覧と系譜",
    body: "1 行が 1 つの分子で、代表の計算の状態・G・虚振動の数が出ます。行を押すと、計算のつながり（opt → freq など）が開きます。",
    points: ["小見出し（例：Mo_ 3）は、名前の頭が同じ分子のまとまりです。", "行や小見出しの ✎ で、名前と目印を付けられます。目印の色で絞り込めます。", "「推定」は名前から自動で分けたもので、系譜の中から直せます。", "「比較」で、このフォルダの計算で作れるエネルギー図を提案します。"],
  },
  {
    target: "[data-tour=detail]",
    view: "lineage",
    title: "計算の詳細",
    body: "系譜の中の計算を押すと、ここに 3D 構造・自動要約・値・ファイルが出ます。",
    points: ["3D は「最大化」で大きく見られます。「画像をコピー」で Word に Ctrl+V。「回せる構造をコピー」なら、Word の中でもマウスで回せます。", "cube があれば HOMO・LUMO を重ねて表示します。ORCA の計算は .fchk に変換できます。", "計算ごとにメモを書けます（検索にも使えます）。"],
  },
  {
    target: "[data-tour=cmp-auto]",
    view: "compare",
    title: "自動で見つけた反応",
    body: "原子数と電荷がそろう計算の組み合わせから、反応を探してエネルギー図の候補にします。「図を開く」で左に表示します。",
    points: ["違うときは「この反応は違う」「この段は要らない」「この計算を使う」で直せます。直したことは次から覚えています。", "足りない計算（TS が未計算など）も一覧に出ます。"],
  },
  {
    target: "[data-tour=cmp-diagram]",
    view: "compare",
    title: "エネルギー図",
    body: "図の上の構造はドラッグで回せます（Shift＋ドラッグで移動、ダブルクリックで元に戻る）。",
    points: ["「⛶ 全画面」で画面いっぱいに出し、ホイールで拡大、背景のドラッグで移動できます。", "「画像をコピー」で Word に Ctrl+V。「回せる図をコピー」なら、Word の中でも構造をマウスで回せます。", "できあがった図は「★ 完成形として保存」。自動の図の答え合わせにも使います。"],
  },
  {
    target: "[data-tour=screen]",
    view: "lineage",
    title: "スクリーニング",
    body: "出発状態から TS へ 1 段だけの反応（置換基やアルキンを変えた比べ方など）を、ΔG‡ の表にまとめます。行から図も開けます。",
  },
  {
    target: "[data-tour=todo]",
    view: "lineage",
    title: "要対応",
    body: "SQUID から取ってくる log、途中で止まった計算、エラーで終わった計算をまとめて確認できます。",
  },
  {
    target: "[data-tour=search]",
    view: "lineage",
    title: "検索",
    body: "計算名・汎関数・基底・メモ・組成式で計算を探せます。",
  },
  {
    target: "[data-tour=rescan]",
    view: "lineage",
    title: "再スキャン",
    body: IS_WEB
      ? "フォルダの中身が変わったら押します。変わったファイルだけ読み直すので、すぐ終わります。"
      : "SQUID から log を取ってきたら押します。変わったファイルだけ読み直すので、すぐ終わります。",
  },
  {
    target: "[data-tour=help]",
    view: "lineage",
    title: "使い方はいつでも",
    body: "このボタンで、この説明をもう一度見られます。",
  },
];

type Rect = { top: number; left: number; width: number; height: number };
const PAD = 6;
const GAP = 12;
const TIP_W = 360;

function rectOf(sel: string): Rect | null {
  if (!sel) return null;
  const el = document.querySelector(sel) as HTMLElement | null;
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (r.width === 0 && r.height === 0) return null;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  // 画面からはみ出す大きな枠は、見えている部分だけを囲む
  const top = Math.max(r.top - PAD, 4);
  const left = Math.max(r.left - PAD, 4);
  const bottom = Math.min(r.bottom + PAD, vh - 4);
  const right = Math.min(r.right + PAD, vw - 4);
  return { top, left, width: right - left, height: bottom - top };
}

function placeTip(r: Rect, tipH: number) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const w = Math.min(TIP_W, vw - 24);
  const clampX = (x: number) => Math.max(12, Math.min(x, vw - w - 12));
  const clampY = (y: number) => Math.max(12, Math.min(y, vh - tipH - 12));
  if (r.top + r.height + GAP + tipH < vh - 8) return { top: r.top + r.height + GAP, left: clampX(r.left), width: w };
  if (r.top - GAP - tipH > 8) return { top: r.top - GAP - tipH, left: clampX(r.left), width: w };
  if (r.left + r.width + GAP + w < vw - 8) return { top: clampY(r.top), left: r.left + r.width + GAP, width: w };
  if (r.left - GAP - w > 8) return { top: clampY(r.top), left: r.left - GAP - w, width: w };
  // どこにも収まらない（大きな枠）ときは、枠の中の下のほうに重ねる
  return { top: clampY(r.top + r.height - tipH - 16), left: clampX(r.left + 16), width: w };
}

export default function Tour({ steps, onClose, onView }: { steps: TourStep[]; onClose: () => void; onView?: (v: TourView) => void }) {
  // 画面を切り替えずに見られる場所がないステップ（例：軌道がないときの印）は飛ばす。
  // 別の画面のステップは、切り替えてから探す
  const [live] = useState(() => steps.filter((s) => !s.target || s.view || document.querySelector(s.target)));
  const [i, setI] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  const [tipH, setTipH] = useState(160);
  const tipRef = useRef<HTMLDivElement>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const step = live[i];

  const finish = useCallback(() => {
    try {
      localStorage.setItem(TOUR_KEY, "done");
    } catch {
      /* 覚えられなくても閉じる */
    }
    onClose();
  }, [onClose]);

  const measure = useCallback(() => {
    if (!step) return;
    setRect(rectOf(step.target));
    if (tipRef.current) setTipH(tipRef.current.offsetHeight);
  }, [step]);

  useLayoutEffect(() => {
    if (!step) return;
    if (step.view) onView?.(step.view);
    setRect(null);
    // 画面を切り替えたあと、中身が出るのを少し待ってから囲む
    const go = () => {
      const el = step.target ? (document.querySelector(step.target) as HTMLElement | null) : null;
      el?.scrollIntoView({ block: "nearest", inline: "nearest" });
      measure();
    };
    go();
    const t = setTimeout(go, 250);
    return () => clearTimeout(t);
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    const t = setInterval(measure, 500); // 中身の読み込みで大きさが変わっても追いかける
    return () => {
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
      clearInterval(t);
    };
  }, [measure]);

  useEffect(() => {
    nextRef.current?.focus();
  }, [i]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") finish();
      else if (e.key === "ArrowRight") setI((x) => Math.min(x + 1, live.length - 1));
      else if (e.key === "ArrowLeft") setI((x) => Math.max(x - 1, 0));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [finish, live.length]);

  if (!step) return null;
  const last = i === live.length - 1;
  // 囲むものがない（ようこそ・まだ出ていない）ときは、画面の真ん中に出す
  const center = !rect;
  const r = rect ?? { top: window.innerHeight / 2, left: window.innerWidth / 2, width: 0, height: 0 };
  const w = Math.min(TIP_W + (center ? 60 : 0), window.innerWidth - 24);
  const tip = center
    ? { top: Math.max(12, (window.innerHeight - tipH) / 2), left: (window.innerWidth - w) / 2, width: w }
    : placeTip(r, tipH);

  return (
    <div className="tour" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      {/* 暗い幕（クリックしても下の画面には届かない） */}
      <div className={`tour-block ${center ? "dim" : ""}`} />
      {!center && <div className="tour-hole" style={{ top: r.top, left: r.left, width: r.width, height: r.height }} />}
      <div ref={tipRef} className="tour-tip card" style={{ top: tip.top, left: tip.left, width: tip.width }}>
        <div className="tour-count small muted">{i + 1} / {live.length}</div>
        <h3 id="tour-title">{step.title}</h3>
        <p>{step.body}</p>
        {step.points && step.points.length > 0 && (
          <ul className="tour-points">
            {step.points.map((t, k) => <li key={k}>{t}</li>)}
          </ul>
        )}
        <div className="tour-dots" aria-hidden="true">
          {live.map((_, k) => <span key={k} className={k === i ? "on" : ""} />)}
        </div>
        <div className="tour-btns">
          <button type="button" className="tour-skip" onClick={finish}>スキップ</button>
          <div className="grow" />
          {i > 0 && <button type="button" onClick={() => setI(i - 1)}>戻る</button>}
          <button ref={nextRef} type="button" className="primary" onClick={() => (last ? finish() : setI(i + 1))}>
            {last ? "はじめる" : "次へ"}
          </button>
        </div>
      </div>
    </div>
  );
}
