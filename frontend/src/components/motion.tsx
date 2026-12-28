// 画面の動き。自分用の「モーション集」（motion-library）から、この画面に合う控えめなものを選んで、CSS とブラウザの機能だけで作り直したもの。
// M- のあとの数字はモーション集の番号。ばね（自然）・きびきび などの性格の値は styles.css の「動き」にまとめてある。
// Windows の「アニメーション効果」を切っているとき（prefers-reduced-motion）は動かさない。
import { ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";

const calm = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
const SPRING_MS = 500;

/** モーション集の「自然」のばね。linear() がないブラウザでは近い曲線にする */
let spring: string | null = null;
function springEase() {
  if (spring === null) {
    const v = getComputedStyle(document.documentElement).getPropertyValue("--spring").trim();
    spring = v && CSS.supports("transition-timing-function", v) ? v : "cubic-bezier(0.22, 1, 0.36, 1)";
  }
  return spring;
}

/** 選んでいるものの地（または左の線）が滑って移る（M-040・M-465・M-1113）。
 *  並びの入れ物の最初に置く。of は選んでいるものを指すセレクタ。親が描き直されるたびに位置を合わせる */
export function Glide({ of = ".on", rail = false }: { of?: string; rail?: boolean }) {
  const ref = useRef<HTMLSpanElement>(null);
  const place = useRef(() => {});
  place.current = () => {
    const el = ref.current, box = el?.parentElement;
    if (!el || !box) return;
    const on = box.querySelector<HTMLElement>(`:scope > ${of}`);
    if (!on) {
      el.style.opacity = "0";
      el.classList.remove("ready");
      return;
    }
    el.style.transform = `translate(${on.offsetLeft}px, ${on.offsetTop}px)`;
    if (!rail) el.style.width = `${on.offsetWidth}px`;
    el.style.height = `${on.offsetHeight}px`;
    el.style.opacity = "1";
    // はじめに出すときは滑らせない
    if (!el.classList.contains("ready")) {
      void el.offsetWidth;
      el.classList.add("ready");
    }
  };
  useLayoutEffect(() => place.current());
  useEffect(() => {
    const box = ref.current?.parentElement;
    if (!box) return;
    const ro = new ResizeObserver(() => place.current());
    ro.observe(box);
    return () => ro.disconnect();
  }, []);
  return <span ref={ref} className={`glide ${rail ? "rail" : ""}`} aria-hidden="true" />;
}

/** 中身が下に開く（M-458）。出てきたときに 1 回だけ動く */
export function Unfold({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || calm()) return;
    const h = el.offsetHeight;
    const opt = { duration: SPRING_MS, easing: springEase() };
    el.style.overflow = "hidden"; // 開き終わったら戻す（中の小窓が切れないように）
    const a = el.animate([{ height: "0px" }, { height: `${h}px` }], opt);
    const b = (el.firstElementChild as HTMLElement | null)?.animate([{ opacity: 0, transform: "translateY(-10px)" }, { opacity: 1, transform: "none" }], opt);
    const end = () => { el.style.overflow = ""; };
    a.onfinish = a.oncancel = end;
    return () => { a.cancel(); b?.cancel(); end(); };
  }, []);
  return <div ref={ref}>{children}</div>;
}

/** 並びが順に浮かぶ（M-440）。key が変わったときだけ動く（絞り込みや並べ替えでは動かない）。遅れは全部で 0.3 秒まで */
export function useListIn(ref: React.RefObject<HTMLElement>, key: unknown) {
  useLayoutEffect(() => {
    if (key === undefined || key === null || calm() || !ref.current) return;
    const rows = Array.from(ref.current.children).slice(0, 16);
    const gap = Math.min(40, 300 / Math.max(1, rows.length));
    const as = rows.map((r, i) => r.animate([{ opacity: 0, transform: "translateY(14px)" }, { opacity: 1, transform: "none" }],
      { duration: SPRING_MS, delay: i * gap, easing: springEase(), fill: "backwards" }));
    return () => as.forEach((a) => a.cancel());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
}

/** 押したあと少しのあいだ true になる（コピーできたしるし用） */
export function useDone(ms = 1600): [string | null, (what: string) => void] {
  const [done, setDone] = useState<{ what: string } | null>(null);
  useEffect(() => {
    if (!done) return;
    const t = setTimeout(() => setDone(null), ms);
    return () => clearTimeout(t);
  }, [done, ms]);
  return [done?.what ?? null, (what) => setDone({ what })];
}

/** ボタンの文字が上へ抜けて ✓ に変わる（M-060）。できたことの言葉は、別に出しているお知らせで伝える */
export function DoneLabel({ on, children }: { on: boolean; children: ReactNode }) {
  return (
    <span className={`done-label ${on ? "is-done" : ""}`}>
      <span className="done-text">{children}</span>
      <svg className="done-mark" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
    </span>
  );
}

/** 更新の矢印（M-064・M-733）。turning のあいだ回る */
export function RefreshMark({ turning }: { turning: boolean }) {
  return <svg className={`refresh-mark ${turning ? "turning" : ""}`} viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 11-2.5-5.8M20 4v4.5h-4.5" /></svg>;
}

/** 読み込み中：仮の形に光が通る（M-745）。すぐ終わるときはちらつかないよう、少し待ってから出す */
export function Loading({ lines = 3 }: { lines?: number }) {
  return (
    <div className="bones" role="status" aria-label="読み込み中">
      {Array.from({ length: lines }, (_, i) => <span key={i} style={{ width: `${[72, 92, 58, 84][i % 4]}%` }} />)}
    </div>
  );
}
