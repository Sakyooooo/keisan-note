// 表示用の整形

export const STATUS: Record<string, { label: string; cls: string }> = {
  normal: { label: "正常終了", cls: "ok" },
  error: { label: "エラー終了", cls: "err" },
  incomplete: { label: "終了行なし", cls: "part" },
  no_log: { label: "log未取得", cls: "nolog" },
  fchk_only: { label: "fchkのみ", cls: "fchk" },
  not_run: { label: "未実行？", cls: "nolog" },
};

export function statusLabel(s: string, link?: number | null) {
  const st = STATUS[s] || { label: s, cls: "nolog" };
  return s === "error" && link ? `エラー l${link}` : st.label;
}

const JOB: Record<string, string> = { opt: "opt", ts: "TS", freq: "freq", nmr: "NMR", scan: "scan", sp: "SP", td: "TD", irc: "IRC" };

export function jobKind(jt: string[], nBq = 0) {
  const j = jt.filter((x) => x in JOB);
  if (j.includes("ts")) {
    const rest = j.filter((x) => x !== "opt" && x !== "ts");
    return ["opt(ts)", ...rest.map((x) => JOB[x])].join("+");
  }
  return j.map((x) => (x === "nmr" && nBq ? "NICS" : JOB[x])).join("+") || "?";
}

export const MULT: Record<number, string> = { 1: "一重項", 2: "二重項", 3: "三重項", 4: "四重項", 5: "五重項" };

export function minus(n: number | null | undefined, digits?: number) {
  if (n === null || n === undefined) return "—";
  const s = digits !== undefined ? Math.abs(n).toFixed(digits) : String(Math.abs(n));
  return (n < 0 && Number(s) !== 0 ? "−" : "") + s; // 丸めて 0 になる値は「−0.0」にしない
}

/** kcal/mol の値（小数 1 桁）。反応エネルギー図・表で共通 */
export const kcal = (v: number | null | undefined) => minus(v, 1);

export function charge(c: number | null) {
  if (c === null || c === undefined) return "?";
  return c > 0 ? `+${c}` : minus(c);
}

export function hartree(e: number | null | undefined) {
  if (e === null || e === undefined) return "—";
  return minus(e, 8);
}

export function bytes(n: number) {
  if (n >= 1024 * 1024 * 1024) return (n / 1024 / 1024 / 1024).toFixed(1) + " GB";
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " MB";
  if (n >= 1024) return (n / 1024).toFixed(1) + " KB";
  return n + " B";
}

export function duration(s: number | null | undefined) {
  if (!s) return "—";
  s = s < 3600 ? Math.round(s) : s; // 59.6 秒を「60秒」にしない
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}日${h}時間`;
  if (h > 0) return `${h}時間${m}分`;
  return `${m}分${s % 60}秒`;
}

export function dateFromEpoch(t: number) {
  const d = new Date(t * 1000);
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

const MONTHS: Record<string, number> = { Jan: 1, Feb: 2, Mar: 3, Apr: 4, May: 5, Jun: 6, Jul: 7, Aug: 8, Sep: 9, Oct: 10, Nov: 11, Dec: 12 };

// "Wed Dec  2 23:07:00 2026" → "12/2 23:07"
export function gaussianDate(s: string | null) {
  if (!s) return null;
  const m = s.match(/(\w{3})\s+(\d+)\s+(\d+):(\d+):\d+\s+(\d{4})/);
  if (!m) return s;
  return `${MONTHS[m[1]] || "?"}/${m[2]} ${m[3]}:${m[4]}`;
}

export const EDGE_LABEL: Record<string, string> = {
  oldchk: "%oldchk",
  geom_check: "geom=check",
  script_generated: ".sh のスクリプトで生成",
  title_reference: "タイトルから推定",
  manual: "手動",
  moinp: "%moinp（.gbw）",
  xyzfile: "xyzfile（.xyz）",
};

export function prettyBasis(b: string | null | undefined) {
  if (!b) return "?";
  if (b.toLowerCase() === "sdd") return "SDD";
  return b.replace(/g(?=\(|\*|$)/gi, "G");
}
