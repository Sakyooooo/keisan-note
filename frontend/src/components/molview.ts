// 計算の最終構造を 2D に投影して、球棒モデルとして SVG に描くための計算。
import { isMetal, limits, METALS } from "./geom";
export type Atom = [string, number, number, number];
export type View = { rx?: number; ry?: number; rz?: number; m?: number[] };
export type Mat = number[]; // 3×3（行優先）

export const IDENT: Mat = [1, 0, 0, 0, 1, 0, 0, 0, 1];
export function mul(a: Mat, b: Mat): Mat {
  const o = new Array(9).fill(0);
  for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) for (let k = 0; k < 3; k++) o[i * 3 + j] += a[i * 3 + k] * b[k * 3 + j];
  return o;
}
export function rotX(deg: number): Mat {
  const t = (deg * Math.PI) / 180, c = Math.cos(t), s = Math.sin(t);
  return [1, 0, 0, 0, c, -s, 0, s, c];
}
export function rotY(deg: number): Mat {
  const t = (deg * Math.PI) / 180, c = Math.cos(t), s = Math.sin(t);
  return [c, 0, s, 0, 1, 0, -s, 0, c];
}
export function rotZ(deg: number): Mat {
  const t = (deg * Math.PI) / 180, c = Math.cos(t), s = Math.sin(t);
  return [c, -s, 0, s, c, 0, 0, 0, 1];
}
/** view を回転行列にする（古い定義の rx/ry/rz も読む）。 */
export function viewMat(v?: View): Mat {
  if (!v) return IDENT;
  if (v.m && v.m.length === 9) return v.m;
  return mul(rotZ(v.rz || 0), mul(rotY(v.ry || 0), rotX(v.rx || 0)));
}
/** 画面上のドラッグ（px）で回す。横ドラッグ＝縦軸まわり、縦ドラッグ＝横軸まわり。 */
export function dragRotate(m: Mat, dx: number, dy: number): Mat {
  const r = mul(rotX(dy * 0.6), rotY(-dx * 0.6));
  return mul(r, m).map((x) => Math.round(x * 1e5) / 1e5);
}

const COLOR: Record<string, string> = {
  H: "#E8E8E8", C: "#555555", N: "#3B5BDB", O: "#E03131", F: "#5FB83A", Cl: "#2F9E44", Br: "#A5442A", I: "#7048A8",
  P: "#F08C00", S: "#E8B400", B: "#F59F9F", Si: "#C8A060",
};
export function atomColor(el: string) {
  return COLOR[el] || (METALS.has(el) ? "#1C7ED6" : "#AE3EC9");
}
export { isMetal };
export function atomRadius(el: string) {
  if (el === "H") return 0.2;
  if (METALS.has(el)) return 0.48;
  return el === "C" ? 0.28 : 0.32;
}

// 3×3 対称行列の固有ベクトル（ヤコビ法）
function eig3(a: number[][]): { vals: number[]; vecs: number[][] } {
  const m = a.map((r) => r.slice());
  const v = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  for (let it = 0; it < 50; it++) {
    let p = 0, q = 1;
    for (const [i, j] of [[0, 1], [0, 2], [1, 2]]) if (Math.abs(m[i][j]) > Math.abs(m[p][q])) { p = i; q = j; }
    if (Math.abs(m[p][q]) < 1e-12) break;
    const th = 0.5 * Math.atan2(2 * m[p][q], m[q][q] - m[p][p]);
    const c = Math.cos(th), s = Math.sin(th);
    for (let k = 0; k < 3; k++) {
      const mkp = m[k][p], mkq = m[k][q];
      m[k][p] = c * mkp - s * mkq; m[k][q] = s * mkp + c * mkq;
    }
    for (let k = 0; k < 3; k++) {
      const mpk = m[p][k], mqk = m[q][k];
      m[p][k] = c * mpk - s * mqk; m[q][k] = s * mpk + c * mqk;
    }
    for (let k = 0; k < 3; k++) {
      const vkp = v[k][p], vkq = v[k][q];
      v[k][p] = c * vkp - s * vkq; v[k][q] = s * vkp + c * vkq;
    }
  }
  const vals = [m[0][0], m[1][1], m[2][2]];
  const vecs = [0, 1, 2].map((j) => [v[0][j], v[1][j], v[2][j]]);
  return { vals, vecs };
}

const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: number[], b: number[]) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

export type Projected = {
  pts: { el: string; x: number; y: number; z: number; i: number }[];
  /** [i, j, 弱い接触か]。弱い接触（金属の近くにあるが配位していない）は点線で描く */
  bonds: [number, number, boolean][];
  minX: number; maxX: number; minY: number; maxY: number;
};

/** 画面座標への変換（重心を原点に、広がりの大きい 2 方向を画面に向け、view の回転を足す）。
 *  返す関数は Å の座標を画面座標（x 右・y 下・z 奥。右手系）にする。 */
export function frame(atoms: Atom[], view: View = {}): (p: number[]) => [number, number, number] {
  const n = atoms.length || 1;
  const cen = [0, 0, 0];
  for (const a of atoms) { cen[0] += a[1] / n; cen[1] += a[2] / n; cen[2] += a[3] / n; }
  const P = atoms.map((a) => [a[1] - cen[0], a[2] - cen[1], a[3] - cen[2]]);
  // 主軸（H を除いた重原子で）
  const heavy = P.filter((_, i) => atoms[i][0] !== "H");
  const src = heavy.length >= 3 ? heavy : P;
  const cov = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (const p of src) for (let a = 0; a < 3; a++) for (let b = 0; b < 3; b++) cov[a][b] += p[a] * p[b];
  const { vals, vecs } = eig3(cov);
  const order = [0, 1, 2].sort((a, b) => vals[b] - vals[a]);
  const ax = order.map((k) => vecs[k]);
  // 向きを決める（三次モーメントが正になる向き）→ 毎回同じ向きで描ける
  for (const k of [0, 1]) {
    const m3 = src.reduce((s, p) => s + dot(p, ax[k]) ** 3, 0);
    if (m3 < 0) ax[k] = ax[k].map((x) => -x);
  }
  ax[2] = cross(ax[0], ax[1]);
  const R = viewMat(view);
  return (q: number[]) => {
    const p = [q[0] - cen[0], q[1] - cen[1], q[2] - cen[2]];
    const u = [dot(p, ax[0]), -dot(p, ax[1]), -dot(p, ax[2])]; // 画面座標（x 右・y 下・z 奥。右手系のまま）
    return [
      R[0] * u[0] + R[1] * u[1] + R[2] * u[2],
      R[3] * u[0] + R[4] * u[1] + R[5] * u[2],
      R[6] * u[0] + R[7] * u[1] + R[8] * u[2],
    ];
  };
}

/** 結合（共有結合半径の和 × 1.2 以内。金属まわりは geom.ts の limits）。[i, j, 弱い接触か] */
export function bondsOf(atoms: Atom[]): [number, number, boolean][] {
  const n = atoms.length;
  const bonds: [number, number, boolean][] = [];
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const ei = atoms[i][0], ej = atoms[j][0];
      if (ei === "H" && ej === "H") continue;
      const { bond, contact } = limits(ei, ej);
      const dx = atoms[i][1] - atoms[j][1], dy = atoms[i][2] - atoms[j][2], dz = atoms[i][3] - atoms[j][3];
      const d2 = dx * dx + dy * dy + dz * dz;
      if (d2 < contact * contact && d2 > 0.16) bonds.push([i, j, d2 >= bond * bond]);
    }
  }
  return bonds;
}

/** 炭素にだけついた H（隠す H）の番号。N–H・O–H・金属ヒドリドは残す */
export function hiddenH(atoms: Atom[], bonds: [number, number, boolean][]): Set<number> {
  const hide = new Set<number>();
  const nb: number[][] = atoms.map(() => []);
  for (const [i, j, weak] of bonds) if (!weak) { nb[i].push(j); nb[j].push(i); }
  atoms.forEach((a, i) => { if (a[0] === "H" && nb[i].length > 0 && nb[i].every((j) => atoms[j][0] === "C")) hide.add(i); });
  return hide;
}

/** 広がりの大きい 2 方向を画面に向け（いちばん平らに見える向き）、view の回転を足して投影する。 */
export function project(atoms: Atom[], view: View = {}, showH = false, xf?: (p: number[]) => [number, number, number]): Projected {
  const bonds = bondsOf(atoms);
  const hide = showH ? new Set<number>() : hiddenH(atoms, bonds);
  // xf を渡すと、主軸に合わせずにその変換で画面座標にする
  const toScreen = xf || frame(atoms, view);
  const pts: Projected["pts"] = [];
  atoms.forEach((a, i) => {
    if (hide.has(i)) return;
    const [x, y, z] = toScreen([a[1], a[2], a[3]]);
    pts.push({ el: a[0], x, y, z, i });
  });
  const idx = new Map(pts.map((p, k) => [p.i, k]));
  const vb = bonds.filter(([i, j]) => idx.has(i) && idx.has(j)).map(([i, j, w]) => [idx.get(i)!, idx.get(j)!, w] as [number, number, boolean]);
  const pad = (p: { el: string }) => atomRadius(p.el);
  return {
    pts, bonds: vb,
    minX: Math.min(...pts.map((p) => p.x - pad(p))), maxX: Math.max(...pts.map((p) => p.x + pad(p))),
    minY: Math.min(...pts.map((p) => p.y - pad(p))), maxY: Math.max(...pts.map((p) => p.y + pad(p))),
  };
}
