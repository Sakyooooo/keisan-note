import { useEffect, useRef, useState } from "react";
import * as $3Dmol from "3dmol";
import { api, Atom } from "../api";

type Cube = { file_id: number; label: string; short?: string; spin?: string | null; somo?: boolean; size: number };

function webglProblem(): string | null {
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl") || c.getContext("experimental-webgl");
    return gl ? null : "no-context";
  } catch (e) {
    return String(e);
  }
}

function toXyz(atoms: Atom[]) {
  const real = atoms.filter((a) => a.el !== "Bq");
  return `${real.length}\n\n` + real.map((a) => `${a.el} ${a.x} ${a.y} ${a.z}`).join("\n");
}

const STYLE = { stick: { radius: 0.12, colorscheme: "Jmol" }, sphere: { scale: 0.22, colorscheme: "Jmol" } };

export default function Viewer3D({ atoms, cubes, source }: { atoms: Atom[] | null; cubes: Cube[]; source: string | null }) {
  const box = useRef<HTMLDivElement>(null);
  const viewer = useRef<any>(null);
  const [mode, setMode] = useState<string>("structure");
  const [labels, setLabels] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [full, setFull] = useState(false);
  const [glError] = useState(() => webglProblem());
  const cubeCache = useRef<Record<number, string>>({});

  useEffect(() => {
    setMode("structure");
  }, [atoms]);

  useEffect(() => {
    if (glError || !box.current) return;
    if (!viewer.current) {
      try {
        viewer.current = $3Dmol.createViewer(box.current, { backgroundColor: "#EEF0F2", antialias: true } as any);
      } catch (e) {
        console.error(e);
        return;
      }
    }
    const v = viewer.current;
    let cancelled = false;
    const draw = async () => {
      v.clear();
      if (mode === "structure") {
        if (!atoms || atoms.length === 0) {
          v.render();
          return;
        }
        const m = v.addModel(toXyz(atoms), "xyz");
        m.setStyle({}, STYLE);
        atoms
          .filter((a) => a.el === "Bq")
          .forEach((a, i) => {
            v.addSphere({ center: { x: a.x, y: a.y, z: a.z }, radius: 0.25, color: "#C2410C", opacity: 0.85 });
            v.addLabel(`Bq${i + 1}`, { position: { x: a.x, y: a.y, z: a.z }, fontSize: 11, backgroundOpacity: 0.6 });
          });
      } else {
        const cube = cubes.find((c) => String(c.file_id) === mode);
        if (!cube) return;
        let data = cubeCache.current[cube.file_id];
        if (!data) {
          setBusy(`${cube.label} を読み込み中…（${(cube.size / 1024 / 1024).toFixed(0)} MB）`);
          data = await api.rawText(cube.file_id);
          cubeCache.current[cube.file_id] = data;
          setBusy(null);
        }
        if (cancelled) return;
        const m = v.addModel(data, "cube");
        m.setStyle({}, STYLE);
        v.addVolumetricData(data, "cube", { isoval: 0.02, color: "#2563EB", opacity: 0.8 });
        v.addVolumetricData(data, "cube", { isoval: -0.02, color: "#DC2626", opacity: 0.8 });
      }
      if (labels) {
        const ms = v.getModel();
        if (ms) {
          ms.selectedAtoms({}).forEach((a: any, i: number) => {
            v.addLabel(`${a.elem}${i + 1}`, { position: { x: a.x, y: a.y, z: a.z }, fontSize: 10, backgroundOpacity: 0.5 });
          });
        }
      }
      v.zoomTo();
      v.render();
    };
    draw().catch((e) => {
      setBusy(null);
      console.error(e);
    });
    return () => {
      cancelled = true;
    };
  }, [atoms, mode, labels, cubes, glError]);

  // 最大化：大きさが変わったら描き直す・Esc で戻る
  useEffect(() => {
    const v = viewer.current;
    if (v) setTimeout(() => { v.resize(); v.render(); }, 30);
    if (!full) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [full]);

  if (glError) {
    return (
      <div className="viewer viewer-error" role="alert">
        <b>3D 表示が使えません（WebGL が無効）</b>
        <div>原因：ブラウザのハードウェア アクセラレーションがオフ、またはグラフィックドライバーの問題です。</div>
        <div>
          対処：Chrome / Edge の「設定 → システム →『グラフィック アクセラレーションが使用可能な場合は使用する』」をオンにしてブラウザを再起動してください。
          アドレス欄に chrome://gpu（Edge は edge://gpu）と入力すると WebGL の状態を確認できます。
        </div>
      </div>
    );
  }

  return (
    <div className={`viewer-wrap ${full ? "viewer-full" : ""}`} role={full ? "dialog" : undefined} aria-modal={full || undefined} aria-label={full ? "3D 構造（最大化）" : undefined}>
      <div className="viewer" ref={box} aria-label="3D構造（ドラッグで回転・ホイールで拡大）">
        {!atoms && mode === "structure" && <div className="viewer-empty">構造がありません（log・fchk・座標入りの .com がない）</div>}
        {busy && <div className="viewer-empty">{busy}</div>}
      </div>
      <div className="viewer-bar">
        <button type="button" className={mode === "structure" ? "on" : ""} onClick={() => setMode("structure")}>
          構造
        </button>
        {cubes.map((c) => (
          <button type="button" key={c.file_id} className={`${mode === String(c.file_id) ? "on" : ""} ${c.somo ? "somo" : ""} ${c.spin === "beta" ? "beta" : ""}`} title={c.label} onClick={() => setMode(String(c.file_id))}>
            {c.short || c.label.replace(/（.*）/, "")}
          </button>
        ))}
        <button type="button" className={labels ? "on" : ""} onClick={() => setLabels(!labels)}>
          原子番号
        </button>
        {source && <span className="viewer-src">{source}</span>}
        <button type="button" className="viewer-max" onClick={() => setFull(!full)} title={full ? "元の大きさに戻す（Esc）" : "画面いっぱいに表示"}>
          {full ? "元に戻す（Esc）" : "⛶ 最大化"}
        </button>
      </div>
    </div>
  );
}
