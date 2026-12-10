// Gaussian .fchk から分子軌道を計算して cube（等値面のもと）を作る。
// 大きな fchk（数百 MB）でも、要る部分だけを読む：
//   ・先頭（基底関数・軌道エネルギーまで。MO 係数の手前で止める）
//   ・見たい軌道 1 本分の係数（1 行 5 個・1 個 16 文字の固定幅なので、位置を計算して直接読む）
// 計算はすべてこのパソコン（ブラウザ）の中で行い、どこにも送らない。

export type ReadRange = (start: number, end: number) => Promise<Uint8Array>;

export type Shell = { l: number; pure: boolean; sp: boolean; center: number[]; exps: number[]; coefs: number[]; spcoefs: number[] | null };

type Block = { start: number; n: number; lineLen: number };

export type Fchk = {
  title: string;
  Z: number[];
  coords: number[]; // bohr
  nbasis: number;
  nmo: number;
  na: number;
  nb: number;
  mult: number;
  shells: Shell[];
  eAlpha: number[];
  eBeta: number[] | null;
  alpha: Block;
  beta: Block | null;
  unsupported: string | null;
};

const latin1 = new TextDecoder("latin1");
const HEAD_RE = /^(.{40})\s+([IRCL])\s+(N=\s*(\d+)|(\S+))\s*$/;

function parseHeader(text: string): Map<string, { type: string; n?: number; v?: string; at: number }> {
  // 項目名と、その中身が始まる行番号の一覧
  const out = new Map<string, { type: string; n?: number; v?: string; at: number }>();
  const lines = text.split("\n");
  for (let i = 2; i < lines.length; i++) {
    const m = HEAD_RE.exec(lines[i].replace(/\r$/, ""));
    if (!m) continue;
    const name = m[1].trim();
    if (m[4] !== undefined) out.set(name, { type: m[2], n: Number(m[4]), at: i + 1 });
    else out.set(name, { type: m[2], v: m[5], at: i });
  }
  return out;
}

function arr(lines: string[], ent: { n?: number; at: number } | undefined): number[] | null {
  if (!ent || ent.n === undefined) return null;
  const out: number[] = [];
  for (let i = ent.at; out.length < ent.n && i < lines.length; i++) {
    for (const t of lines[i].trim().split(/\s+/)) if (t) out.push(Number(t.replace(/D/i, "E")));
  }
  return out.length >= ent.n ? out.slice(0, ent.n) : null;
}

function findBytes(hay: Uint8Array, needle: string, from = 0): number {
  const n = new TextEncoder().encode(needle);
  outer: for (let i = from; i <= hay.length - n.length; i++) {
    for (let j = 0; j < n.length; j++) if (hay[i + j] !== n[j]) continue outer;
    return i;
  }
  return -1;
}

function concat(a: Uint8Array, b: Uint8Array) {
  const o = new Uint8Array(a.length + b.length);
  o.set(a);
  o.set(b, a.length);
  return o;
}

/** 係数の並び（N 個）の場所。start は 1 個目の値の位置、lineLen は改行までを含む 1 行の長さ。 */
async function blockAt(read: ReadRange, headerPos: number, size: number): Promise<{ block: Block; name: string }> {
  const buf = await read(headerPos, Math.min(size, headerPos + 400));
  const s = latin1.decode(buf);
  const nl = s.indexOf("\n");
  const head = s.slice(0, nl).replace(/\r$/, "");
  const m = HEAD_RE.exec(head);
  if (!m || m[4] === undefined) throw new Error("fchk の形式を読めません：" + head);
  const start = headerPos + nl + 1;
  const first = s.slice(nl + 1);
  const nl2 = first.indexOf("\n");
  return { block: { start, n: Number(m[4]), lineLen: nl2 + 1 }, name: m[1].trim() };
}

function blockEnd(b: Block) {
  const full = Math.floor(b.n / 5);
  const rest = b.n % 5;
  const eol = b.lineLen - 80;
  return b.start + full * b.lineLen + (rest ? rest * 16 + eol : 0);
}

export async function readFchk(read: ReadRange, size: number): Promise<Fchk> {
  // 先頭から「Alpha MO coefficients」の行までを読む
  const CH = 4 * 1024 * 1024;
  let buf: Uint8Array = new Uint8Array(0);
  let pos = 0;
  let hit = -1;
  while (pos < size) {
    const part = await read(pos, Math.min(size, pos + CH));
    buf = concat(buf, part);
    pos += part.length;
    hit = findBytes(buf, "Alpha MO coefficients", Math.max(0, buf.length - part.length - 64));
    if (hit >= 0) break;
    if (part.length === 0) break;
  }
  if (hit < 0) throw new Error("この fchk には MO 係数がありません");
  const lineStart = buf.lastIndexOf(10, hit) + 1;
  const text = latin1.decode(buf.subarray(0, lineStart));
  const lines = text.split("\n");
  const H = parseHeader(text);
  const num = (k: string) => {
    const e = H.get(k);
    return e && e.v !== undefined ? Number(e.v) : null;
  };
  const get = (k: string) => arr(lines, H.get(k));

  const Z = get("Atomic numbers") || [];
  const coords = get("Current cartesian coordinates") || [];
  const nbasis = num("Number of basis functions") || 0;
  const na = num("Number of alpha electrons") || 0;
  const nb = num("Number of beta electrons") || 0;
  const mult = num("Multiplicity") || 1;
  const types = get("Shell types") || [];
  const nprim = get("Number of primitives per shell") || [];
  const s2a = get("Shell to atom map") || [];
  const exps = get("Primitive exponents") || [];
  const cc = get("Contraction coefficients") || [];
  const spc = get("P(S=P) Contraction coefficients");
  const shellXyz = get("Coordinates of each shell");
  const eAlpha = get("Alpha Orbital Energies") || [];
  const eBeta = get("Beta Orbital Energies");

  let unsupported: string | null = null;
  const shells: Shell[] = [];
  let ip = 0;
  types.forEach((t, k) => {
    const n = nprim[k];
    const l = t === -1 ? 1 : Math.abs(t);
    if (l > 4 || (t > 1 && l > 3)) unsupported = `この基底（${t > 0 ? "直交座標の" : ""}${"spdfghi"[l]} 関数）にはまだ対応していません`;
    const a = s2a[k] - 1;
    const center = shellXyz ? shellXyz.slice(3 * k, 3 * k + 3) : coords.slice(3 * a, 3 * a + 3);
    shells.push({
      l,
      pure: t < -1,
      sp: t === -1,
      center,
      exps: exps.slice(ip, ip + n),
      coefs: cc.slice(ip, ip + n),
      spcoefs: t === -1 && spc ? spc.slice(ip, ip + n) : null,
    });
    ip += n;
  });

  const { block: alpha } = await blockAt(read, lineStart, size);
  let beta: Block | null = null;
  const after = blockEnd(alpha);
  if (after < size) {
    try {
      const nb2 = await blockAt(read, after, size);
      if (nb2.name === "Beta MO coefficients") beta = nb2.block;
    } catch {
      /* β がない（閉殻・ROHF） */
    }
  }
  return {
    title: lines[0]?.trim() || "",
    Z,
    coords,
    nbasis,
    nmo: nbasis ? Math.floor(alpha.n / nbasis) : 0,
    na,
    nb,
    mult,
    shells,
    eAlpha,
    eBeta,
    alpha,
    beta,
    unsupported,
  };
}

/** k 番目（1 から）の軌道の係数（nbasis 個）。 */
export async function readMo(f: Fchk, read: ReadRange, spin: "alpha" | "beta", k: number): Promise<Float64Array> {
  const b = spin === "beta" ? f.beta : f.alpha;
  if (!b) throw new Error("β 軌道がありません");
  if (k < 1 || k > f.nmo) throw new Error(`軌道の番号は 1〜${f.nmo} です`);
  const i0 = (k - 1) * f.nbasis;
  const l0 = Math.floor(i0 / 5);
  const l1 = Math.floor((i0 + f.nbasis - 1) / 5);
  const buf = await read(b.start + l0 * b.lineLen, Math.min(blockEnd(b), b.start + (l1 + 1) * b.lineLen));
  const s = latin1.decode(buf);
  const out = new Float64Array(f.nbasis);
  for (let j = 0; j < f.nbasis; j++) {
    const i = i0 + j;
    const li = Math.floor(i / 5) - l0;
    const c = i % 5;
    const off = li * b.lineLen + c * 16;
    out[j] = Number(s.slice(off, off + 16).replace(/D/i, "E"));
  }
  return out;
}

// ---------- 基底関数の値 ----------

function fact(n: number): number {
  let r = 1;
  for (let i = 2; i <= n; i++) r *= i;
  return r;
}
function dfact(n: number): number {
  let r = 1;
  for (let i = n; i > 1; i -= 2) r *= i;
  return r;
}
function gammaHalf(l: number): number {
  // Γ(l + 3/2)
  return (Math.sqrt(Math.PI) * dfact(2 * l + 1)) / 2 ** (l + 1);
}

// 実球面調和関数（Condon–Shortley 位相なし）× r^l を x,y,z の多項式で書く。並びは Gaussian と同じ：0, +1, −1, +2, −2, …
function binom(n: number, k: number) {
  return fact(n) / (fact(k) * fact(n - k));
}
type Term = { c: number; a: number; b: number; g: number }; // c · x^a y^b z^g

// P_l^m(x) = (1-x²)^(m/2) d^m/dx^m P_l(x)（位相なし）。d^m P_l の多項式係数を直接作る
function legendreDeriv(l: number, m: number): { c: number; p: number }[] {
  // P_l(x) = 1/2^l Σ_k (-1)^k C(l,k) C(2l-2k, l) x^(l-2k)
  const out: { c: number; p: number }[] = [];
  for (let k = 0; 2 * k <= l; k++) {
    const p = l - 2 * k;
    if (p < m) continue;
    const c = ((-1) ** k * binom(l, k) * binom(2 * l - 2 * k, l)) / 2 ** l;
    out.push({ c: (c * fact(p)) / fact(p - m), p: p - m });
  }
  return out;
}

export function solidHarmonic2(l: number, m: number): Term[] {
  const am = Math.abs(m);
  const N = Math.sqrt(((2 * l + 1) / (4 * Math.PI)) * (fact(l - am) / fact(l + am))) * (m === 0 ? 1 : Math.SQRT2);
  const terms = new Map<string, Term>();
  const add = (c: number, a: number, b: number, g: number) => {
    const k = `${a},${b},${g}`;
    const t = terms.get(k);
    if (t) t.c += c;
    else terms.set(k, { c, a, b, g });
  };
  // r^l P_l^m(cosθ) {cos,sin}(mφ) = [d^m P_l](z/r) · r^(l-m) · Re/Im (x+iy)^m
  // [d^m P_l](z/r) r^(l-m) = Σ c z^p r^(l-m-p)、l-m-p は偶数
  const xy: { c: number; a: number; b: number }[] = [];
  if (am === 0) xy.push({ c: 1, a: 0, b: 0 });
  else
    for (let p = 0; p <= am; p++) {
      const ip = am - p;
      const re = ip % 4 === 0 ? 1 : ip % 4 === 2 ? -1 : 0;
      const im = ip % 4 === 1 ? 1 : ip % 4 === 3 ? -1 : 0;
      const v = m > 0 ? re : im;
      if (v) xy.push({ c: binom(am, p) * v, a: p, b: ip });
    }
  for (const D of legendreDeriv(l, am)) {
    const k2 = (l - am - D.p) / 2; // r^(2·k2)
    for (let i = 0; i <= k2; i++)
      for (let j = 0; i + j <= k2; j++) {
        const kz = k2 - i - j;
        const mc = fact(k2) / (fact(i) * fact(j) * fact(kz));
        for (const X of xy) add(N * D.c * mc * X.c, X.a + 2 * i, X.b + 2 * j, D.p + 2 * kz);
      }
  }
  return [...terms.values()].filter((t) => Math.abs(t.c) > 1e-14);
}

const CART: Record<number, [number, number, number][]> = {
  0: [[0, 0, 0]],
  1: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
  2: [[2, 0, 0], [0, 2, 0], [0, 0, 2], [1, 1, 0], [1, 0, 1], [0, 1, 1]],
  3: [[3, 0, 0], [0, 3, 0], [0, 0, 3], [1, 2, 0], [2, 1, 0], [2, 0, 1], [1, 0, 2], [0, 1, 2], [0, 2, 1], [1, 1, 1]],
};

/** 殻の中の関数（Gaussian の並び）を、多項式（r^l を含む）の一覧にする。 */
function shellFunctions(l: number, pure: boolean): Term[][] {
  if (l === 0) return [[{ c: Math.sqrt(1 / (4 * Math.PI)), a: 0, b: 0, g: 0 }]];
  if (l === 1) {
    const c = Math.sqrt(3 / (4 * Math.PI));
    return [[{ c, a: 1, b: 0, g: 0 }], [{ c, a: 0, b: 1, g: 0 }], [{ c, a: 0, b: 0, g: 1 }]];
  }
  if (pure) {
    const ms = [0];
    for (let m = 1; m <= l; m++) ms.push(m, -m);
    return ms.map((m) => solidHarmonic2(l, m));
  }
  // 直交座標の関数：それぞれを単独で規格化（x^a y^b z^c）。半径部分は r^l 規格化なので、角度部分で補正する
  return CART[l].map(([a, b, g]) => {
    // ∫ (x^a y^b z^g)^2 dΩ / ... ：r^l 規格化の半径関数と組み合わせたときに全体が 1 になる係数
    const ang = (4 * Math.PI * dfact(2 * a - 1) * dfact(2 * b - 1) * dfact(2 * g - 1)) / dfact(2 * l + 1);
    return [{ c: 1 / Math.sqrt(ang), a, b, g }];
  });
}

type Prep = { cx: number; cy: number; cz: number; a: Float64Array; w: Float64Array; poly: Term[]; rcut2: number }[];

/** 軌道係数を殻ごとにまとめて、点ごとの計算を軽くする。 */
function prepare(f: Fchk, C: Float64Array, thresh = 1e-7): Prep {
  const out: Prep = [];
  let ib = 0;
  for (const sh of f.shells) {
    const parts: { l: number; pure: boolean; coefs: number[] }[] = sh.sp
      ? [{ l: 0, pure: false, coefs: sh.coefs }, { l: 1, pure: false, coefs: sh.spcoefs || sh.coefs }]
      : [{ l: sh.l, pure: sh.pure, coefs: sh.coefs }];
    for (const p of parts) {
      const fns = shellFunctions(p.l, p.pure);
      // 縮約の規格化
      let nrm = 0;
      for (let i = 0; i < sh.exps.length; i++)
        for (let j = 0; j < sh.exps.length; j++)
          nrm += p.coefs[i] * p.coefs[j] * ((2 * Math.sqrt(sh.exps[i] * sh.exps[j])) / (sh.exps[i] + sh.exps[j])) ** (p.l + 1.5);
      const w = new Float64Array(sh.exps.length);
      for (let i = 0; i < sh.exps.length; i++) {
        const a = sh.exps[i];
        w[i] = (p.coefs[i] * Math.sqrt((2 * (2 * a) ** (p.l + 1.5)) / gammaHalf(p.l))) / Math.sqrt(nrm);
      }
      // 軌道係数をかけた多項式（この殻の全関数の和）
      const poly = new Map<string, Term>();
      let cmax = 0;
      fns.forEach((terms, k) => {
        const cf = C[ib + k];
        cmax = Math.max(cmax, Math.abs(cf));
        for (const t of terms) {
          const key = `${t.a},${t.b},${t.g}`;
          const o = poly.get(key);
          if (o) o.c += cf * t.c;
          else poly.set(key, { ...t, c: cf * t.c });
        }
      });
      ib += fns.length;
      if (cmax < 1e-10) continue;
      // この距離より遠くでは寄与が thresh 未満（大まかな見積もり）
      const amin = Math.min(...sh.exps);
      const wmax = Math.max(...Array.from(w, Math.abs)) * cmax * 3;
      let r2 = Math.max(0, Math.log(wmax / thresh) / amin);
      r2 = Math.max(r2, 1);
      // r^l の分だけ少し広げる
      r2 *= 1 + 0.15 * p.l;
      out.push({
        cx: sh.center[0], cy: sh.center[1], cz: sh.center[2],
        a: Float64Array.from(sh.exps), w, poly: [...poly.values()].filter((t) => Math.abs(t.c) > 1e-14), rcut2: r2,
      });
    }
  }
  if (ib !== f.nbasis) throw new Error(`基底関数の数が合いません（${ib} / ${f.nbasis}）`);
  return out;
}

export type Grid = { origin: number[]; n: number[]; step: number };

/** 分子を囲む格子（bohr）。margin は分子の外側の余白、maxN は一番長い辺の点の数。 */
export function makeGrid(f: Fchk, maxN = 80, margin = 7.0): Grid {
  const lo = [Infinity, Infinity, Infinity];
  const hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < f.coords.length / 3; i++)
    for (let d = 0; d < 3; d++) {
      lo[d] = Math.min(lo[d], f.coords[3 * i + d]);
      hi[d] = Math.max(hi[d], f.coords[3 * i + d]);
    }
  const len = lo.map((l, d) => hi[d] - l + 2 * margin);
  const step = Math.max(...len) / (maxN - 1);
  const n = len.map((x) => Math.max(2, Math.ceil(x / step) + 1));
  const origin = lo.map((l, d) => l - margin - ((n[d] - 1) * step - len[d]) / 2);
  return { origin, n, step };
}

/** 格子の各点で軌道の値を計算する（cube と同じ並び：x が一番外、z が一番内）。 */
export function evalOnGrid(f: Fchk, C: Float64Array, g: Grid, onProgress?: (x: number) => void): Float32Array {
  const [nx, ny, nz] = g.n;
  const out = new Float32Array(nx * ny * nz);
  const P = prepare(f, C);
  const zs = new Float64Array(nz);
  P.forEach((s, si) => {
    const rc = Math.sqrt(s.rcut2);
    const ix0 = Math.max(0, Math.floor((s.cx - rc - g.origin[0]) / g.step));
    const ix1 = Math.min(nx - 1, Math.ceil((s.cx + rc - g.origin[0]) / g.step));
    const iy0 = Math.max(0, Math.floor((s.cy - rc - g.origin[1]) / g.step));
    const iy1 = Math.min(ny - 1, Math.ceil((s.cy + rc - g.origin[1]) / g.step));
    const iz0 = Math.max(0, Math.floor((s.cz - rc - g.origin[2]) / g.step));
    const iz1 = Math.min(nz - 1, Math.ceil((s.cz + rc - g.origin[2]) / g.step));
    const np = s.a.length;
    const nt = s.poly.length;
    for (let iz = iz0; iz <= iz1; iz++) zs[iz] = g.origin[2] + iz * g.step - s.cz;
    for (let ix = ix0; ix <= ix1; ix++) {
      const x = g.origin[0] + ix * g.step - s.cx;
      const x2 = x * x;
      if (x2 > s.rcut2) continue;
      for (let iy = iy0; iy <= iy1; iy++) {
        const y = g.origin[1] + iy * g.step - s.cy;
        const xy2 = x2 + y * y;
        if (xy2 > s.rcut2) continue;
        const base = (ix * ny + iy) * nz;
        for (let iz = iz0; iz <= iz1; iz++) {
          const z = zs[iz];
          const r2 = xy2 + z * z;
          if (r2 > s.rcut2) continue;
          let rad = 0;
          for (let k = 0; k < np; k++) rad += s.w[k] * Math.exp(-s.a[k] * r2);
          let ang = 0;
          for (let t = 0; t < nt; t++) {
            const T = s.poly[t];
            ang += T.c * (T.a ? x ** T.a : 1) * (T.b ? y ** T.b : 1) * (T.g ? z ** T.g : 1);
          }
          out[base + iz] += rad * ang;
        }
      }
    }
    if (onProgress && si % 20 === 0) onProgress(si / P.length);
  });
  onProgress?.(1);
  return out;
}

/** 点の一覧で値を計算する（検証用）。pts は bohr。 */
export function evalAtPoints(f: Fchk, C: Float64Array, pts: number[][]): number[] {
  const P = prepare(f, C, 1e-12);
  return pts.map(([px, py, pz]) => {
    let v = 0;
    for (const s of P) {
      const x = px - s.cx, y = py - s.cy, z = pz - s.cz;
      const r2 = x * x + y * y + z * z;
      if (r2 > s.rcut2 * 4) continue;
      let rad = 0;
      for (let k = 0; k < s.a.length; k++) rad += s.w[k] * Math.exp(-s.a[k] * r2);
      let ang = 0;
      for (const T of s.poly) ang += T.c * x ** T.a * y ** T.b * z ** T.g;
      v += rad * ang;
    }
    return v;
  });
}

/** Gaussian の cube 形式の文字列にする（3Dmol.js でそのまま読める）。 */
export function toCube(f: Fchk, g: Grid, v: Float32Array, title: string, mo: number): string {
  const nat = f.Z.length;
  const fx = (x: number) => x.toFixed(6).padStart(12);
  const L: string[] = [title, ` MO=${mo}（計算ノートが .fchk から計算）`];
  L.push(`${String(-nat).padStart(5)}${fx(g.origin[0])}${fx(g.origin[1])}${fx(g.origin[2])}    1`);
  for (let d = 0; d < 3; d++) {
    const e = [0, 0, 0];
    e[d] = g.step;
    L.push(`${String(g.n[d]).padStart(5)}${fx(e[0])}${fx(e[1])}${fx(e[2])}`);
  }
  for (let i = 0; i < nat; i++)
    L.push(`${String(f.Z[i]).padStart(5)}${fx(f.Z[i])}${fx(f.coords[3 * i])}${fx(f.coords[3 * i + 1])}${fx(f.coords[3 * i + 2])}`);
  L.push(`    1 ${mo}`);
  const nz = g.n[2];
  const rows: string[] = [];
  for (let b = 0; b < v.length; b += nz) {
    for (let k = 0; k < nz; k += 6) {
      let s = "";
      for (let j = k; j < Math.min(k + 6, nz); j++) s += " " + v[b + j].toExponential(5).replace(/e([+-])(\d)$/, "E$10$2").replace("e", "E").padStart(12);
      rows.push(s);
    }
  }
  return L.join("\n") + "\n" + rows.join("\n") + "\n";
}

/** 軌道の名前（HOMO−1 など）。開殻では α・β・SOMO を分ける。 */
export function moName(f: Fchk, spin: "alpha" | "beta", k: number): string {
  const top = spin === "beta" ? f.nb : f.na;
  const open = !!f.beta || f.na !== f.nb;
  const pre = open ? (spin === "beta" ? "β " : "α ") : "";
  if (spin === "alpha" && f.na > f.nb && k > f.nb && k <= f.na) return f.na - f.nb === 1 ? "SOMO" : `SOMO${k - f.nb}`;
  const d = k - top;
  if (d <= 0) return `${pre}HOMO${d ? "−" + -d : ""}`;
  return `${pre}LUMO${d > 1 ? "+" + (d - 1) : ""}`;
}
