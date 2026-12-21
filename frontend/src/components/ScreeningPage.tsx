import { useEffect, useState } from "react";
import { api, AutoSystem } from "../api";
import ScreeningTables from "./ScreeningTable";

/** スクリーニング（出発状態 → TS の1段だけの反応）の一覧。フォルダごとに1つの表。 */
export default function ScreeningPage({ onOpenCalc, onDiagram }: {
  onOpenCalc: (id: number) => void;
  onDiagram: (s: AutoSystem) => void;
}) {
  const [auto, setAuto] = useState<AutoSystem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.auto().then((a) => setAuto(a.filter((x) => !x.hidden))).catch((e) => setErr(String((e as Error)?.message || e)));
  }, []);
  if (err) return <p className="pad warn-text">探す途中でエラーになりました：{err}</p>;
  if (auto === null) return <p className="pad muted">計算の組み合わせを探しています…（計算の数が多いと十数秒かかります）</p>;
  const n = auto.filter((a) => a.screen).length;
  return (
    <div className="screen-page">
      {n === 0 ? (
        <section className="card">
          <p className="pad muted">
            出発状態（錯体＋基質）から TS へ1段だけの反応はまだ見つかっていません。
            同じ条件で、出発錯体・基質・TS・出ていく分子がそろうと、ここに ΔG‡ の表が出ます。
          </p>
        </section>
      ) : (
        <ScreeningTables systems={auto} onOpenCalc={onOpenCalc} onDiagram={onDiagram} />
      )}
    </div>
  );
}
