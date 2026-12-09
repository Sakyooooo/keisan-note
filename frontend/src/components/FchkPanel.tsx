import { useEffect, useState } from "react";
import { api, FchkInfo, FchkResult } from "../api";
import { bytes } from "../format";

/** ORCA の計算を .fchk に変換する欄（orca_2mkl → Multiwfn）。ブラウザ版はコマンドの表示だけ。 */
export default function FchkPanel({ calcId }: { calcId: number }) {
  const [info, setInfo] = useState<FchkInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<FchkResult | null>(null);
  const [showSet, setShowSet] = useState(false);
  const [paths, setPaths] = useState({ orca_2mkl_path: "", multiwfn_path: "", fchk_out_dir: "" });
  const [err, setErr] = useState<string | null>(null);

  const load = () => api.fchkInfo(calcId).then(setInfo).catch((e) => setErr(String(e.message || e)));
  useEffect(() => {
    setInfo(null);
    setRes(null);
    setErr(null);
    load();
    api.settings().then((s) => setPaths({ orca_2mkl_path: s.orca_2mkl_path || "", multiwfn_path: s.multiwfn_path || "", fchk_out_dir: s.fchk_out_dir || "" })).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calcId]);

  if (err) return null;
  if (!info) return null;

  const src = info.molden || info.gbw;
  const t = info.tools;
  const needMkl = !info.molden;
  const ready = info.local && !!src && !!t?.multiwfn && (!needMkl || !!t?.orca_2mkl);

  const run = async () => {
    setBusy(true);
    setRes(null);
    try {
      setRes(await api.fchkRun(calcId));
      await load();
    } catch (e) {
      setRes({ ok: false, message: String((e as Error).message || e) });
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    await api.saveSettings(paths);
    setShowSet(false);
    await load();
  };

  return (
    <section className="pad">
      <div className="label">.fchk に変換（GaussView で開く用）</div>
      <p className="small muted">
        orca_2mkl で {info.name}.molden.input を作り、Multiwfn で .fch にして {info.name}.fchk として保存します。
        計算フォルダには何も書きません。
      </p>
      <div className="small">
        元のファイル：
        {src ? (
          <span className="mono">
            {src.name} <span className="muted">{bytes(src.size)}</span>
          </span>
        ) : (
          <span className="warn-text">
            .gbw も .molden.input も手元にありません。SQUID で <code className="mono">{info.commands.squid}</code> を実行して{" "}
            {info.name}.molden.input を取ってきてください（.gbw より小さく、そのまま変換できます）。
          </span>
        )}
      </div>

      {info.local ? (
        <>
          <div className="small">
            ツール：
            <span className={t?.orca_2mkl ? "" : needMkl ? "warn-text" : "muted"}>
              orca_2mkl {t?.orca_2mkl ? "✓" : needMkl ? "が見つかりません" : "（不要：.molden.input があります）"}
            </span>

            <span className={t?.multiwfn ? "" : "warn-text"}>Multiwfn {t?.multiwfn ? "✓" : "が見つかりません"}</span>
            　<button type="button" className="mini" onClick={() => setShowSet(!showSet)}>ツールの場所・保存先</button>
          </div>
          {!t?.multiwfn && (
            <p className="small muted">
              Multiwfn は無料です（sobereva.com/multiwfn から Windows 版の zip を入れて展開）。展開したフォルダの Multiwfn.exe
              （あれば Multiwfn_noGUI.exe）を「ツールの場所」に指定してください。
            </p>
          )}
          {needMkl && src && !t?.orca_2mkl && (
            <p className="small muted">
              orca_2mkl は ORCA に付いています。PC に ORCA を入れていなければ、SQUID で <code className="mono">{info.commands.squid}</code>{" "}
              を実行し、できた {info.name}.molden.input をこのフォルダに取ってくれば、Multiwfn だけで変換できます。.gbw を作った ORCA と同じ版の orca_2mkl が必要です。
            </p>
          )}
          {showSet && (
            <div className="small fchk-set">
              <label>
                orca_2mkl.exe
                <input value={paths.orca_2mkl_path} placeholder={t?.orca_2mkl || "自動で探す"} onChange={(e) => setPaths({ ...paths, orca_2mkl_path: e.target.value })} />
              </label>
              <label>
                Multiwfn.exe
                <input value={paths.multiwfn_path} placeholder={t?.multiwfn || "自動で探す"} onChange={(e) => setPaths({ ...paths, multiwfn_path: e.target.value })} />
              </label>
              <label>
                保存先フォルダ
                <input value={paths.fchk_out_dir} placeholder={info.out_dir} onChange={(e) => setPaths({ ...paths, fchk_out_dir: e.target.value })} />
              </label>
              <button type="button" onClick={save}>保存</button>
            </div>
          )}
          <div className="row-wrap">
            <button type="button" disabled={!ready || busy} onClick={run}>
              {busy ? "変換中…" : info.existing ? ".fchk を作り直す" : ".fchk に変換"}
            </button>
            <button type="button" onClick={() => api.fchkOpen()}>保存先を開く</button>
            <span className="muted small mono">{info.out_dir}</span>
          </div>
          {info.existing && !res && <p className="small">変換済み：<span className="mono">{info.existing}</span></p>}
          {res && (
            <div className={`note ${res.ok ? "" : "note-err"}`}>
              {res.message}
              {res.path && <div className="mono small">{res.path}</div>}
              {res.log && !res.ok && <pre className="msg">{res.log}</pre>}
            </div>
          )}
        </>
      ) : (
        <div className="small">
          <p className="muted">ブラウザ版では変換できません。ローカル版の計算ノートを使うか、次の手順で変換してください。</p>
          <ol>
            <li>
              <code className="mono">{info.commands.squid}</code>（SQUID または ORCA を入れた PC で）
            </li>
            <li>
              <code className="mono">{info.commands.multiwfn}</code> で開き、{info.commands.multiwfn_keys}
            </li>
            <li>{info.commands.rename}</li>
          </ol>
        </div>
      )}
    </section>
  );
}
