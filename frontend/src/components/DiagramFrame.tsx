import { ReactNode, useEffect, useRef, useState } from "react";
import { DiagramResult } from "../api";
import { IS_WEB } from "../web/host";
import { diagramHeight, DIAGRAM_W, diagramRows, diagramWidth, downloadPng, downloadSvg, svgToPng, ViewBox } from "./EnergyDiagram";
import { copyHtml, diagramDocx, diagramHtml, DOCX_TYPE } from "./docx3d";
import { copyImage, diagramGlb } from "./export3d";
import { downloadBytes } from "./glb";
import { View } from "./molview";

/** エネルギー図のまわり：全画面表示と、Word に貼るための書き出し（画像のコピー・SVG・PNG・3D モデル .glb） */
export default function DiagramFrame({ res, svgRef, fname, views, showH, structs, rows: wantRows, onRows, children }: {
  res: DiagramResult; svgRef: React.RefObject<SVGSVGElement>; fname: string;
  views: (Record<string, View> | undefined)[]; showH: boolean; structs: boolean;
  /** 図を上下に分ける数（1 か 2。なければ段の数で決める）と、選び直したとき */
  rows?: number; onRows: (n: number) => void;
  /** 図を描く関数。width（横幅）・height（高さ）・view（拡大の範囲）を受け取る */
  children: (o: { width: number; height: number; rows: number; view: ViewBox | null }) => ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  // full：ブラウザの全画面（Fullscreen API）。使えないときは画面いっぱいの重ね表示（"css"）
  const [full, setFull] = useState<false | "api" | "css">(false);
  const [msg, setMsg] = useState<{ text: string; err?: boolean; long?: boolean } | null>(null);
  // 全画面での図の横幅（画面の縦横比に合わせる）と拡大（倍率と中心。図の単位）
  const rows = diagramRows(res, wantRows);
  const baseH = diagramHeight(res, structs, rows);
  const [bodySize, setBodySize] = useState<{ w: number; h: number } | null>(null);
  const [zoom, setZoom] = useState<{ s: number; cx: number; cy: number }>({ s: 1, cx: 0, cy: 0 });
  const baseW = diagramWidth(res, rows);
  const width = full && bodySize && bodySize.h > 0
    ? Math.max(baseW, Math.min(DIAGRAM_W * 3, Math.round((baseH * bodySize.w) / bodySize.h)))
    : baseW;
  // 段が多くて横長になる図は、画面の縦が余らないように高さを伸ばす
  const H = full && bodySize && bodySize.w > 0 ? Math.max(baseH, Math.floor((width * bodySize.h) / bodySize.w)) : baseH;
  // 段が多い図は、縮めずに横スクロールで見せる（全画面では全体を収める）
  const wide = !full && rows === 1 && baseW > DIAGRAM_W ? (baseW / DIAGRAM_W) * 100 : null;
  const clampView = (s: number, cx: number, cy: number): ViewBox | null => {
    if (s <= 1.0001) return null;
    const w = width / s, h = H / s;
    const x = Math.max(0, Math.min(width - w, cx - w / 2));
    const y = Math.max(0, Math.min(H - h, cy - h / 2));
    return { x, y, w, h };
  };
  const view = full ? clampView(zoom.s, zoom.cx, zoom.cy) : null;
  // 全画面を出入りしたら拡大を戻す
  useEffect(() => { setZoom({ s: 1, cx: width / 2, cy: H / 2 }); }, [full]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!full || !body.current) return;
    const el = body.current;
    const ro = new ResizeObserver(() => setBodySize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, [full]);

  /** 画面の位置（clientX, clientY）→ 図の座標 */
  const toDiagram = (cx: number, cy: number) => {
    const svg = svgRef.current;
    if (!svg) return null;
    const pt = svg.createSVGPoint();
    pt.x = cx; pt.y = cy;
    const m = svg.getScreenCTM();
    if (!m) return null;
    const p = pt.matrixTransform(m.inverse());
    return { x: p.x, y: p.y };
  };
  const cur = () => view || { x: 0, y: 0, w: width, h: H };
  const zoomAt = (factor: number, at?: { x: number; y: number } | null) => {
    setZoom((z) => {
      const s = Math.max(1, Math.min(8, z.s * factor));
      const v = clampView(z.s, z.cx, z.cy) || { x: 0, y: 0, w: width, h: H };
      const p = at || { x: v.x + v.w / 2, y: v.y + v.h / 2 };
      // 指した点が画面の同じ場所に残るように中心をずらす
      const nw = width / s, nh = H / s;
      const fx = (p.x - v.x) / v.w, fy = (p.y - v.y) / v.h;
      const nv = clampView(s, p.x - fx * nw + nw / 2, p.y - fy * nh + nh / 2);
      return nv ? { s, cx: nv.x + nv.w / 2, cy: nv.y + nv.h / 2 } : { s: 1, cx: width / 2, cy: H / 2 };
    });
  };
  // ホイールで拡大・縮小（全画面のときだけ。ページのスクロールは止める）
  useEffect(() => {
    const el = body.current;
    if (!full || !el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoomAt(Math.exp(-e.deltaY * 0.0015), toDiagram(e.clientX, e.clientY));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }); // 毎回つなぎ直す（width・view が変わるため）
  // 背景のドラッグで移動（構造の上のドラッグは回転なので、そちらが先に受け取る）
  const pan = useRef<{ x0: number; y0: number; cx: number; cy: number; k: number } | null>(null);
  const onDown = (e: React.PointerEvent) => {
    if (!full || zoom.s <= 1 || e.defaultPrevented || e.button !== 0) return;
    const r = svgRef.current?.getBoundingClientRect();
    const v = cur();
    if (!r) return;
    // meet で縮めて表示しているので、縦横で小さいほうの比率
    const k = Math.max(v.w / r.width, v.h / r.height);
    pan.current = { x0: e.clientX, y0: e.clientY, cx: v.x + v.w / 2, cy: v.y + v.h / 2, k };
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
  };
  const onMove = (e: React.PointerEvent) => {
    const p = pan.current;
    if (!p) return;
    const nv = clampView(zoom.s, p.cx - (e.clientX - p.x0) * p.k, p.cy - (e.clientY - p.y0) * p.k);
    if (nv) setZoom({ s: zoom.s, cx: nv.x + nv.w / 2, cy: nv.y + nv.h / 2 });
  };
  const onUp = () => { pan.current = null; };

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
    const t = setTimeout(() => setMsg(null), msg.err || msg.long ? 10000 : 3000);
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
  const [busy, setBusy] = useState<false | "copy" | "save">(false);
  // パソコン版（Windows）では、Word に頼んで「コピーした状態」にできる
  const [wordCopy, setWordCopy] = useState(false);
  useEffect(() => {
    if (IS_WEB) return;
    fetch("/api/word").then((r) => (r.ok ? r.json() : null)).then((j) => setWordCopy(!!j?.available)).catch(() => {});
  }, []);
  // 作るのに時間がかかって、ブラウザが「押した直後」と見なさなくなったときに、もう一度押してもらうための控え
  const ready = useRef<string | null>(null);
  const copyWeb = async () => {
    const svg = svgRef.current;
    if (!svg) return;
    setBusy("copy");
    try {
      const html = ready.current || await diagramHtml(svg, res, views, showH, 16, new Uint8Array(await (await svgToPng(svg, 2)).arrayBuffer()));
      if (copyHtml(html, fname)) {
        ready.current = null;
        setMsg({ text: "コピーしました。貼りたい Word の文書で Ctrl+V を押してください", long: true });
      } else {
        ready.current = html;
        setMsg({ text: "準備ができました。もう一度「回せる図をコピー」を押してください", long: true });
      }
    } catch (e) {
      setMsg({ text: `コピーできませんでした：${String((e as Error).message || e)}`, err: true });
    } finally { setBusy(false); }
  };
  useEffect(() => { ready.current = null; }, [res, views, showH]);
  const copy3d = async () => {
    if (!wordCopy) return copyWeb();
    const svg = svgRef.current;
    if (!svg) return;
    setBusy("copy");
    try {
      const bytes = await diagramDocx(svg, res, views, showH);
      const r = await fetch("/api/word/copy", { method: "POST", headers: { "Content-Type": DOCX_TYPE }, body: bytes });
      const j = await r.json().catch(() => null);
      if (!r.ok) throw new Error(j?.detail || `エラー ${r.status}`);
      setMsg({ text: j.word === "started" ? "コピーしました。いま開いた Word で Ctrl+V を押すと貼れます" : "コピーしました。貼りたい Word の文書で Ctrl+V を押してください", long: true });
    } catch (e) {
      setMsg({ text: `コピーできませんでした：${String((e as Error).message || e)}`, err: true });
    } finally { setBusy(false); }
  };
  const docx = async () => {
    const svg = svgRef.current;
    if (!svg) return;
    setBusy("save");
    try {
      downloadBytes(await diagramDocx(svg, res, views, showH), `${fname}_3D.docx`, DOCX_TYPE);
      setMsg({ text: "Word ファイルを保存しました。開いて Ctrl+A → Ctrl+C でコピーし、貼りたい文書で Ctrl+V", long: true });
    } catch (e) {
      setMsg({ text: `Word ファイルを作れませんでした：${String((e as Error).message || e)}`, err: true });
    } finally { setBusy(false); }
  };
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
    <div ref={box} data-tour="cmp-diagram" className={`ediag-frame ${full ? "ediag-full" : ""}`} role={full ? "dialog" : undefined} aria-label={full ? "エネルギー図（全画面）" : undefined}>
      <div className="ediag-bar">
        <button type="button" onClick={toggleFull} title={full ? "元の大きさに戻す（Esc）" : "図を画面いっぱいに表示します（Esc で戻る）"}>
          {full ? "全画面を終了（Esc）" : "⛶ 全画面"}
        </button>
        {res.states.length >= 5 && (
          <span className="seg" role="group" aria-label="図の分け方">
            <button type="button" className={rows === 1 ? "on" : ""} aria-pressed={rows === 1} onClick={() => onRows(1)} title="図を分けずに横へ並べます">1 段</button>
            <button type="button" className={rows === 2 ? "on" : ""} aria-pressed={rows === 2} onClick={() => onRows(2)} title="図を上下 2 つに分けます。下は上の最後の段から続きます">上下 2 段</button>
          </span>
        )}
        <span className="ediag-sep" aria-hidden="true" />
        <span className="muted small">Word に貼る：</span>
        <button type="button" onClick={copy} title="図を高解像度の画像（PNG）としてコピーします。Word・PowerPoint で Ctrl+V">画像をコピー</button>
        <button type="button" onClick={() => svgRef.current && downloadSvg(svgRef.current, fname)}
          title="拡大しても荒れない図（SVG）を保存します。Word の「挿入 → 画像」で入れられます">SVG</button>
        <button type="button" onClick={() => svgRef.current && downloadPng(svgRef.current, fname)} title="画像（PNG）を保存します">PNG</button>
        {hasMol && (
          <button type="button" onClick={copy3d} disabled={!!busy} title="構造をマウスで回せる 3D モデルのまま、エネルギー図をコピーします。貼りたい Word の文書で Ctrl+V を押すだけです（コピーには Word を使います）">
            {busy === "copy" ? "コピー中…" : "回せる図をコピー"}
          </button>
        )}
        {hasMol && (
          <button type="button" onClick={docx} disabled={!!busy} title="エネルギー図を Word ファイルにします。構造は 1 つずつ 3D モデルなので、Word の中でマウスで回せます。開いて全部を選んでコピーすれば、ほかの文書にも貼れます">
            {busy === "save" ? "作成中…" : "構造を回せる図 (.docx)"}
          </button>
        )}
        {hasMol && (
          <select value="" onChange={(e) => { const v = e.target.value; e.target.value = ""; if (v) glb(v === "all" ? null : Number(v)); }}
            aria-label="構造を 3D モデル（.glb）で保存" title="各段の構造を、図と同じ向きで 3D モデル（.glb）にします。Word の「挿入 → 3D モデル」で、文書の中でマウスで回せます">
            <option value="">構造を 3D (.glb) で保存…</option>
            <option value="all">すべての段（横に並べる）</option>
            {res.states.map((s, i) => (s.structures?.length ? <option key={i} value={i}>{s.label || `段 ${i + 1}`}</option> : null))}
          </select>
        )}
        {full && (
          <>
            <span className="ediag-sep" aria-hidden="true" />
            <span className="seg" role="group" aria-label="拡大">
              <button type="button" onClick={() => zoomAt(1 / 1.25)} disabled={zoom.s <= 1} title="縮小">−</button>
              <button type="button" onClick={() => setZoom({ s: 1, cx: width / 2, cy: H / 2 })} title="全体を表示">{Math.round(zoom.s * 100)}%</button>
              <button type="button" onClick={() => zoomAt(1.25)} disabled={zoom.s >= 8} title="拡大">＋</button>
            </span>
            <span className="muted small">ホイールで拡大・縮小、拡大中は背景をドラッグで移動</span>
          </>
        )}
        {wide && <span className="muted small">横にスクロールして見られます</span>}
        {msg && <span className={`ediag-msg small ${msg.err ? "err" : ""}`} role="status">{msg.text}</span>}
      </div>
      <div className={`ediag-body ${full && zoom.s > 1 ? "pannable" : ""} ${wide ? "ediag-scroll" : ""} ${pan.current ? "panning" : ""}`} ref={body}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
        onDoubleClick={(e) => { if (full && !e.defaultPrevented && (e.target as Element).closest("g[style]") === null) setZoom({ s: 1, cx: width / 2, cy: H / 2 }); }}>
        {wide ? <div style={{ width: `${wide}%` }}>{children({ width, height: H, rows, view })}</div> : children({ width, height: H, rows, view })}
      </div>
    </div>
  );
}
