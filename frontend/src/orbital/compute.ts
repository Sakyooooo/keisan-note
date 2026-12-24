// .fchk から軌道の cube を作る（画面側）。読むのは fchk の先頭と、軌道 1 本分の係数だけ。
import { api } from "../api";
import { Fchk, moName, readFchk, readMo } from "./fchk";

/** 索引の中の .fchk。mtime は、計算し直して入れ替えたファイルを前のものと取り違えないために使う */
export type FchkRef = { file_id: number; size: number; mtime?: number; name: string };
export const fchkKey = (f: FchkRef) => `${f.file_id}:${f.size}:${f.mtime ?? ""}`;

const heads = new Map<string, Promise<Fchk>>();

export function loadFchk(f: FchkRef): Promise<Fchk> {
  const key = fchkKey(f);
  let p = heads.get(key);
  if (!p) {
    p = readFchk((s, e) => api.rawRange(f.file_id, s, e), f.size);
    p.catch(() => heads.delete(key));
    heads.set(key, p);
  }
  return p;
}

let worker: Worker | null = null;
let seq = 0;
const waiting = new Map<number, { res: (s: string) => void; rej: (e: Error) => void; prog?: (p: number) => void }>();

function getWorker() {
  if (!worker) {
    worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (ev) => {
      const m = ev.data;
      const w = waiting.get(m.id);
      if (!w) return;
      if (m.type === "progress") return w.prog?.(m.p);
      waiting.delete(m.id);
      if (m.type === "done") w.res(m.cube);
      else w.rej(new Error(m.error));
    };
  }
  return worker;
}

/** 軌道の cube（文字列）を作る。spin・k は α/β と軌道の番号（1 から）。 */
export async function orbitalCube(ref: FchkRef, spin: "alpha" | "beta", k: number, title: string,
  onProgress?: (phase: string, p: number) => void, maxN = 80): Promise<string> {
  // 進み具合（全体を 0〜1 で）：fchk の先頭 0〜0.08、係数 0.08〜0.12、計算 0.12〜0.97、残りは表示の準備
  onProgress?.("fchk を読んでいます", 0.02);
  const f = await loadFchk(ref);
  if (f.unsupported) throw new Error(f.unsupported);
  onProgress?.("軌道の係数を読んでいます", 0.08);
  const C = await readMo(f, (s, e) => api.rawRange(ref.file_id, s, e), spin, k);
  onProgress?.(`${moName(f, spin, k)} を計算中`, 0.12);
  const id = ++seq;
  const mo = spin === "beta" ? f.nmo + k : k; // Gaussian の cube と同じ番号の付け方
  return new Promise<string>((res, rej) => {
    waiting.set(id, { res, rej, prog: (p) => onProgress?.(`${moName(f, spin, k)} を計算中`, 0.12 + 0.85 * p) });
    getWorker().postMessage({ id, f, C, maxN, title, mo });
  });
}
