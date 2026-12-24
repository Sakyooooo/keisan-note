import { useEffect, useRef, useState } from "react";
import { Label, markOf, MARKS } from "../labels";

/** 目印の丸 */
export function MarkDot({ mark }: { mark?: string }) {
  const m = markOf(mark);
  if (!m) return null;
  return <span className="mark-dot" style={{ background: m.color }} title={`目印：${m.label}`} aria-label={`目印 ${m.label}`} />;
}

/** 自分の名前と目印を付けるボタン（押すと小さな入力欄が開く）。元の名前・ファイルは変えない */
export default function LabelEdit({ value, original, onSave, what = "分子" }: {
  value?: Label; original: string; what?: string;
  onSave: (l: Label) => void;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(value?.name || "");
  const [mark, setMark] = useState(value?.mark || "");
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setName(value?.name || "");
    setMark(value?.mark || "");
    setTimeout(() => input.current?.focus(), 0);
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const done = (l: Label) => { onSave(l); setOpen(false); };
  const has = !!(value?.name || value?.mark);

  return (
    <span className="label-edit" ref={box} onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <button type="button" className={`label-btn ${has ? "has" : ""}`} aria-expanded={open}
        title={`この${what}に自分の名前・目印を付ける（ファイルやフォルダの名前は変わりません）`}
        aria-label={`${original} に名前・目印を付ける`}
        onClick={() => setOpen((o) => !o)}>✎</button>
      {open && (
        <div className="label-pop" role="dialog" aria-label="名前と目印"
          onKeyDown={(e) => {
            // Enter で保存（色のボタンにいるときも）、Esc でやめる
            if (e.nativeEvent.isComposing) return; // かな漢字変換の確定・取り消し
            if (e.key === "Enter" && !(e.target as HTMLElement).closest(".label-actions")) { e.preventDefault(); done({ name, mark }); }
            if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
          }}>
          <div className="small muted">元の名前：<span className="mono">{original}</span></div>
          <input ref={input} type="text" value={name} maxLength={60} placeholder="自分の名前（空なら元の名前）"
            onChange={(e) => setName(e.target.value)} />
          <div className="mark-pick" role="radiogroup" aria-label="目印の色">
            {MARKS.map((m) => (
              <button key={m.id} type="button" role="radio" aria-checked={mark === m.id} aria-label={m.label} title={m.label}
                className={`mark-sw ${mark === m.id ? "on" : ""}`} style={{ background: m.color }}
                onClick={() => setMark(mark === m.id ? "" : m.id)} />
            ))}
            <button type="button" className={`mark-sw none ${mark ? "" : "on"}`} role="radio" aria-checked={!mark}
              title="目印なし" aria-label="目印なし" onClick={() => setMark("")}>×</button>
          </div>
          <div className="row-wrap label-actions">
            <button type="button" className="primary" onClick={() => done({ name, mark })}>保存</button>
            {has && <button type="button" onClick={() => done({})}>消す</button>}
            <button type="button" onClick={() => setOpen(false)}>やめる</button>
          </div>
          <div className="small muted">この PC（ブラウザ版はこのブラウザ）の索引にだけ保存します。</div>
        </div>
      )}
    </span>
  );
}
