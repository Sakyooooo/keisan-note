// Word・PowerPoint に貼るための書き出し（画像のコピー・3D モデル .glb）。
import { DiagramResult } from "../api";
import { addMolecule, addSurface, isosurface, parseCube, Scene } from "./glb";
import { Atom, frame, project, View } from "./molview";

type MolViews = Record<string, View>;

export const ISO = 0.02;
export const POS_COLOR = "#2563EB";
export const NEG_COLOR = "#DC2626";
/** 軌道の不透明度（中の構造が透けて見えるように。画面の 3D 表示は 0.8） */
const ORB_ALPHA = 0.75;

/** 3Dmol の getView()（[平行移動 x,y,z, 拡大, 四元数 x,y,z,w]）→ 画面座標（x 右・y 下・z 奥）への変換 */
function viewerXf(v: number[]): (p: number[]) => [number, number, number] {
  const [tx, ty, tz, , x, y, z, w] = v;
  // 四元数の回転行列
  const R = [
    1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
    2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
    2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y),
  ];
  return (p) => {
    const a = p[0] + tx, b = p[1] + ty, c = p[2] + tz;
    const X = R[0] * a + R[1] * b + R[2] * c, Y = R[3] * a + R[4] * b + R[5] * c, Z = R[6] * a + R[7] * b + R[8] * c;
    return [X, -Y, -Z]; // 3Dmol（y 上・z 手前）→ 画面座標
  };
}

/** 構造 1 つ（＋あれば軌道の等値面）を .glb にする。cube があるときは cube の原子を使う（軌道と座標がずれない）。
 *  view（3Dmol の getView）を渡すと、画面で見えている向きのまま書き出す */
export function structureGlb(atoms: Atom[] | null, cubeText?: string | null, view?: number[] | null, iso = ISO): Uint8Array {
  const sc = new Scene();
  const xfOf = (at: Atom[]) => (view && view.length === 8 ? viewerXf(view) : frame(at));
  if (cubeText) {
    const g = parseCube(cubeText);
    const at = g.atoms.filter((a) => a[0] !== "X");
    const xf = xfOf(at);
    addMolecule(sc, project(at, undefined, true, xf));
    addSurface(sc, isosurface(g, iso, 1), xf, POS_COLOR, "orbital +", ORB_ALPHA);
    addSurface(sc, isosurface(g, iso, -1), xf, NEG_COLOR, "orbital −", ORB_ALPHA);
  } else if (atoms && atoms.length) {
    addMolecule(sc, project(atoms, undefined, true, xfOf(atoms)));
  }
  return sc.toGlb();
}

const SPECIES_GAP = 1.6; // 化学種のあいだ（Å）
const STATE_GAP = 5; // 段のあいだ（Å）

/** エネルギー図の段の構造を .glb にする。図と同じ向き（各段で回した向き）。which が null なら全部の段を横に並べる */
export function diagramGlb(res: DiagramResult, views: (MolViews | undefined)[], showH: boolean, which: number | null): Uint8Array {
  const sc = new Scene();
  const idx = which === null ? res.states.map((_, i) => i) : [which];
  // 段ごとに化学種を投影して幅を測る
  const groups = idx.map((i) => (res.states[i].structures || []).map((st) => project(st.atoms as Atom[], views[i]?.[st.key], showH)))
    .filter((g) => g.length && g.some((p) => p.pts.length));
  const widths = groups.map((g) => g.reduce((a, p) => a + (p.maxX - p.minX), 0) + SPECIES_GAP * (g.length - 1));
  const total = widths.reduce((a, w) => a + w, 0) + STATE_GAP * (groups.length - 1);
  let x = -total / 2;
  groups.forEach((g, k) => {
    let xs = x;
    for (const p of g) {
      const cx = (p.minX + p.maxX) / 2, cy = (p.minY + p.maxY) / 2;
      // 化学種の左端を xs に、上下の中心を 0 に（glTF は y 上向きなので y を反転してから）
      addMolecule(sc, p, [xs + (p.maxX - p.minX) / 2 - cx, cy, 0]);
      xs += p.maxX - p.minX + SPECIES_GAP;
    }
    x += widths[k] + STATE_GAP;
  });
  return sc.toGlb();
}

/** 画像（PNG）をクリップボードへ。Promise をそのまま渡す（Safari はクリック直後に ClipboardItem を作る必要がある） */
export async function copyImage(png: Promise<Blob>): Promise<void> {
  const C = (window as any).ClipboardItem;
  if (!navigator.clipboard || !C) throw new Error("このブラウザは画像のコピーに対応していません。PNG を保存して貼り付けてください");
  await navigator.clipboard.write([new C({ "image/png": png })]);
}

export function dataUrlToBlob(url: string): Blob {
  const [head, b64] = url.split(",");
  const type = head.match(/data:([^;]+)/)?.[1] || "image/png";
  const bin = atob(b64);
  const u = new Uint8Array(bin.length);
  for (let k = 0; k < bin.length; k++) u[k] = bin.charCodeAt(k);
  return new Blob([u], { type });
}
