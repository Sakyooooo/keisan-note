// 計算の最終構造を 2D に投影して、球棒モデルとして SVG に描くための計算。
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

const RCOV: Record<string, number> = {
  H: 0.31, B: 0.84, C: 0.76, N: 0.71, O: 0.66, F: 0.57, Si: 1.11, P: 1.07, S: 1.05, Cl: 1.02, Br: 1.2, I: 1.39,
  Li: 1.28, Na: 1.66, K: 2.03, Mg: 1.41, Al: 1.21, Sn: 1.39, Se: 1.2,
  Ti: 1.6, V: 1.53, Cr: 1.39, Mn: 1.39, Fe: 1.32, Co: 1.26, Ni: 1.24, Cu: 1.32, Zn: 1.22,
  Zr: 1.75, Nb: 1.64, Mo: 1.54, Ru: 1.46, Rh: 1.42, Pd: 1.39, Ag: 1.45,
  Hf: 1.75, Ta: 1.7, W: 1.62, Re: 1.51, Os: 1.44, Ir: 1.41, Pt: 1.36, Au: 1.36,
};
const METALS = new Set(["Li", "Na", "K", "Mg", "Al", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Zr", "Nb", "Mo", "Ru", "Rh", "Pd", "Ag", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Sn"]);
const COLOR: Record<string, string> = {
  H: "#E8E8E8", C: "#555555", N: "#3B5BDB", O: "#E03131", F: "#5FB83A", Cl: "#2F9E44", Br: "#A5442A", I: "#7048A8",
  P: "#F08C00", S: "#E8B400", B: "#F59F9F", Si: "#C8A060",
};
export function atomColor(el: string) {
  return COLOR[el] || (METALS.has(el) ? "#1C7ED6" : "#AE3EC9");
}
export function atomRadius(el: string) {
  if (el === "H") return 0.2;
  if (METALS.has(el)) return 0.48;
  return el === "C" ? 0.28 : 0.32;
}
export const isMetal = (el: string) => METALS.has(el);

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
  bonds: [number, number][];
  minX: number; maxX: number; minY: number; maxY: number;
};

/** 広がりの大きい 2 方向を画面に向け（いちばん平らに見える向き）、view の回転を足して投影する。 */
export function project(atoms: Atom[], view: View = {}, showH = false): Projected {
  const n = atoms.length;
  const cen = [0, 0, 0];
  for (const a of atoms) { cen[0] += a[1] / n; cen[1] += a[2] / n; cen[2] += a[3] / n; }
  const P = atoms.map((a) => [a[1] - cen[0], a[2] - cen[1], a[3] - cen[2]]);

  // 結合（共有結合半径の和 × 1.2 以内）
  const bonds: [number, number][] = [];
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const ei = atoms[i][0], ej = atoms[j][0];
      if (ei === "H" && ej === "H") continue;
      const lim = ((RCOV[ei] ?? 1.5) + (RCOV[ej] ?? 1.5)) * (isMetal(ei) || isMetal(ej) ? 1.25 : 1.2);
      const dx = P[i][0] - P[j][0], dy = P[i][1] - P[j][1], dz = P[i][2] - P[j][2];
      const d2 = dx * dx + dy * dy + dz * dz;
      if (d2 < lim * lim && d2 > 0.16) bonds.push([i, j]);
    }
  }
  // 炭素にだけついた H は隠す（N–H・O–H・金属ヒドリドは残す）
  const hide = new Set<number>();
  if (!showH) {
    const nb: number[][] = atoms.map(() => []);
    for (const [i, j] of bonds) { nb[i].push(j); nb[j].push(i); }
    atoms.forEach((a, i) => { if (a[0] === "H" && nb[i].length > 0 && nb[i].every((j) => atoms[j][0] === "C")) hide.add(i); });
  }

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
  const pts: Projected["pts"] = [];
  P.forEach((p, i) => {
    if (hide.has(i)) return;
    const u = [dot(p, ax[0]), -dot(p, ax[1]), -dot(p, ax[2])]; // 画面座標（x 右・y 下・z 奥。右手系のまま）
    const x = R[0] * u[0] + R[1] * u[1] + R[2] * u[2];
    const y = R[3] * u[0] + R[4] * u[1] + R[5] * u[2];
    const z = R[6] * u[0] + R[7] * u[1] + R[8] * u[2];
    pts.push({ el: atoms[i][0], x, y, z, i });
  });
  const idx = new Map(pts.map((p, k) => [p.i, k]));
  const vb = bonds.filter(([i, j]) => idx.has(i) && idx.has(j)).map(([i, j]) => [idx.get(i)!, idx.get(j)!] as [number, number]);
  const pad = (p: { el: string }) => atomRadius(p.el);
  return {
    pts, bonds: vb,
    minX: Math.min(...pts.map((p) => p.x - pad(p))), maxX: Math.max(...pts.map((p) => p.x + pad(p))),
    minY: Math.min(...pts.map((p) => p.y - pad(p))), maxY: Math.max(...pts.map((p) => p.y + pad(p))),
  };
}
