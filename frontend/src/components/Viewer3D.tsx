import { useEffect, useRef, useState } from "react";
import * as $3Dmol from "3dmol";
import { api, Atom } from "../api";
import { Fchk, moName } from "../orbital/fchk";
import { loadFchk, orbitalCube } from "../orbital/compute";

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

type FchkRef = { file_id: number; size: number; name: string };

const HARTREE_EV = 27.211386;

/** fchk から計算できる軌道の選択肢（HOMO・LUMO の前後 10 本ずつ。開殻は α・β） */
function orbitalOptions(f: Fchk) {
  const groups: { label: string; items: { value: string; label: string }[] }[] = [];
  const spins: ("alpha" | "beta")[] = f.beta ? ["alpha", "beta"] : ["alpha"];
  for (const spin of spins) {
    const top = spin === "beta" ? f.nb : f.na;
    const E = spin === "beta" ? f.eBeta || f.eAlpha : f.eAlpha;
    const items = [];
    for (let k = Math.min(f.nmo, top + 10); k >= Math.max(1, (spin === "alpha" ? Math.min(f.nb, f.na) : top) - 9); k--) {
      const e = E[k - 1];
      items.push({ value: `calc:${spin}:${k}`, label: `${moName(f, spin, k)}（${e !== undefined ? (e * HARTREE_EV).toFixed(2).replace("-", "−") + " eV、" : ""}MO ${k}）` });
    }
    groups.push({ label: spins.length > 1 ? (spin === "alpha" ? "α 軌道" : "β 軌道") : "軌道", items });
  }
  return groups;
}

/** 3D 表示の上に出す、進み具合のリング（p が null のときは回るだけ） */
function ProgressRing({ text, p }: { text: string; p: number | null }) {
  const R = 26;
  const L = 2 * Math.PI * R;
  const pct = p === null ? null : Math.max(0, Math.min(1, p));
  return (
    <div className="viewer-busy" role="status" aria-live="polite">
      <svg width="68" height="68" viewBox="0 0 68 68" className={pct === null ? "spin" : ""} role="progressbar"
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct === null ? undefined : Math.round(pct * 100)} aria-label={text}>
        <circle cx="34" cy="34" r={R} fill="none" stroke="rgba(11,95,134,0.15)" strokeWidth="6" />
        <circle cx="34" cy="34" r={R} fill="none" stroke="#0B5F86" strokeWidth="6" strokeLinecap="round"
          strokeDasharray={`${pct === null ? L * 0.25 : L * pct} ${L}`} transform="rotate(-90 34 34)" style={{ transition: "stroke-dasharray 0.2s linear" }} />
        {pct !== null && <text x="34" y="38.5" textAnchor="middle" fontSize="13" fontWeight="600" fill="#0B5F86">{Math.floor(pct * 100)}%</text>}
      </svg>
      <div className="viewer-busy-text">{text}…</div>
    </div>
  );
}

export default function Viewer3D({ atoms, cubes, source, fchk, title }: { atoms: Atom[] | null; cubes: Cube[]; source: string | null; fchk?: FchkRef | null; title?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const viewer = useRef<any>(null);
  const [mode, setMode] = useState<string>("structure");
  const [labels, setLabels] = useState(false);
  // 読み込み・計算中の表示（p は 0〜1、null は「進み具合がわからない」＝回るだけ）
  const [busy, setBusy] = useState<{ text: string; p: number | null } | null>(null);
  const [viewErr, setViewErr] = useState<string | null>(null);
  const [full, setFull] = useState(false);
  const [glError] = useState(() => webglProblem());
  const cubeCache = useRef<Record<string, string>>({});
  const [head, setHead] = useState<Fchk | null>(null);
  const [headErr, setHeadErr] = useState<string | null>(null);

  // fchk があれば、先頭（基底関数・軌道エネルギー）だけ読んでおく
  useEffect(() => {
    setHead(null);
    setHeadErr(null);
    if (!fchk) return;
    let off = false;
    loadFchk(fchk.file_id, fchk.size)
      .then((f) => !off && (f.unsupported ? setHeadErr(f.unsupported) : setHead(f)))
      .catch((e) => !off && setHeadErr(String((e as Error).message || e)));
    return () => {
      off = true;
    };
  }, [fchk?.file_id, fchk?.size]);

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
        let data = cubeCache.current[mode];
        if (!data && mode.startsWith("calc:") && fchk) {
          const [, spin, ks] = mode.split(":");
          setBusy({ text: "fchk を読んでいます", p: null });
          data = await orbitalCube(fchk.file_id, fchk.size, spin as "alpha" | "beta", Number(ks), title || fchk.name,
            (phase, p) => !cancelled && setBusy({ text: phase, p }));
          cubeCache.current[mode] = data;
        } else if (!data) {
          const cube = cubes.find((c) => String(c.file_id) === mode);
          if (!cube) return;
          const label = `${cube.short || cube.label} を読み込み中（${(cube.size / 1024 / 1024).toFixed(0)} MB）`;
          setBusy({ text: label, p: 0 });
          data = await api.rawTextProgress(cube.file_id, cube.size, (p) => !cancelled && setBusy({ text: label, p: 0.95 * p }));
          cubeCache.current[mode] = data;
        }
        if (cancelled) return;
        // 等値面を作るあいだ画面が止まるので、先に「表示を準備中」を出してから描く
        setBusy({ text: "等値面を作っています", p: 0.97 });
        await new Promise((r) => setTimeout(r, 30));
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
      setBusy(null);
    };
    setViewErr(null);
    draw().catch((e) => {
      console.error(e);
      setBusy(null);
      setViewErr(`表示できませんでした：${String((e as Error).message || e)}`);
    });
    return () => {
      cancelled = true;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [atoms, mode, labels, cubes, glError, fchk?.file_id, fchk?.size, title]);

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
        {busy && <ProgressRing text={busy.text} p={busy.p} />}
        {viewErr && !busy && <div className="viewer-empty viewer-err">{viewErr}</div>}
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
        {fchk && (
          <select className={`orb-pick ${mode.startsWith("calc:") ? "on" : ""}`} value={mode.startsWith("calc:") ? mode : ""}
            disabled={!head} title={headErr ? `軌道を計算できません：${headErr}` : ".fchk の MO 係数から軌道を計算して表示します（cube がなくても見られます）"}
            onChange={(e) => e.target.value && setMode(e.target.value)} aria-label="fchk から計算する軌道">
            <option value="">{headErr ? "軌道を計算できません" : head ? "軌道を選ぶ（fchk から計算）" : "軌道（fchk を読み込み中…）"}</option>
            {head && orbitalOptions(head).map((g) => (
              <optgroup key={g.label} label={g.label}>
                {g.items.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </optgroup>
            ))}
          </select>
        )}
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
