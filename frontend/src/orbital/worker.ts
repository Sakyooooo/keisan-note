// 軌道の値を格子の上で計算するワーカー（画面を止めないため）。
import { evalOnGrid, Fchk, makeGrid, toCube } from "./fchk";

self.onmessage = (ev: MessageEvent) => {
  const { id, f, C, maxN, title, mo } = ev.data as { id: number; f: Fchk; C: Float64Array; maxN: number; title: string; mo: number };
  try {
    const g = makeGrid(f, maxN);
    let last = 0;
    const v = evalOnGrid(f, C, g, (p) => {
      const now = Date.now();
      if (now - last > 150) {
        last = now;
        (self as unknown as Worker).postMessage({ id, type: "progress", p });
      }
    });
    (self as unknown as Worker).postMessage({ id, type: "done", cube: toCube(f, g, v, title, mo) });
  } catch (e) {
    (self as unknown as Worker).postMessage({ id, type: "error", error: String((e as Error).message || e) });
  }
};
