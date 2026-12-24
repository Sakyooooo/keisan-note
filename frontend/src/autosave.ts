import { useEffect, useRef, useState } from "react";

/**
 * 文字の入力欄の自動保存。打つのを止めて少したったとき、欄から離れたとき、画面を離れるとき（flush）に、変わっていれば保存する。
 * 保存しているあいだに打った分は、続けてもう一度保存する。
 */
export function useAutoSave(initial: string, save: (text: string) => Promise<unknown>, delay = 1000) {
  const [value, show] = useState(initial);
  const [state, setState] = useState<{ saved: boolean; error: string | null }>({ saved: false, error: null });
  const ref = useRef({ value: initial, stored: initial, busy: false, timer: 0, live: true, save });
  ref.current.save = save;

  const flush = async () => {
    const r = ref.current;
    window.clearTimeout(r.timer);
    if (r.busy) return; // いまの保存が終わったところで続きを見る
    r.busy = true;
    try {
      while (r.value !== r.stored) {
        const text = r.value;
        await r.save(text);
        r.stored = text;
        if (r.live) {
          setState({ saved: true, error: null });
          window.setTimeout(() => r.live && setState((s) => ({ ...s, saved: false })), 1500);
        }
      }
    } catch (e) {
      if (r.live) setState({ saved: false, error: String((e as Error)?.message || e) });
    } finally {
      r.busy = false;
    }
  };
  const setValue = (text: string) => {
    const r = ref.current;
    r.value = text;
    show(text);
    window.clearTimeout(r.timer);
    r.timer = window.setTimeout(flush, delay);
  };
  /** 読み込みが終わったあとの値を入れる（保存済みとして扱う） */
  const load = (text: string) => {
    ref.current.value = ref.current.stored = text;
    show(text);
  };
  useEffect(() => {
    const r = ref.current;
    r.live = true;
    return () => {
      r.live = false;
      flush();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return { value, setValue, flush, load, state };
}
