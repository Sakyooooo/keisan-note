/** 結合の判定と、距離・角度・二面角の計算（詳細ページの結合長一覧・3D 表示の測定・エネルギー図の構造で共通）。 */

export const RCOV: Record<string, number> = {
  H: 0.31, B: 0.84, C: 0.76, N: 0.71, O: 0.66, F: 0.57, Si: 1.11, P: 1.07, S: 1.05, Cl: 1.02, Br: 1.2, I: 1.39,
  Li: 1.28, Na: 1.66, K: 2.03, Mg: 1.41, Al: 1.21, Sn: 1.39, Se: 1.2,
  Ti: 1.6, V: 1.53, Cr: 1.39, Mn: 1.39, Fe: 1.32, Co: 1.26, Ni: 1.24, Cu: 1.32, Zn: 1.22,
  Zr: 1.75, Nb: 1.64, Mo: 1.54, Ru: 1.46, Rh: 1.42, Pd: 1.39, Ag: 1.45,
  Hf: 1.75, Ta: 1.7, W: 1.62, Re: 1.51, Os: 1.44, Ir: 1.41, Pt: 1.36, Au: 1.36,
  He: 0.28, Be: 0.96, Ne: 0.58, Ar: 1.06, Ca: 1.76, Sc: 1.7, Ga: 1.22, Ge: 1.2, As: 1.19, Kr: 1.16, Rb: 2.2, Sr: 1.95,
  Y: 1.9, Tc: 1.47, Cd: 1.44, In: 1.42, Sb: 1.39, Te: 1.38, Xe: 1.4, Cs: 2.44, Ba: 2.15, La: 2.07, Ce: 2.04, Pr: 2.03,
  Nd: 2.01, Pm: 1.99, Sm: 1.98, Eu: 1.98, Gd: 1.96, Tb: 1.94, Dy: 1.92, Ho: 1.92, Er: 1.89, Tm: 1.9, Yb: 1.87,
  Lu: 1.87, Hg: 1.32, Tl: 1.45, Pb: 1.46, Bi: 1.48, Th: 2.06, U: 1.96,
};
export const METALS = new Set(["Li", "Na", "K", "Mg", "Al", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Zr", "Nb", "Mo", "Ru", "Rh", "Pd", "Ag", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Sn",
  "Be", "Ca", "Sc", "Ga", "Rb", "Sr", "Y", "Tc", "Cd", "In", "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu",
  "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hg", "Tl", "Pb", "Bi", "Th", "U",
]);
export const isMetal = (el: string) => METALS.has(el);

/**
 * 2 原子の間の上限（Å）。bond より短ければ結合、金属を含む組で contact までは「弱い接触」。
 * 金属–C は共有結合半径の和の 1.15 倍（W–C 2.74 Å）までを結合、1.3 倍（3.09 Å）までを弱い接触とする。
 * 配位した W–C（アルキン）は 2.0〜2.3 Å、外れて近くに残っているだけのものは 2.8〜3.0 Å くらいになる。
 */
export function limits(ei: string, ej: string): { bond: number; contact: number } {
  const s = (RCOV[ei] ?? 1.5) + (RCOV[ej] ?? 1.5);
  if (isMetal(ei) || isMetal(ej)) return { bond: s * 1.15, contact: s * 1.3 };
  return { bond: s * 1.2, contact: s * 1.2 };
}

export type P3 = { el: string; x: number; y: number; z: number };
export type Bond = { i: number; j: number; d: number; weak: boolean };

/** 結合（weak=false）と金属まわりの弱い接触（weak=true）の一覧。Bq は除く。 */
export function findBonds(atoms: P3[]): Bond[] {
  const out: Bond[] = [];
  for (let i = 0; i < atoms.length; i++) {
    const a = atoms[i];
    if (a.el === "Bq") continue;
    for (let j = i + 1; j < atoms.length; j++) {
      const b = atoms[j];
      if (b.el === "Bq" || (a.el === "H" && b.el === "H")) continue;
      const dx = a.x - b.x, dy = a.y - b.y, dz = a.z - b.z;
      const d2 = dx * dx + dy * dy + dz * dz;
      if (d2 < 0.16) continue;
      const { bond, contact } = limits(a.el, b.el);
      if (d2 < contact * contact) {
        const d = Math.sqrt(d2);
        out.push({ i, j, d, weak: d >= bond });
      }
    }
  }
  return out;
}

const sub = (a: P3, b: P3) => [a.x - b.x, a.y - b.y, a.z - b.z];
const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: number[], b: number[]) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: number[]) => Math.sqrt(dot(a, a));

export const dist = (a: P3, b: P3) => norm(sub(a, b));
/** a–b–c の角度（度） */
export function angle(a: P3, b: P3, c: P3) {
  const u = sub(a, b), v = sub(c, b);
  return (Math.acos(Math.max(-1, Math.min(1, dot(u, v) / (norm(u) * norm(v))))) * 180) / Math.PI;
}
/** a–b–c–d の二面角（度、−180〜180） */
export function dihedral(a: P3, b: P3, c: P3, d: P3) {
  const b0 = sub(a, b), b1 = sub(c, b), b2 = sub(d, c);
  const n1 = norm(b1);
  const u = b1.map((x) => x / n1);
  const v = b0.map((x, k) => x - dot(b0, u) * u[k]);
  const w = b2.map((x, k) => x - dot(b2, u) * u[k]);
  return (Math.atan2(dot(cross(u, v), w), dot(v, w)) * 180) / Math.PI;
}

/** Gaussian の原子番号（1 始まり）つきの名前。例：W77 */
export const atomName = (atoms: P3[], i: number) => `${atoms[i].el}${i + 1}`;
