import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

// 初回の使い方ガイド：周りを暗くして、説明したいところだけを明るく見せる。
// どこからでも「スキップ」で閉じられ、ヘッダーの「使い方」からもう一度見られる。

export type TourStep = { target: string; title: string; body: string };

export const TOUR_KEY = "keisan-note-tour-v1";

export const TOUR_STEPS: TourStep[] = [
  {
    target: "[data-tour=side]",
    title: "フォルダ",
    body: "計算はフォルダごとにまとめて表示します。フォルダを選ぶと、真ん中にそのフォルダの分子の一覧が出ます。",
  },
  {
    target: "[data-tour=lineage]",
    title: "分子の一覧と系譜",
    body: "フォルダの分子が 1 行ずつ並びます（代表の計算の状態・エネルギー・虚振動）。行を押すと、その分子の計算がどの計算から続いているか（opt → freq など）が開きます。計算を押すと右側に詳細が出ます。「比較」で、このフォルダの計算で作れるエネルギー図を提案します。「推定」は名前から自動で分けたもので、あとから直せます。",
  },
  {
    target: "[data-tour=detail]",
    title: "計算の詳細",
    body: "3D 構造・自動要約・エネルギーなどの値・関係するファイルを確認できます。メモも書けます。",
  },
  {
    target: "[data-tour=todo]",
    title: "要対応",
    body: "SQUID から取ってくる log、途中で止まった計算、エラーで終わった計算をまとめて確認できます。",
  },
  {
    target: "[data-tour=compare]",
    title: "比較・エネルギー図",
    body: "原子数と電荷がそろう計算の組み合わせから、反応のエネルギー図を自動で作ります。",
  },
  {
    target: "[data-tour=search]",
    title: "検索",
    body: "計算名・汎関数・基底・メモ・組成式で計算を探せます。",
  },
  {
    target: "[data-tour=rescan]",
    title: "再スキャン",
    body: "計算が増えたり変わったりしたら押します。変わったファイルだけ読み直すので、すぐ終わります。",
  },
  {
    target: "[data-tour=help]",
    title: "使い方はいつでも",
    body: "このボタンで、この説明をもう一度見られます。",
  },
];

type Rect = { top: number; left: number; width: number; height: number };
const PAD = 6;
const GAP = 12;
const TIP_W = 320;

function rectOf(sel: string): Rect | null {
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

export default function Tour({ steps, onClose }: { steps: TourStep[]; onClose: () => void }) {
  const live = steps.filter((s) => document.querySelector(s.target));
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
    const el = document.querySelector(step.target) as HTMLElement | null;
    el?.scrollIntoView({ block: "nearest", inline: "nearest" });
    measure();
  }, [step, measure]);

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
  const r = rect ?? { top: window.innerHeight / 2, left: window.innerWidth / 2, width: 0, height: 0 };
  const tip = placeTip(r, tipH);

  return (
    <div className="tour" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      {/* 暗い幕（クリックしても下の画面には届かない） */}
      <div className="tour-block" />
      <div className="tour-hole" style={{ top: r.top, left: r.left, width: r.width, height: r.height }} />
      <div ref={tipRef} className="tour-tip card" style={{ top: tip.top, left: tip.left, width: tip.width }}>
        <div className="tour-count small muted">{i + 1} / {live.length}</div>
        <h3 id="tour-title">{step.title}</h3>
        <p>{step.body}</p>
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
