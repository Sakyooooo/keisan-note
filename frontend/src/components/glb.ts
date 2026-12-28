// 3D モデル（glTF 2.0 バイナリ .glb）の書き出し。
// Word・PowerPoint の「挿入 → 3D モデル」で読み込むと、文書の中でドラッグして回せる。
// 座標は Å をそのまま 1 単位にする（Word は挿入時に大きさを合わせる）。
import { atomColor, atomRadius, Projected } from "./molview";

/** 画面座標（x 右・y 下・z 奥）→ glTF（x 右・y 上・z 手前）。どちらも右手系 */
const toGl = (x: number, y: number, z: number): [number, number, number] => [x, -y, -z];

/** 一つの色の三角形メッシュ（あとで色ごとにまとめて 1 プリミティブにする） */
class Mesh {
  pos: number[] = [];
  nrm: number[] = [];
  idx: number[] = [];
  add(p: number[], n: number[]) {
    this.pos.push(p[0], p[1], p[2]);
    this.nrm.push(n[0], n[1], n[2]);
    return this.pos.length / 3 - 1;
  }
}

export class Scene {
  private meshes = new Map<string, { mesh: Mesh; name: string; alpha: number }>();
  private get(color: string, name: string, alpha = 1) {
    const key = color + "/" + alpha;
    let m = this.meshes.get(key);
    if (!m) { m = { mesh: new Mesh(), name, alpha }; this.meshes.set(key, m); }
    return m.mesh;
  }

  /** 球（緯度経度で分割） */
  sphere(c: number[], r: number, color: string, name: string, seg = 18, ring = 12) {
    const m = this.get(color, name);
    const base = m.pos.length / 3;
    for (let i = 0; i <= ring; i++) {
      const th = (Math.PI * i) / ring;
      for (let j = 0; j <= seg; j++) {
        const ph = (2 * Math.PI * j) / seg;
        const n = [Math.sin(th) * Math.cos(ph), Math.cos(th), Math.sin(th) * Math.sin(ph)];
        m.add([c[0] + r * n[0], c[1] + r * n[1], c[2] + r * n[2]], n);
      }
    }
    for (let i = 0; i < ring; i++) {
      for (let j = 0; j < seg; j++) {
        const a = base + i * (seg + 1) + j, b = a + seg + 1;
        // 外から見て反時計回り
        m.idx.push(a, a + 1, b, a + 1, b + 1, b);
      }
    }
  }

  /** 円柱（ふたなし。両端は球に隠れる） */
  cylinder(p: number[], q: number[], r: number, color: string, name: string, seg = 12) {
    const d = [q[0] - p[0], q[1] - p[1], q[2] - p[2]];
    const L = Math.hypot(d[0], d[1], d[2]);
    if (L < 1e-6) return;
    const w = d.map((x) => x / L);
    // w に垂直な 2 方向
    const t = Math.abs(w[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
    let u = [w[1] * t[2] - w[2] * t[1], w[2] * t[0] - w[0] * t[2], w[0] * t[1] - w[1] * t[0]];
    const ul = Math.hypot(u[0], u[1], u[2]);
    u = u.map((x) => x / ul);
    const v = [w[1] * u[2] - w[2] * u[1], w[2] * u[0] - w[0] * u[2], w[0] * u[1] - w[1] * u[0]];
    const m = this.get(color, name);
    const base = m.pos.length / 3;
    for (let j = 0; j <= seg; j++) {
      const ph = (2 * Math.PI * j) / seg;
      const n = [0, 1, 2].map((k) => Math.cos(ph) * u[k] + Math.sin(ph) * v[k]);
      m.add([p[0] + r * n[0], p[1] + r * n[1], p[2] + r * n[2]], n);
      m.add([q[0] + r * n[0], q[1] + r * n[1], q[2] + r * n[2]], n);
    }
    for (let j = 0; j < seg; j++) {
      const a = base + 2 * j;
      m.idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
    }
  }

  /** 三角形の集まり（等値面など）をそのまま足す */
  triangles(pos: Float32Array, nrm: Float32Array, idx: Uint32Array, color: string, name: string, alpha = 1) {
    const m = this.get(color, name, alpha);
    const base = m.pos.length / 3;
    for (let k = 0; k < pos.length; k++) { m.pos.push(pos[k]); m.nrm.push(nrm[k]); }
    for (let k = 0; k < idx.length; k++) m.idx.push(base + idx[k]);
  }

  get empty() {
    return [...this.meshes.values()].every((m) => m.mesh.idx.length === 0);
  }

  /** 全体の中心を原点に動かし、各方向の長さを返す */
  center(): [number, number, number] {
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    const all = [...this.meshes.values()].map((m) => m.mesh.pos);
    for (const p of all) for (let k = 0; k < p.length; k++) {
      const a = k % 3;
      if (p[k] < lo[a]) lo[a] = p[k];
      if (p[k] > hi[a]) hi[a] = p[k];
    }
    for (const p of all) for (let k = 0; k < p.length; k++) p[k] -= (lo[k % 3] + hi[k % 3]) / 2;
    return [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]];
  }

  /** 色ごとの三角形（画像に描くとき用） */
  parts() {
    return [...this.meshes.entries()].map(([key, { mesh, alpha }]) => ({ color: key.split("/")[0], alpha, pos: mesh.pos, nrm: mesh.nrm, idx: mesh.idx }));
  }

  /** .glb のバイト列 */
  toGlb(sceneName = "keisan-note"): Uint8Array {
    const parts: Uint8Array[] = [];
    let offset = 0;
    const json: any = {
      asset: { version: "2.0", generator: "keisan-note" },
      scene: 0,
      scenes: [{ name: sceneName, nodes: [] as number[] }],
      nodes: [], meshes: [], materials: [], accessors: [], bufferViews: [], buffers: [],
    };
    const view = (data: ArrayBufferView, target: number) => {
      const bytes = new Uint8Array(data.buffer, data.byteOffset, data.byteLength);
      json.bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: bytes.length, target });
      parts.push(bytes);
      offset += bytes.length;
      const pad = (4 - (offset % 4)) % 4;
      if (pad) { parts.push(new Uint8Array(pad)); offset += pad; }
      return json.bufferViews.length - 1;
    };
    // 半透明のものはあとに（不透明なものを先に描かせる）
    const list = [...this.meshes.entries()].sort((a, b) => b[1].alpha - a[1].alpha);
    for (const [key, { mesh, name, alpha }] of list) {
      const color = key.split("/")[0];
      if (!mesh.idx.length) continue;
      const P = new Float32Array(mesh.pos);
      const N = new Float32Array(mesh.nrm);
      const nv = P.length / 3;
      const I = nv < 65536 ? new Uint16Array(mesh.idx) : new Uint32Array(mesh.idx);
      const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
      for (let k = 0; k < nv; k++) for (let a = 0; a < 3; a++) {
        const x = P[3 * k + a];
        if (x < min[a]) min[a] = x;
        if (x > max[a]) max[a] = x;
      }
      const bvP = view(P, 34962), bvN = view(N, 34962), bvI = view(I, 34963);
      const aP = json.accessors.push({ bufferView: bvP, componentType: 5126, count: nv, type: "VEC3", min, max }) - 1;
      const aN = json.accessors.push({ bufferView: bvN, componentType: 5126, count: nv, type: "VEC3" }) - 1;
      const aI = json.accessors.push({ bufferView: bvI, componentType: I instanceof Uint16Array ? 5123 : 5125, count: I.length, type: "SCALAR" }) - 1;
      const mat = json.materials.push({
        name, doubleSided: true,
        ...(alpha < 1 ? { alphaMode: "BLEND" } : {}),
        pbrMetallicRoughness: { baseColorFactor: [...linear(color), alpha], metallicFactor: 0, roughnessFactor: 0.55 },
      }) - 1;
      const me = json.meshes.push({ name, primitives: [{ attributes: { POSITION: aP, NORMAL: aN }, indices: aI, material: mat, mode: 4 }] }) - 1;
      const no = json.nodes.push({ name, mesh: me }) - 1;
      json.scenes[0].nodes.push(no);
    }
    json.buffers.push({ byteLength: offset });
    const jsonBytes = new TextEncoder().encode(JSON.stringify(json));
    const jpad = (4 - (jsonBytes.length % 4)) % 4;
    const jlen = jsonBytes.length + jpad;
    const total = 12 + 8 + jlen + 8 + offset;
    const out = new Uint8Array(total);
    const dv = new DataView(out.buffer);
    dv.setUint32(0, 0x46546c67, true); // "glTF"
    dv.setUint32(4, 2, true);
    dv.setUint32(8, total, true);
    dv.setUint32(12, jlen, true);
    dv.setUint32(16, 0x4e4f534a, true); // "JSON"
    out.set(jsonBytes, 20);
    for (let k = 0; k < jpad; k++) out[20 + jsonBytes.length + k] = 0x20;
    let o = 20 + jlen;
    dv.setUint32(o, offset, true);
    dv.setUint32(o + 4, 0x004e4942, true); // "BIN\0"
    o += 8;
    for (const p of parts) { out.set(p, o); o += p.length; }
    return out;
  }
}

/** "#RRGGBB"（sRGB）→ glTF の色（線形） */
function linear(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  const c = [0, 2, 4].map((k) => parseInt(h.slice(k, k + 2), 16) / 255);
  return c.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)) as [number, number, number];
}

const BOND_R = 0.1;
const H_BOND = "#B8B8B8";
const WEAK = "#9AA3AD";

/** 球棒モデル（投影済みの座標）を足す。shift は glTF 座標でのずらし。light は面の数を減らして軽くする
 *  （たくさんの構造を 1 つの文書に入れるとき） */
export function addMolecule(sc: Scene, pr: Projected, shift: number[] = [0, 0, 0], light = false) {
  const P = pr.pts.map((p) => {
    const g = toGl(p.x, p.y, p.z);
    return [g[0] + shift[0], g[1] + shift[1], g[2] + shift[2]];
  });
  const [seg, ring, cyl] = light ? [12, 8, 8] : [18, 12, 12];
  pr.pts.forEach((p, k) => sc.sphere(P[k], atomRadius(p.el), atomColor(p.el), p.el, seg, ring));
  for (const [i, j, weak] of pr.bonds) {
    const a = P[i], b = P[j];
    if (weak) {
      // 弱い接触：細い灰色の点線（短い円柱を並べる）
      const L = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
      const nd = Math.max(2, Math.round(L / 0.3));
      for (let k = 0; k < nd; k++) {
        const t0 = (k + 0.15) / nd, t1 = (k + 0.65) / nd;
        sc.cylinder([0, 1, 2].map((c) => a[c] + (b[c] - a[c]) * t0), [0, 1, 2].map((c) => a[c] + (b[c] - a[c]) * t1), BOND_R * 0.4, WEAK, "weak contact", 8);
      }
      continue;
    }
    const mid = [0, 1, 2].map((c) => (a[c] + b[c]) / 2);
    const ea = pr.pts[i].el, eb = pr.pts[j].el;
    sc.cylinder(a, mid, BOND_R, ea === "H" ? H_BOND : atomColor(ea), ea === "H" ? "bond H" : ea, cyl);
    sc.cylinder(mid, b, BOND_R, eb === "H" ? H_BOND : atomColor(eb), eb === "H" ? "bond H" : eb, cyl);
  }
}

/** 投影済みの分子の glTF 座標での広がり（x と y） */
export function extent(pr: Projected) {
  return { w: pr.maxX - pr.minX, h: pr.maxY - pr.minY, cx: (pr.minX + pr.maxX) / 2, cy: (pr.minY + pr.maxY) / 2 };
}

// ---------------------------------------------------------------------------
// cube ファイルと等値面

const BOHR = 0.529177210903;
const SYMBOLS = ("X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr " +
  "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os " +
  "Ir Pt Au Hg Tl Pb Bi Po At Rn").split(" ");

export type CubeGrid = {
  /** 原点と 3 軸の刻み（Å） */
  origin: number[]; axes: number[][]; n: [number, number, number];
  /** 値（3 番目の軸がいちばん速く変わる） */
  data: Float32Array;
  atoms: [string, number, number, number][];
};

/** Gaussian の cube（文字列）を読む。軌道が複数入っているときは 1 本目だけ */
export function parseCube(text: string): CubeGrid {
  let pos = 0;
  const line = () => {
    const e = text.indexOf("\n", pos);
    const s = text.slice(pos, e < 0 ? text.length : e);
    pos = e < 0 ? text.length : e + 1;
    return s;
  };
  line(); line();
  const h = line().trim().split(/\s+/).map(Number);
  let nat = h[0];
  const withMo = nat < 0;
  nat = Math.abs(nat);
  const nvals = h.length > 4 ? h[4] : 1;
  const ax: number[][] = [];
  const n: number[] = [];
  let unit = BOHR;
  for (let k = 0; k < 3; k++) {
    const t = line().trim().split(/\s+/).map(Number);
    n.push(Math.abs(t[0]));
    if (t[0] < 0) unit = 1; // 負の個数は Å
    ax.push([t[1], t[2], t[3]]);
  }
  const atoms: CubeGrid["atoms"] = [];
  for (let k = 0; k < nat; k++) {
    const t = line().trim().split(/\s+/).map(Number);
    atoms.push([SYMBOLS[t[0]] || "X", t[2] * unit, t[3] * unit, t[4] * unit]);
  }
  let nmo = nvals;
  const rest = text.slice(pos);
  const nums = rest.trim().split(/\s+/);
  let start = 0;
  if (withMo) { nmo = Number(nums[0]); start = 1 + nmo; }
  const total = n[0] * n[1] * n[2];
  const data = new Float32Array(total);
  for (let k = 0; k < total; k++) data[k] = Number(nums[start + k * nmo]);
  return {
    origin: [h[1] * unit, h[2] * unit, h[3] * unit],
    axes: ax.map((a) => a.map((x) => x * unit)),
    n: n as [number, number, number], data, atoms,
  };
}

/**
 * 等値面（naive surface nets）。sign=+1 で値 ≥ iso の側、−1 で値 ≤ −iso の側を囲む面。
 * 座標は Å（cube と同じ座標系）。法線は面の外向き。
 */
export function isosurface(g: CubeGrid, iso: number, sign: 1 | -1) {
  const [n0, n1, n2] = g.n;
  const f = (i: number, j: number, k: number) => sign * g.data[(i * n1 + j) * n2 + k] - iso; // 正＝内側
  const vid = new Int32Array((n0 - 1) * (n1 - 1) * (n2 - 1)).fill(-1);
  const cell = (i: number, j: number, k: number) => (i * (n1 - 1) + j) * (n2 - 1) + k;
  const pos: number[] = [];
  const nrm: number[] = [];
  const O = g.origin, A = g.axes;
  const world = (u: number, v: number, w: number) => [0, 1, 2].map((c) => O[c] + u * A[0][c] + v * A[1][c] + w * A[2][c]);
  // 勾配（格子の番号の空間）→ 実空間：A^{-T} g
  const inv = inv3(A);
  const grad = (i: number, j: number, k: number) => {
    const c = (a: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, a));
    const gi = (f(c(i + 1, 0, n0 - 1), j, k) - f(c(i - 1, 0, n0 - 1), j, k)) / 2;
    const gj = (f(i, c(j + 1, 0, n1 - 1), k) - f(i, c(j - 1, 0, n1 - 1), k)) / 2;
    const gk = (f(i, j, c(k + 1, 0, n2 - 1)) - f(i, j, c(k - 1, 0, n2 - 1))) / 2;
    return [gi, gj, gk];
  };
  const CORN = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]];
  const EDGES = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]];
  const val = new Float64Array(8);
  for (let i = 0; i < n0 - 1; i++) for (let j = 0; j < n1 - 1; j++) for (let k = 0; k < n2 - 1; k++) {
    let ins = 0;
    for (let c = 0; c < 8; c++) {
      val[c] = f(i + CORN[c][0], j + CORN[c][1], k + CORN[c][2]);
      if (val[c] > 0) ins++;
    }
    if (ins === 0 || ins === 8) continue;
    // 辺の交点の平均を頂点にする
    let su = 0, sv = 0, sw = 0, cnt = 0;
    for (const [a, b] of EDGES) {
      const va = val[a], vb = val[b];
      if ((va > 0) === (vb > 0)) continue;
      const t = va / (va - vb);
      su += CORN[a][0] + t * (CORN[b][0] - CORN[a][0]);
      sv += CORN[a][1] + t * (CORN[b][1] - CORN[a][1]);
      sw += CORN[a][2] + t * (CORN[b][2] - CORN[a][2]);
      cnt++;
    }
    su /= cnt; sv /= cnt; sw /= cnt;
    vid[cell(i, j, k)] = pos.length / 3;
    const p = world(i + su, j + sv, k + sw);
    pos.push(p[0], p[1], p[2]);
    // 法線：勾配を 8 隅から重み付きで（内側が正なので −勾配が外向き）
    let g0 = 0, g1 = 0, g2 = 0;
    for (let c = 0; c < 8; c++) {
      const wgt = (CORN[c][0] ? su : 1 - su) * (CORN[c][1] ? sv : 1 - sv) * (CORN[c][2] ? sw : 1 - sw);
      const gg = grad(i + CORN[c][0], j + CORN[c][1], k + CORN[c][2]);
      g0 += wgt * gg[0]; g1 += wgt * gg[1]; g2 += wgt * gg[2];
    }
    const wn = [0, 1, 2].map((c) => -(inv[0][c] * g0 + inv[1][c] * g1 + inv[2][c] * g2));
    const L = Math.hypot(wn[0], wn[1], wn[2]) || 1;
    nrm.push(wn[0] / L, wn[1] / L, wn[2] / L);
  }
  // 符号が変わる格子の辺ごとに、その辺を囲む 4 つのセルの頂点で四角形を作る
  const idx: number[] = [];
  const quad = (a: number, b: number, c: number, d: number, flip: boolean) => {
    if (a < 0 || b < 0 || c < 0 || d < 0) return;
    if (flip) idx.push(a, c, b, a, d, c);
    else idx.push(a, b, c, a, c, d);
  };
  for (let i = 0; i < n0; i++) for (let j = 0; j < n1; j++) for (let k = 0; k < n2; k++) {
    const v0 = f(i, j, k) > 0;
    // 辺を囲む 4 セルがそろうのは、辺に垂直な 2 方向の番号が 1〜n−2 のとき
    if (i <= n0 - 2 && j >= 1 && j <= n1 - 2 && k >= 1 && k <= n2 - 2 && v0 !== f(i + 1, j, k) > 0)
      quad(vid[cell(i, j - 1, k - 1)], vid[cell(i, j, k - 1)], vid[cell(i, j, k)], vid[cell(i, j - 1, k)], !v0);
    if (j <= n1 - 2 && i >= 1 && i <= n0 - 2 && k >= 1 && k <= n2 - 2 && v0 !== f(i, j + 1, k) > 0)
      quad(vid[cell(i - 1, j, k - 1)], vid[cell(i - 1, j, k)], vid[cell(i, j, k)], vid[cell(i, j, k - 1)], !v0);
    if (k <= n2 - 2 && i >= 1 && i <= n0 - 2 && j >= 1 && j <= n1 - 2 && v0 !== f(i, j, k + 1) > 0)
      quad(vid[cell(i - 1, j - 1, k)], vid[cell(i, j - 1, k)], vid[cell(i, j, k)], vid[cell(i - 1, j, k)], !v0);
  }
  // 三角形の向きを法線にそろえる（格子の軸が左手系でも外から見て反時計回り）
  for (let t = 0; t < idx.length; t += 3) {
    const a = idx[t], b = idx[t + 1], c = idx[t + 2];
    const e1 = [0, 1, 2].map((q) => pos[3 * b + q] - pos[3 * a + q]);
    const e2 = [0, 1, 2].map((q) => pos[3 * c + q] - pos[3 * a + q]);
    const cr = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
    const nn = [0, 1, 2].map((q) => nrm[3 * a + q] + nrm[3 * b + q] + nrm[3 * c + q]);
    if (cr[0] * nn[0] + cr[1] * nn[1] + cr[2] * nn[2] < 0) { idx[t + 1] = c; idx[t + 2] = b; }
  }
  return { pos, nrm, idx };
}

function inv3(m: number[][]): number[][] {
  const [a, b, c] = m[0], [d, e, f] = m[1], [g, h, i] = m[2];
  const A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g;
  const det = a * A + b * B + c * C || 1;
  return [
    [A / det, -(b * i - c * h) / det, (b * f - c * e) / det],
    [B / det, (a * i - c * g) / det, -(a * f - c * d) / det],
    [C / det, -(a * h - b * g) / det, (a * e - b * d) / det],
  ];
}

/** 等値面を、分子と同じ画面座標の変換（toScreen）をかけて足す */
export function addSurface(sc: Scene, surf: { pos: number[]; nrm: number[]; idx: number[] }, toScreen: (p: number[]) => [number, number, number],
  color: string, name: string, alpha = 1, shift: number[] = [0, 0, 0]) {
  const nv = surf.pos.length / 3;
  const P = new Float32Array(nv * 3), N = new Float32Array(nv * 3);
  const o = toScreen([0, 0, 0]);
  for (let k = 0; k < nv; k++) {
    const s = toScreen([surf.pos[3 * k], surf.pos[3 * k + 1], surf.pos[3 * k + 2]]);
    const g = toGl(s[0], s[1], s[2]);
    P.set([g[0] + shift[0], g[1] + shift[1], g[2] + shift[2]], 3 * k);
    // 法線は回転だけかける（平行移動を引く）
    const t = toScreen([surf.nrm[3 * k], surf.nrm[3 * k + 1], surf.nrm[3 * k + 2]]);
    const gn = toGl(t[0] - o[0], t[1] - o[1], t[2] - o[2]);
    N.set(gn, 3 * k);
  }
  sc.triangles(P, N, Uint32Array.from(surf.idx), color, name, alpha);
}

export function downloadBytes(bytes: Uint8Array, filename: string, type = "model/gltf-binary") {
  const blob = new Blob([bytes], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** ファイル名に使えない文字を置き換える */
export function safeName(s: string) {
  return (s || "model").replace(/[\\/:*?"<>|\s]+/g, "_").slice(0, 80);
}
