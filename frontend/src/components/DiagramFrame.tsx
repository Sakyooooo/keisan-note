import { ReactNode, useEffect, useRef, useState } from "react";
import { DiagramResult } from "../api";
import { downloadPng, downloadSvg, svgToPng } from "./EnergyDiagram";
import { copyImage, diagramGlb } from "./export3d";
import { downloadBytes } from "./glb";
import { View } from "./molview";

/** エネルギー図のまわり：全画面表示と、Word に貼るための書き出し（画像のコピー・SVG・PNG・3D モデル .glb） */
export default function DiagramFrame({ res, svgRef, fname, views, showH, structs, children }: {
  res: DiagramResult; svgRef: React.RefObject<SVGSVGElement>; fname: string;
  views: (Record<string, View> | undefined)[]; showH: boolean; structs: boolean; children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  // full：ブラウザの全画面（Fullscreen API）。使えないときは画面いっぱいの重ね表示（"css"）
  const [full, setFull] = useState<false | "api" | "css">(false);
  const [msg, setMsg] = useState<{ text: string; err?: boolean } | null>(null);

  useEffect(() => {
    const onChange = () => { if (!document.fullscreenElement) setFull((f) => (f === "api" ? false : f)); };
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);
  useEffect(() => {
    if (!full) return;
    // ブラウザの全画面は Esc でブラウザが戻すが、念のためこちらでも戻す
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      setFull(false);
    };
    window.addEventListener("keydown", onKey);
    if (full === "css") document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [full]);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(null), msg.err ? 8000 : 3000);
    return () => clearTimeout(t);
  }, [msg]);

  const toggleFull = async () => {
    if (full === "api") { await document.exitFullscreen().catch(() => {}); setFull(false); return; }
    if (full === "css") { setFull(false); return; }
    const el = box.current;
    if (el && el.requestFullscreen) {
      try { await el.requestFullscreen(); setFull("api"); return; } catch { /* 下の重ね表示にする */ }
    }
    setFull("css");
  };

  const copy = () => {
    const svg = svgRef.current;
    if (!svg) return;
    copyImage(svgToPng(svg, 3))
      .then(() => setMsg({ text: "図を画像としてコピーしました。Word で Ctrl+V で貼り付けられます" }))
      .catch((e) => setMsg({ text: `コピーできませんでした：${String((e as Error).message || e)}`, err: true }));
  };

  const hasMol = structs && res.states.some((s) => s.structures && s.structures.length);
  const glb = (which: number | null) => {
    try {
      const bytes = diagramGlb(res, views, showH, which);
      const label = which === null ? "全段" : (res.states[which].label || `段${which + 1}`).replace(/[\\/:*?"<>|\s]+/g, "_");
      downloadBytes(bytes, `${fname}_${label}.glb`);
      setMsg({ text: "3D モデル（.glb）を保存しました。Word の「挿入 → 3D モデル → このデバイス」で読み込むと、文書の中で回せます" });
    } catch (e) {
      setMsg({ text: `3D モデルを作れませんでした：${String((e as Error).message || e)}`, err: true });
    }
  };

  return (
    <div ref={box} className={`ediag-frame ${full ? "ediag-full" : ""}`} role={full ? "dialog" : undefined} aria-label={full ? "エネルギー図（全画面）" : undefined}>
      <div className="ediag-bar">
        <button type="button" onClick={toggleFull} title={full ? "元の大きさに戻す（Esc）" : "図を画面いっぱいに表示します（Esc で戻る）"}>
          {full ? "全画面を終了（Esc）" : "⛶ 全画面"}
        </button>
        <span className="ediag-sep" aria-hidden="true" />
        <span className="muted small">Word に貼る：</span>
        <button type="button" onClick={copy} title="図を高解像度の画像（PNG）としてコピーします。Word・PowerPoint で Ctrl+V">画像をコピー</button>
        <button type="button" onClick={() => svgRef.current && downloadSvg(svgRef.current, fname)}
          title="拡大しても荒れない図（SVG）を保存します。Word の「挿入 → 画像」で入れられます">SVG</button>
        <button type="button" onClick={() => svgRef.current && downloadPng(svgRef.current, fname)} title="画像（PNG）を保存します">PNG</button>
        {hasMol && (
          <select value="" onChange={(e) => { const v = e.target.value; e.target.value = ""; if (v) glb(v === "all" ? null : Number(v)); }}
            aria-label="構造を 3D モデル（.glb）で保存" title="各段の構造を、図と同じ向きで 3D モデル（.glb）にします。Word の「挿入 → 3D モデル」で、文書の中でマウスで回せます">
            <option value="">構造を 3D (.glb) で保存…</option>
            <option value="all">すべての段（横に並べる）</option>
            {res.states.map((s, i) => (s.structures?.length ? <option key={i} value={i}>{s.label || `段 ${i + 1}`}</option> : null))}
          </select>
        )}
        {msg && <span className={`ediag-msg small ${msg.err ? "err" : ""}`} role="status">{msg.text}</span>}
      </div>
      <div className="ediag-body">{children}</div>
    </div>
  );
}
