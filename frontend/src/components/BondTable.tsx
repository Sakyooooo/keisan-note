import { useMemo, useState } from "react";
import { Atom } from "../api";
import { atomName, findBonds, isMetal } from "./geom";

/**
 * 詳細ページの「結合長」。金属まわり（配位している原子と、近くにあるだけの弱い接触）を先に出し、
 * すべての結合は折りたたみの中に。行をクリックすると 3D 表示でその 2 原子を選ぶ。
 */
export default function BondTable({ atoms, picks, onPick }: { atoms: Atom[]; picks: number[]; onPick: (p: number[]) => void }) {
  const bonds = useMemo(() => findBonds(atoms), [atoms]);
  const [q, setQ] = useState("");
  const [showCH, setShowCH] = useState(false);
  const metals = atoms.map((a, i) => i).filter((i) => isMetal(atoms[i].el));
  const name = (i: number) => atomName(atoms, i);
  const sel = new Set(picks.length === 2 ? [picks.join(",")] : []);
  const isSel = (i: number, j: number) => sel.has(`${i},${j}`) || sel.has(`${j},${i}`);

  const row = (i: number, j: number, d: number, weak: boolean, k: string) => (
    <tr key={k} className={`${weak ? "weak" : ""} ${isSel(i, j) ? "sel" : ""}`} onClick={() => onPick([i, j])} title="クリックで 3D 表示に印をつける">
      <td className="mono">{name(i)}</td>
      <td className="mono">{name(j)}</td>
      <td className="mono num">{d.toFixed(3)}</td>
      <td className="small">{weak ? "弱い接触（配位していない）" : ""}</td>
    </tr>
  );

  const terms = q.trim().split(/[\s,、]+/).filter(Boolean).map((t) => t.toLowerCase());
  const match = (i: number, j: number) => {
    if (!terms.length) return true;
    const ni = name(i).toLowerCase(), nj = name(j).toLowerCase();
    // 「W77」は番号まで一致、「W」のように元素だけなら元素で一致。2 語なら両方
    const hit = (t: string, n: string) => (/\d/.test(t) ? n === t : n.replace(/\d+$/, "") === t);
    return terms.every((t) => hit(t, ni) || hit(t, nj));
  };
  const all = bonds.filter((b) => !b.weak && (showCH || !((atoms[b.i].el === "H" && atoms[b.j].el === "C") || (atoms[b.i].el === "C" && atoms[b.j].el === "H"))) && match(b.i, b.j));

  return (
    <section className="pad bonds">
      <div className="label">結合長（Å）</div>
      {metals.map((m) => {
        const around = bonds.filter((b) => b.i === m || b.j === m).map((b) => ({ o: b.i === m ? b.j : b.i, d: b.d, weak: b.weak }))
          .sort((a, b) => a.d - b.d);
        if (!around.length) return null;
        return (
          <table key={m} className="bond-table">
            <caption className="small"><b className="mono">{name(m)}</b> のまわり（配位 {around.filter((x) => !x.weak).length}・弱い接触 {around.filter((x) => x.weak).length}）</caption>
            <tbody>{around.map((x, k) => row(m, x.o, x.d, x.weak, `${m}-${k}`))}</tbody>
          </table>
        );
      })}
      <details className="bond-all">
        <summary>すべての結合（{bonds.filter((b) => !b.weak).length} 本）</summary>
        <div className="bond-filter">
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="原子で絞る（例：C4、W77 C、N）" aria-label="原子で絞る" />
          <label className="small"><input type="checkbox" checked={showCH} onChange={(e) => setShowCH(e.target.checked)} /> C–H も表示</label>
        </div>
        <table className="bond-table">
          <thead><tr><th>原子</th><th>原子</th><th>距離</th><th></th></tr></thead>
          <tbody>{all.map((b, k) => row(b.i, b.j, b.d, b.weak, `a${k}`))}</tbody>
        </table>
        {all.length === 0 && <p className="muted small">当てはまる結合がありません</p>}
      </details>
      {metals.length > 0 && <p className="muted small">金属–原子は共有結合半径の和の 1.15 倍までを配位、1.3 倍までを弱い接触としています（W–C なら 2.74 Å / 3.09 Å）。</p>}
    </section>
  );
}
