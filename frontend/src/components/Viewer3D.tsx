import { useEffect, useRef, useState } from "react";
import * as $3Dmol from "3dmol";
import { api, Atom } from "../api";
import { minus } from "../format";
import { Fchk, moName } from "../orbital/fchk";
import { fchkKey, FchkRef, loadFchk, orbitalCube } from "../orbital/compute";
import { angle, atomName, dihedral, dist } from "./geom";
import { copyImage, dataUrlToBlob, ISO, NEG_COLOR, POS_COLOR, structureScene } from "./export3d";
import { copyHtml, structureHtml } from "./docx3d";
import { downloadBytes, safeName } from "./glb";
import { DoneLabel, useDone } from "./motion";

type Cube = { file_id: number; label: string; short?: string; spin?: string | null; somo?: boolean; size: number; mtime?: number };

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
      items.push({ value: `calc:${spin}:${k}`, label: `${moName(f, spin, k)}（${e !== undefined ? minus(e * HARTREE_EV, 2) + " eV、" : ""}MO ${k}）` });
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

/** 選んだ原子（Gaussian の番号 − 1）から、距離・角度・二面角の一覧を作る */
export function measurements(atoms: Atom[], picks: number[]) {
  const n = (i: number) => atomName(atoms, i);
  const out: { kind: string; label: string; value: string }[] = [];
  const A = picks.map((i) => atoms[i]);
  for (let k = 0; k + 1 < picks.length; k++)
    out.push({ kind: "距離", label: `${n(picks[k])}–${n(picks[k + 1])}`, value: `${dist(A[k], A[k + 1]).toFixed(3)} Å` });
  if (picks.length === 3 || picks.length === 4) {
    for (let k = 0; k + 2 < picks.length; k++)
      out.push({ kind: "角度", label: `${n(picks[k])}–${n(picks[k + 1])}–${n(picks[k + 2])}`, value: `${angle(A[k], A[k + 1], A[k + 2]).toFixed(1)}°` });
  }
  if (picks.length === 4)
    out.push({ kind: "二面角", label: picks.map(n).join("–"), value: `${minus(dihedral(A[0], A[1], A[2], A[3]), 1)}°` });
  if (picks.length === 3)
    out.push({ kind: "距離", label: `${n(picks[0])}–${n(picks[2])}`, value: `${dist(A[0], A[2]).toFixed(3)} Å` });
  return out;
}

const PICK_COLORS = ["#F59F00", "#E8590C", "#C2255C", "#7048E8"];

export default function Viewer3D({ atoms, cubes, source, fchk, title, picks: picksIn, onPicks }: {
  atoms: Atom[] | null; cubes: Cube[]; source: string | null; fchk?: FchkRef | null; title?: string;
  /** 測定のために選んだ原子（atoms の添字）。渡さなければ中で持つ */
  picks?: number[]; onPicks?: (p: number[]) => void;
}) {
  const [picksOwn, setPicksOwn] = useState<number[]>([]);
  const picks = picksIn ?? picksOwn;
  const setPicks = (p: number[]) => (onPicks ? onPicks(p) : setPicksOwn(p));
  const picksRef = useRef(picks);
  picksRef.current = picks;
  const setPicksRef = useRef(setPicks);
  setPicksRef.current = setPicks;
  // 描き直し（v.clear）が終わった回数。測定の印はこのあとに載せ直す
  const [drawn, setDrawn] = useState(0);
  const overlay = useRef<{ shapes: any[]; labels: any[] }>({ shapes: [], labels: [] });
  const box = useRef<HTMLDivElement>(null);
  const viewer = useRef<any>(null);
  const [mode, setMode] = useState<string>("structure");
  const [labels, setLabels] = useState(false);
  // 読み込み・計算中の表示（p は 0〜1、null は「進み具合がわからない」＝回るだけ）
  const [busy, setBusy] = useState<{ text: string; p: number | null } | null>(null);
  const [viewErr, setViewErr] = useState<string | null>(null);
  const [full, setFull] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const [glError] = useState(() => webglProblem());
  // 読み込んだ軌道（cube の文字）。1 つが何百 MB にもなるので、新しい 3 つだけ残す。
  // 「α の 168 番目」のような名前は計算が違っても同じになるので、別の計算の軌道を出さないよう、どのファイルかを鍵に入れる
  const cubeCache = useRef(new Map<string, string>());
  const fileKey = fchk ? fchkKey(fchk) : "";
  const cubeOf = cubes.find((c) => String(c.file_id) === mode);
  const cubeKey = mode.startsWith("calc:") ? `${mode}@${fileKey}` : `${mode}:${cubeOf?.size}:${cubeOf?.mtime}`;
  const remember = (data: string) => {
    const m = cubeCache.current;
    m.set(cubeKey, data);
    while (m.size > 3) m.delete(m.keys().next().value!);
  };
  const [head, setHead] = useState<Fchk | null>(null);
  const [headErr, setHeadErr] = useState<string | null>(null);

  // fchk があれば、先頭（基底関数・軌道エネルギー）だけ読んでおく
  useEffect(() => {
    setHead(null);
    setHeadErr(null);
    if (!fchk) return;
    let off = false;
    loadFchk(fchk)
      .then((f) => !off && (f.unsupported ? setHeadErr(f.unsupported) : setHead(f)))
      .catch((e) => !off && setHeadErr(String((e as Error).message || e)));
    return () => {
      off = true;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fileKey]);

  useEffect(() => {
    setMode("structure");
    if (!picksIn) setPicksOwn([]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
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
    // 3D の原子の並び（Bq を除いたもの）→ atoms の添字
    const real = (atoms || []).map((_, i) => i).filter((i) => atoms![i].el !== "Bq");
    const makeClickable = (m: any, v: any) => {
      if (!atoms) return;
      m.setClickable({}, true, (a: any) => {
        const i = real[a.index];
        if (i === undefined) return;
        const cur = picksRef.current;
        // 同じ原子をもう一度押すと外す。5 個目は新しく選び直す
        const next = cur.includes(i) ? cur.filter((x) => x !== i) : cur.length >= 4 ? [i] : [...cur, i];
        setPicksRef.current(next);
      });
      let hover: any = null;
      m.setHoverable({}, true, (a: any) => {
        const i = real[a.index];
        if (i === undefined || hover) return;
        hover = v.addLabel(atomName(atoms, i), { position: { x: a.x, y: a.y, z: a.z }, fontSize: 12, fontColor: "#111",
          backgroundColor: "#FFFFFF", backgroundOpacity: 0.85, borderThickness: 0, inFront: true });
        v.render();
      }, () => {
        if (hover) { v.removeLabel(hover); hover = null; v.render(); }
      });
      v.setHoverDuration?.(80);
    };
    const draw = async () => {
      setBusy(null); // 前の表示の読み込みを途中でやめたとき、その表示を残さない
      overlay.current = { shapes: [], labels: [] };
      v.clear();
      if (mode === "structure") {
        if (!atoms || atoms.length === 0) {
          v.render();
          return;
        }
        const m = v.addModel(toXyz(atoms), "xyz");
        m.setStyle({}, STYLE);
        makeClickable(m, v);
        atoms
          .filter((a) => a.el === "Bq")
          .forEach((a, i) => {
            v.addSphere({ center: { x: a.x, y: a.y, z: a.z }, radius: 0.25, color: "#C2410C", opacity: 0.85 });
            v.addLabel(`Bq${i + 1}`, { position: { x: a.x, y: a.y, z: a.z }, fontSize: 11, backgroundOpacity: 0.6 });
          });
      } else {
        let data = cubeCache.current.get(cubeKey);
        if (!data && mode.startsWith("calc:") && fchk) {
          const [, spin, ks] = mode.split(":");
          setBusy({ text: "fchk を読んでいます", p: null });
          data = await orbitalCube(fchk, spin as "alpha" | "beta", Number(ks), title || fchk.name,
            (phase, p) => !cancelled && setBusy({ text: phase, p }));
          remember(data);
        } else if (!data) {
          const cube = cubes.find((c) => String(c.file_id) === mode);
          if (!cube) return;
          const label = `${cube.short || cube.label} を読み込み中（${(cube.size / 1024 / 1024).toFixed(0)} MB）`;
          setBusy({ text: label, p: 0 });
          data = await api.rawTextProgress(cube.file_id, cube.size, (p) => !cancelled && setBusy({ text: label, p: 0.95 * p }));
          remember(data);
        }
        if (cancelled) return;
        // 等値面を作るあいだ画面が止まるので、先に「表示を準備中」を出してから描く
        setBusy({ text: "等値面を作っています", p: 0.97 });
        await new Promise((r) => setTimeout(r, 30));
        if (cancelled) return;
        const m = v.addModel(data, "cube");
        m.setStyle({}, STYLE);
        makeClickable(m, v);
        v.addVolumetricData(data, "cube", { isoval: ISO, color: POS_COLOR, opacity: 0.8 });
        v.addVolumetricData(data, "cube", { isoval: -ISO, color: NEG_COLOR, opacity: 0.8 });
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
      setDrawn((x) => x + 1);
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
  }, [atoms, mode, labels, cubes, glError, fileKey, title]);

  // 測定の印（選んだ原子の球・点線・値）。視点は動かさずに載せ替える
  useEffect(() => {
    const v = viewer.current;
    if (!v || !atoms) return;
    for (const sh of overlay.current.shapes) v.removeShape(sh);
    for (const lb of overlay.current.labels) v.removeLabel(lb);
    overlay.current = { shapes: [], labels: [] };
    const P = picks.filter((i) => atoms[i]).map((i) => atoms[i]);
    P.forEach((a, k) => {
      overlay.current.shapes.push(v.addSphere({ center: { x: a.x, y: a.y, z: a.z }, radius: 0.42, color: PICK_COLORS[k], opacity: 0.55 }));
      overlay.current.labels.push(v.addLabel(`${k + 1}: ${atomName(atoms, picks[k])}`, {
        position: { x: a.x, y: a.y, z: a.z }, fontSize: 12, fontColor: "#FFFFFF", backgroundColor: PICK_COLORS[k],
        backgroundOpacity: 0.9, borderThickness: 0, inFront: true, alignment: "bottomLeft" }));
    });
    for (let k = 0; k + 1 < P.length; k++) {
      const a = P[k], b = P[k + 1];
      overlay.current.shapes.push(v.addCylinder({ start: { x: a.x, y: a.y, z: a.z }, end: { x: b.x, y: b.y, z: b.z },
        radius: 0.05, color: "#F59F00", dashed: true, fromCap: 1, toCap: 1 }));
      overlay.current.labels.push(v.addLabel(`${dist(a, b).toFixed(3)} Å`, {
        position: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, z: (a.z + b.z) / 2 }, fontSize: 13, fontColor: "#111",
        backgroundColor: "#FFF3BF", backgroundOpacity: 0.95, borderThickness: 1, borderColor: "#F59F00", inFront: true }));
    }
    v.render();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [picks.join(","), drawn]);

  // 最大化：大きさが変わったら描き直す・Esc で戻る
  useEffect(() => {
    const v = viewer.current;
    if (v) setTimeout(() => { v.resize(); v.render(); }, 30);
    if (!full) {
      if (document.fullscreenElement && document.fullscreenElement === wrap.current) document.exitFullscreen().catch(() => {});
      return;
    }
    // ブラウザの全画面にもする（タブやアドレス欄も隠す）。できなければ画面いっぱいの重ね表示のまま
    wrap.current?.requestFullscreen?.().catch(() => {});
    const onFs = () => {
      if (!document.fullscreenElement) setFull(false);
      else setTimeout(() => { v?.resize(); v?.render(); }, 30);
    };
    document.addEventListener("fullscreenchange", onFs);
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.removeEventListener("fullscreenchange", onFs); document.body.style.overflow = ""; };
  }, [full]);

  const [msg, setMsg] = useState<{ text: string; err?: boolean; long?: boolean } | null>(null);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(null), msg.err || msg.long ? 8000 : 3000);
    return () => clearTimeout(t);
  }, [msg]);

  /** 今の表示の名前（ファイル名用）：構造なら「構造」、軌道なら HOMO などのボタン名 */
  const modeName = () => {
    if (mode === "structure") return "構造";
    if (mode.startsWith("calc:") && head) {
      const [, spin, ks] = mode.split(":");
      return moName(head, spin as "alpha" | "beta", Number(ks));
    }
    const c = cubes.find((x) => String(x.file_id) === mode);
    return c ? c.short || c.label.replace(/（.*）/, "") : "軌道";
  };

  const [done, markDone] = useDone();
  // 画面の見たまま（向き・拡大）を白地の画像にしてコピー
  const copyView = () => {
    const v = viewer.current;
    if (!v) return;
    const png = new Promise<Blob>((resolve, reject) => {
      try {
        v.setBackgroundColor(0xffffff, 1);
        v.render();
        const url = v.pngURI();
        v.setBackgroundColor(0xeef0f2, 1);
        v.render();
        resolve(dataUrlToBlob(url));
      } catch (e) {
        reject(e);
      }
    });
    copyImage(png)
      .then(() => { markDone("img"); setMsg({ text: "見えている向きのまま画像をコピーしました。Word で Ctrl+V（最大化してからコピーすると大きな画像になります）" }); })
      .catch((e) => setMsg({ text: `コピーできませんでした：${String((e as Error).message || e)}`, err: true }));
  };

  /** 見えている向きの 3D モデル：構造（＋表示中の軌道の等値面 ±0.02） */
  const scene = () => {
    const real = (atoms || []).filter((a) => a.el !== "Bq").map((a) => [a.el, a.x, a.y, a.z] as [string, number, number, number]);
    const cube = mode === "structure" ? null : cubeCache.current.get(cubeKey);
    if (mode !== "structure" && !cube) throw new Error("軌道の表示が終わってからもう一度押してください");
    const sc = structureScene(real, cube, viewer.current?.getView?.());
    if (sc.empty) throw new Error("構造がありません");
    return sc;
  };

  // 回せる 3D モデルのままコピー。作るのに時間がかかって、ブラウザが「押した直後」と見なさなくなったときは、
  // 作ったものを控えておいて、もう一度押してもらう（そのあいだに向きや表示を変えたら作り直す）
  const [copying, setCopying] = useState(false);
  const ready = useRef<{ key: string; atoms: Atom[] | null; html: string } | null>(null);
  const copy3d = async () => {
    const name = `${title || source || "structure"} ${modeName()}`;
    const key = JSON.stringify([cubeKey, name, viewer.current?.getView?.()]);
    setCopying(true);
    setMsg(null);
    try {
      const kept = ready.current?.key === key && ready.current.atoms === atoms ? ready.current.html : null;
      if (!kept) await new Promise((r) => setTimeout(r, 30)); // 「コピー中…」を先に出す
      const html = kept || await structureHtml(scene(), name);
      if (copyHtml(html, name)) {
        ready.current = null;
        markDone("3d");
        setMsg({ text: "見えている向きのまま、回せる 3D モデルをコピーしました。Word の文書で Ctrl+V を押してください", long: true });
      } else {
        ready.current = { key, atoms, html };
        setMsg({ text: "準備ができました。もう一度「回せる構造をコピー」を押してください", long: true });
      }
    } catch (e) {
      setMsg({ text: `コピーできませんでした：${String((e as Error).message || e)}`, err: true });
    } finally { setCopying(false); }
  };

  const saveGlb = () => {
    try {
      const bytes = scene().toGlb();
      downloadBytes(bytes, `${safeName(title || source || "structure")}_${safeName(modeName())}.glb`);
      setMsg({ text: "3D モデル（.glb）を保存しました。Word の「挿入 → 3D モデル → このデバイス」で読み込むと、文書の中で回せます" });
    } catch (e) {
      setMsg({ text: `3D モデルを作れませんでした：${String((e as Error).message || e)}`, err: true });
    }
  };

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
    <div ref={wrap} className={`viewer-wrap ${full ? "viewer-full" : ""}`} role={full ? "dialog" : undefined} aria-modal={full || undefined} aria-label={full ? "3D 構造（最大化）" : undefined}>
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
        <button type="button" onClick={copyView} disabled={!!busy || (!atoms && mode === "structure")}
          title="見えている向きのまま、白地の画像としてコピーします。Word・PowerPoint で Ctrl+V"><DoneLabel on={done === "img"}>画像をコピー</DoneLabel></button>
        <button type="button" onClick={copy3d} disabled={copying || !!busy || (!atoms && mode === "structure")}
          title="構造（軌道を表示中なら等値面も）を、見えている向きのまま、マウスで回せる 3D モデルとしてコピーします。貼りたい Word の文書で Ctrl+V を押すだけです">
          <DoneLabel on={done === "3d"}>{copying ? "コピー中…" : "回せる構造をコピー"}</DoneLabel>
        </button>
        <button type="button" onClick={saveGlb} disabled={!!busy || (!atoms && mode === "structure")}
          title="構造（軌道を表示中なら等値面も）を、見えている向きのまま 3D モデル（.glb）で保存します。Word の「挿入 → 3D モデル」で、文書の中でマウスで回せます">3D (.glb)</button>
        {source && <span className="viewer-src">{source}</span>}
        <button type="button" className="viewer-max" onClick={() => setFull(!full)} title={full ? "元の大きさに戻す（Esc）" : "画面いっぱいに表示"}>
          {full ? "元に戻す（Esc）" : "⛶ 最大化"}
        </button>
      </div>
      {msg && <div className={`viewer-msg small ${msg.err ? "err" : ""}`} role="status">{msg.text}</div>}
      {atoms && atoms.length > 0 && (
        <div className="measure" aria-live="polite">
          {picks.length === 0 ? (
            <span className="muted small">原子をクリックすると、2 個で距離、3 個で角度、4 個で二面角が出ます（もう一度クリックで外す）</span>
          ) : (
            <>
              {measurements(atoms, picks).map((m, k) => (
                <span key={k} className="measure-item"><span className="measure-kind">{m.kind}</span> <span className="mono">{m.label}</span> <b className="mono">{m.value}</b></span>
              ))}
              {picks.length === 1 && <span className="measure-item"><span className="mono">{atomName(atoms, picks[0])}</span> <span className="muted small">を選択中。もう 1 つ選ぶと距離が出ます</span></span>}
              <button type="button" className="measure-clear" onClick={() => setPicks([])}>選択を消す</button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
