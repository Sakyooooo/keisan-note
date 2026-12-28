// 3D モデル（Scene）を、Word の 3D モデルと同じカメラ（正面・遠近あり）で画像にする。
// Word が自分で描き直すまでの表示と、Word 以外に貼ったときの画像に使う。
import { Scene } from "./glb";

/** 光の向き（左上の手前から） */
const LIGHT = [-0.36, 0.52, 0.775];

const rgb = (hex: string) => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));

/** sc は原点に中心があるもの（Scene.center のあと）。dist はカメラまでの距離、w・h は画像に入れる範囲（どちらもモデルの単位）、scale は 1 単位の画素数 */
export function renderScene(sc: Scene, dist: number, w: number, h: number, scale: number): HTMLCanvasElement {
  const SS = 2; // 縮めてふちをなめらかにする
  const W = Math.max(1, Math.round(w * scale)) * SS, H = Math.max(1, Math.round(h * scale)) * SS;
  const k = scale * SS;
  const big = document.createElement("canvas");
  big.width = W; big.height = H;
  const ctx = big.getContext("2d")!;
  const img = ctx.createImageData(W, H), px = img.data;

  const solid = new Float32Array(W * H); // 1 / カメラからの距離（大きいほど手前）
  const draw = (depth: Float32Array, min: Float32Array | null, put: (o: number, shade: number) => void, pos: number[], nrm: number[], idx: number[]) => {
    const n = pos.length / 3;
    const X = new Float32Array(n), Y = new Float32Array(n), Q = new Float32Array(n), S = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const q = 1 / (dist - pos[3 * i + 2]);
      X[i] = W / 2 + pos[3 * i] * dist * q * k;
      Y[i] = H / 2 - pos[3 * i + 1] * dist * q * k;
      Q[i] = q;
      S[i] = 0.5 + 0.5 * Math.max(0, nrm[3 * i] * LIGHT[0] + nrm[3 * i + 1] * LIGHT[1] + nrm[3 * i + 2] * LIGHT[2]);
    }
    for (let t = 0; t < idx.length; t += 3) {
      const a = idx[t], b = idx[t + 1], c = idx[t + 2];
      const area = (X[b] - X[a]) * (Y[c] - Y[a]) - (X[c] - X[a]) * (Y[b] - Y[a]);
      if (area >= 0) continue; // 裏向き（画面は y が下向きなので、表は負）
      const x0 = Math.max(0, Math.ceil(Math.min(X[a], X[b], X[c]) - 0.5)), x1 = Math.min(W - 1, Math.floor(Math.max(X[a], X[b], X[c]) - 0.5));
      const y0 = Math.max(0, Math.ceil(Math.min(Y[a], Y[b], Y[c]) - 0.5)), y1 = Math.min(H - 1, Math.floor(Math.max(Y[a], Y[b], Y[c]) - 0.5));
      for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
        const u = x + 0.5, v = y + 0.5;
        const wb = ((u - X[a]) * (Y[c] - Y[a]) - (X[c] - X[a]) * (v - Y[a])) / area;
        const wc = ((X[b] - X[a]) * (v - Y[a]) - (u - X[a]) * (Y[b] - Y[a])) / area;
        const wa = 1 - wb - wc;
        if (wa < 0 || wb < 0 || wc < 0) continue;
        const o = y * W + x, q = wa * Q[a] + wb * Q[b] + wc * Q[c];
        if (q <= depth[o] || (min && q <= min[o])) continue;
        depth[o] = q;
        put(o, wa * S[a] + wb * S[b] + wc * S[c]);
      }
    }
  };

  const parts = sc.parts();
  for (const p of parts.filter((x) => x.alpha === 1)) {
    const c = rgb(p.color);
    draw(solid, null, (o, s) => { for (let j = 0; j < 3; j++) px[4 * o + j] = c[j] * s; px[4 * o + 3] = 255; }, p.pos, p.nrm, p.idx);
  }
  // 半透明（軌道の面）：いちばん手前の面だけを、不透明なものの上に重ねる
  const clear = parts.filter((x) => x.alpha < 1);
  if (clear.length) {
    const depth = new Float32Array(W * H), over = new Float32Array(4 * W * H);
    for (const p of clear) {
      const c = rgb(p.color);
      draw(depth, solid, (o, s) => { for (let j = 0; j < 3; j++) over[4 * o + j] = c[j] * s; over[4 * o + 3] = p.alpha; }, p.pos, p.nrm, p.idx);
    }
    for (let o = 0; o < W * H; o++) {
      const a = over[4 * o + 3];
      if (!a) continue;
      const under = px[4 * o + 3] / 255, out = a + under * (1 - a);
      for (let j = 0; j < 3; j++) px[4 * o + j] = (over[4 * o + j] * a + px[4 * o + j] * under * (1 - a)) / out;
      px[4 * o + 3] = 255 * out;
    }
  }
  ctx.putImageData(img, 0, 0);
  const cv = document.createElement("canvas");
  cv.width = W / SS; cv.height = H / SS;
  const c2 = cv.getContext("2d")!;
  c2.imageSmoothingQuality = "high";
  c2.drawImage(big, 0, 0, cv.width, cv.height);
  return cv;
}
