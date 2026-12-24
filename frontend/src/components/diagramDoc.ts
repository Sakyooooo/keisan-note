import { useEffect, useRef, useState } from "react";
import { api, Diagram } from "../api";

/** 開いている図 1 つ。key は開くたびに変わる番号。rev は編集のたびに増え、savedRev は保存できたところまでの rev（同じなら保存済み） */
type Doc = { key: number; d: Diagram; rev: number; savedRev: number; saving: Promise<void> | null; timer: number; deleted?: boolean };

// 最後に開いていた図。ほかのタブに移って戻ってきたとき、同じ図（まだ保存していない変更も）から続けられるようにする
let last: Doc | null = null;
let opened = 0;

/**
 * 図の編集と自動保存。作業中の図は、編集してから少し待って保存する（索引 DB に。フォルダには書かない）。
 * - 保存している間に編集した分は、終わってからもう一度保存する
 * - 別の図に移るとき・画面を離れるときは、待たずに保存する
 * - 完成形の図は勝手に上書きしない（「完成形を更新」を押したときだけ）
 */
export function useDiagramDoc(onStored: (d: Diagram) => void) {
  const [, setTick] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const live = useRef(true);
  const stored = useRef(onStored);
  stored.current = onStored;
  const redraw = () => live.current && setTick((n) => n + 1);

  const save = async (doc: Doc): Promise<void> => {
    window.clearTimeout(doc.timer);
    while (doc.saving) await doc.saving;
    if (doc.rev === doc.savedRev || doc.d.finished || doc.deleted) return;
    const { rev, d } = doc;
    doc.saving = api
      .saveDiagram({ id: d.id || null, title: d.title, spec: d.spec })
      .then((r) => {
        doc.d = { ...doc.d, id: r.id };
        doc.savedRev = rev;
        if (!live.current) return;
        stored.current({ ...d, id: r.id });
        setError(null);
      })
      .catch((e) => {
        if (live.current) setError(String((e as Error)?.message || e));
      })
      .finally(() => {
        doc.saving = null;
        redraw();
      });
    await doc.saving;
  };
  const later = (doc: Doc) => {
    window.clearTimeout(doc.timer);
    if (!doc.d.finished) doc.timer = window.setTimeout(() => save(doc), 500);
  };

  /** 図を開く。dirty：開いた時点でまだ保存していない内容（複製・読み込んだ定義など） */
  const open = (d: Diagram, dirty = false) => {
    if (last) save(last);
    last = { key: ++opened, d, rev: dirty ? 1 : 0, savedRev: 0, saving: null, timer: 0 };
    if (dirty) later(last);
    redraw();
  };
  const edit = (d: Diagram) => {
    if (!last) return;
    last.d = d;
    last.rev++;
    later(last);
    redraw();
  };
  /** 今すぐ保存する。finished：true＝完成形として保存、false＝完成形から外す */
  const store = async (finished: boolean) => {
    const doc = last;
    if (!doc) return;
    window.clearTimeout(doc.timer);
    while (doc.saving) await doc.saving;
    const { rev, d } = doc;
    const r = await api.saveDiagram({ id: d.id || null, title: d.title, spec: d.spec, finished });
    // 返ってくるまでの間に編集していたら、その内容は残す（まだ保存していない変更として扱う）
    doc.d = doc.rev === rev ? r : { ...r, title: doc.d.title, spec: doc.d.spec };
    doc.savedRev = rev;
    if (doc.rev !== rev) later(doc);
    stored.current(r);
    redraw();
  };
  const remove = async () => {
    const doc = last;
    if (!doc?.d.id) return;
    window.clearTimeout(doc.timer);
    while (doc.saving) await doc.saving;
    await api.deleteDiagram(doc.d.id);
    doc.deleted = true;
  };

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      if (last) save(last);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const unsaved = !!last && last.rev !== last.savedRev;
  // 完成形の図の、まだ保存していない変更があるときは、ページを閉じる前に確かめる（作業中の図は自動で保存している）
  const warn = unsaved && !!last?.d.finished;
  useEffect(() => {
    if (!warn) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [warn]);

  return { key: last?.key ?? 0, cur: last?.d ?? null, saved: !unsaved, error, open, edit, store, remove, retry: () => last && save(last) };
}

/** 読み込んだ図の定義（JSON）を、足りない項目を補って使える形にする。形式が違えば例外 */
export function parseDiagramFile(text: string): { title: string; spec: Diagram["spec"] } {
  const d = JSON.parse(text);
  if (!d || typeof d !== "object" || !Array.isArray(d.spec?.states)) throw new Error("計算ノートの図の定義ではありません");
  const states = d.spec.states.map((s: { label?: unknown; calcs?: unknown }) => ({
    ...s,
    label: String(s?.label ?? ""),
    calcs: Array.isArray(s?.calcs) ? s.calcs.map(String) : [],
  }));
  return {
    title: String(d.title || "読み込んだ図"),
    spec: { ...d.spec, states, qty: ["G", "H", "E"].includes(d.spec.qty) ? d.spec.qty : "G", std1M: d.spec.std1M !== false },
  };
}
