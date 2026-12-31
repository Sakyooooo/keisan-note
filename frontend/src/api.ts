// バックエンド API の型と呼び出し

export type Status = {
  root: string;
  n_files: number;
  total_size: number;
  exts: Record<string, number>;
  last_scan: { elapsed_s: number; finished_at: number; n_parsed: number } | null;
  scanning: boolean;
  progress?: { i: number; n: number; path: string } | null;
  parse_errors: { path: string; parse_error: string }[];
  last_error: string | null;
  todo: { squid_log: number; incomplete: number; error: number; cleanup: number; parse_errors: number };
};

export type Group = { id: number; gkey: string; name: string; rule: string; confirmed: number; user_group_id: number | null; n: number; n_orb?: number; folder?: string };
export type OrbitalCalc = { id: number; display_name: string; group_id: number; group_name: string | null; orbitals: string[] };

export type CalcRow = {
  id: number;
  key: string;
  name: string;
  display_name: string;
  dir: string;
  group_id: number;
  job_types: string[];
  method: string | null;
  main_basis: string | null;
  basis_map: Record<string, string>;
  ecp_map: Record<string, string>;
  charge: number | null;
  multiplicity: number | null;
  status: string;
  error_link: number | null;
  status_hint: string | null;
  e_scf: number | null;
  g: number | null;
  h: number | null;
  zpe: number | null;
  n_imag: number | null;
  lowest_freq: number | null;
  s2_before: number | null;
  s2_after: number | null;
  d_type: string | null;
  homo_index: number | null;
  homo_energy: number | null;
  lumo_energy: number | null;
  cpu_time_s: number | null;
  elapsed_s: number | null;
  finished_at: string | null;
  elapstim_req_s: number | null;
  title: string;
  formula: string | null;
  n_atoms: number | null;
  is_representative: number;
  is_copy: number;
  orbitals?: string[];
  summary: string;
  memo: string | null;
  solvent_model: string | null;
  solvent: string | null;
  dispersion: string | null;
  chk: string | null;
  oldchk: string | null;
  route: string;
  structure_source: string | null;
  sort_time: number;
  temperature: number | null;
  depth?: number;
  via?: { kind: string; confidence: string; confirmed: number } | null;
};

export type Atom = { el: string; x: number; y: number; z: number };
export type EdgeRef = { id: number; key: string; display_name: string; kind: string; confidence: string; confirmed_by_user: number; note: string | null };
export type FileRef = { id: number; path: string; name: string; ext: string; size: number; mtime: number; role: string; parse_error: string | null };
export type OptStep = { step: number; e_scf: number | null; max_force: number | null; rms_force: number | null; max_disp: number | null; rms_disp: number | null; converged_flags: string };

export type CalcDetail = CalcRow & {
  structure: Atom[] | null;
  detail: {
    messages: string[];
    n_bq: number;
    scan_label: string | null;
    is_stub: boolean;
    input_note: string | null;
    version: string | null;
    run_date: string | null;
    tail: string[] | null;
    steps: { route: string | null; normal: boolean; error_link: number | null }[] | null;
    beta_homo_energy?: number | null;
    beta_lumo_energy?: number | null;
    program?: "gaussian" | "orca";
    /** 軌道エネルギーが最後の構造のものではない（最適化の途中で止まった log） */
    mo_not_last?: boolean;
    error_module?: string | null;
    moinp?: string | null;
    xyzfile?: string | null;
    orb?: { n_alpha: number; n_beta: number; n_mo: number | null; open_shell: boolean; unrestricted: boolean } | null;
  };
  parents: EdgeRef[];
  children: EdgeRef[];
  files: FileRef[];
  missing: { expected_name: string; expected_dir: string; kind: string }[];
  opt_steps: OptStep[];
  scan_points: { idx: number; value: number | null; e_scf: number | null; converged: number; coord_label: string }[];
  n_freq: number;
  strongest_ir: { freq: number; ir_intensity: number } | null;
  nics: { atom_index: number; iso: number; aniso: number; zz: number | null; axis: "normal" | "z" | null }[];
  cubes: { file_id: number; name: string; mo: number | null; label: string; short?: string; spin?: string | null; somo?: boolean; size: number; mtime?: number }[];
  cautions: string[];
  group: Group | null;
};

/** フォルダの一覧（分子＝グループごとの代表の値） */
export type FolderGroup = {
  id: number; name: string; confirmed: number; rule: string; n: number; n_orb: number;
  rep: {
    id: number; display_name: string; status: string; error_link: number | null; e_scf: number | null; g: number | null;
    n_imag: number | null; lowest_freq: number | null; job_types: string[]; charge: number | null; multiplicity: number | null;
    formula: string | null; main_basis: string | null; method: string | null;
  } | null;
  counts: Record<string, number>;
  updated: number | null;
};
export type FolderData = { dir: string; groups: FolderGroup[] };

/** 計算の key（フォルダ/名前）のフォルダ部分 */
export const keyDir = (key: string) => {
  const k = key.replace(/\\/g, "/");
  const i = k.lastIndexOf("/");
  return i < 0 ? "" : k.slice(0, i);
};
/** 図（の定義）がフォルダの計算でできているか：使う計算の半分以上がそのフォルダ（とその下）にある */
export function specInFolder(spec: DiagramSpec, dir: string) {
  const keys = new Set(spec.states.flatMap((s) => s.calcs));
  if (!keys.size) return false;
  let n = 0;
  for (const k of keys) {
    const d = keyDir(k);
    if (d === dir || (dir !== "" && d.startsWith(dir + "/"))) n++;
  }
  return n > 0 && n * 2 >= keys.size;
}

export type GroupDetail = {
  group: Group;
  rows: CalcRow[];
  external_parents: { parent_id: number; child_id: number; kind: string; parent_name: string }[];
  common: { method?: string; ecp?: string; solvent?: string; dispersion?: string };
};

export type SquidItem = { name: string; dir: string; kind: string; script: string; calc: string | null; calc_id: number | null; why: string };
export type Todo = {
  squid: { items: SquidItem[]; counts: Record<string, number>; host: string; workdir: string };
  bad: { id: number; name: string; status: string; error_link: number | null; hint: string; dir: string }[];
  cleanup: { kind: string; title: string; detail: string; files: string[] }[];
  root: string;
  local_root?: string;
};

export type StateView = { rx?: number; ry?: number; rz?: number; m?: number[] };
export type DiagramSpec = {
  states: {
    label: string; calcs: string[];
    struct?: string; // 古い定義（"" ＝構造を載せない）
    hide?: string[]; // 構造を載せない計算
    views?: Record<string, StateView>; // 計算ごとの向き
    offset?: { x: number; y: number }; // 構造の位置のずらし
    restOpen?: boolean; // 「＋他 n 分子」を開いて名前を出す
  }[];
  qty: "G" | "H" | "E"; std1M: boolean; notes?: string[]; structs?: boolean; showH?: boolean; hideLabels?: boolean;
  hideRest?: boolean; // 「＋他 n 分子」を描かない
  rows?: number; // 図を上下に分ける数（1 か 2。なければ段の数で決める）
};
/** 完成形として保存したときの値（あとで計算が変わったら知らせるため） */
export type DiagramSnapshot = { qty: string; std1M: boolean; states: { label: string; rel: number | null; items: { key: string; value: number | null }[] }[] };
export type Diagram = { id: number; title: string; spec: DiagramSpec; finished?: boolean; saved_at?: number | null; snapshot?: DiagramSnapshot | null };
export type DiagramItem = { key: string; id?: number; name: string; value?: number | null; status?: string; n_imag?: number | null; lowest_freq?: number | null; formula?: string; missing?: boolean };
export type DiagramResult = {
  qty: string; label: string; std1M: boolean; T: number; corr: number;
  states: { label: string; items: DiagramItem[]; sum: number | null; rel: number | null; missing: string[]; n_species: number; is_ts: boolean;
    structures: { key: string; n?: number; name: string; source: string | null; atoms: [string, number, number, number][] }[] }[];
  checks: { ok: boolean | null; label: string; detail: string }[];
};
export type Choice = { key: string; id: number; name: string; formula: string; charge: number; mult: number; status: string; has_g: boolean; basis: string; group: string | null };
export type ScreenRow = {
  complex: string | null; complex_id: number | null; substrates: (string | null)[];
  ts: string | null; ts_id: number | null; ts_status: string | null; pending: boolean;
  leaving: (string | null)[]; dG: number | null; imag: number | null; n_imag: number | null; missing: string[]; qty: string;
};
export type AutoSystem = {
  title: string; conditions: string; total: string; spec: DiagramSpec; missing: string[]; n_states: number; n_ready: number; complete: boolean;
  /** 出発状態 → TS の1段だけの反応（スクリーニング）。比較画面では図ではなく表にまとめる */
  screen?: { folder: string; rows?: ScreenRow[] } | null;
  /** 反応系の印（直しを覚えるのに使う） */
  key?: string;
  /** 段ごとの印・図にできるか・化学種ごとのほかの候補（2 つ以上あるときだけ） */
  state_ids?: string[];
  state_ok?: boolean[];
  alts?: AutoAlt[][][];
  /** 「この反応は違う」で隠した反応 */
  hidden?: boolean;
  /** 「この段は要らない」で除いた段の数 */
  dropped?: number;
};
export type AutoAlt = { key: string; name: string; g: number | null; n_imag: number | null; mult?: number | null };
export type AutoFeedback = { id: number; kind: "hide" | "drop_state" | "pin"; sys_key: string; data: Record<string, string>; label: string; created_at: number };
export type FinishedCheckItem = {
  diagram_id: number; title: string; n_states: number; n_agree: number;
  /** match＝自動の図と同じ、diff＝違いあり、none＝自動では見つかっていない */
  verdict: "match" | "diff" | "none";
  system_key?: string; system_title?: string;
  missing: string[]; extra: string[]; moved: string[];
  calc_diff: { label: string; finished: string[]; auto: string[] }[];
};
export type FinishedCheck = { items: FinishedCheckItem[]; n_finished: number; n_match: number; n_states: number; n_agree: number };
export type SpinPair = {
  group: string; formula: string; charge: number; method: string; basis: string; delta: number; provisional: boolean;
  /** ΔG（両方に freq があるときだけ） */
  delta_g: number | null;
  /** 2 つの構造で結合のつながり方が違う（別の異性体かもしれない） */
  differs?: boolean;
  low: { id: number; name: string; mult: number; status: string; s2: number | null; s2_after: number | null };
  high: { id: number; name: string; mult: number; status: string; s2: number | null; s2_after: number | null };
};

export type Settings = { squid_host: string; squid_workdir: string; local_root: string; orca_2mkl_path: string; multiwfn_path: string; fchk_out_dir: string };
type SrcFile = { id: number; path: string; name: string; size: number } | null;
export type FchkInfo = {
  local: boolean; name: string; gbw: SrcFile; molden: SrcFile; charge?: number | null;
  commands: { squid: string; multiwfn: string; multiwfn_keys: string; rename: string };
  tools?: { orca_2mkl: string | null; multiwfn: string | null }; builtin?: boolean; out_dir?: string; existing?: string | null;
};
export type FchkResult = { ok: boolean; path?: string; message: string; log?: string };

import { IS_WEB, apiCall, readFileRange, readFileText, rescan as webRescan } from "./web/host";

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  if (IS_WEB) {
    const r = await apiCall(method, url, body);
    if (r.status !== 200) throw new Error(r.detail || String(r.status));
    return (r.text !== undefined ? r.text : r.body) as T;
  }
  const res = await fetchOk(url, body === undefined ? { method } : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return res.json();
}

/** ローカル版のサーバーに聞く。つながらない・失敗したときは、画面に出せる言葉の Error にする */
async function fetchOk(url: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new Error("計算ノートの本体につながりません。keisan-note.bat の黒い画面が閉じていないか確認してください");
  }
  if (!res.ok) {
    let msg = `${res.status}`;
    try {
      const b = await res.json();
      msg = b.detail || msg;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return res;
}

const get = <T>(url: string) => req<T>("GET", url);
const post = <T = unknown>(url: string, body: unknown) => req<T>("POST", url, body);
const put = <T = unknown>(url: string, body: unknown) => req<T>("PUT", url, body);

export const api = {
  status: () => get<Status>("/api/status"),
  /** onProgress には、読み直しているファイルの番号と全体の数を知らせる */
  rescan: async (onProgress?: (i: number, n: number) => void): Promise<{ ok: boolean; message?: string }> => {
    if (IS_WEB) {
      await webRescan((p) => p.n && onProgress?.((p.i ?? 0) + 1, p.n));
      return { ok: true };
    }
    const t = setInterval(() => {
      api.status().then((s) => s.scanning && s.progress && onProgress?.(s.progress.i + 1, s.progress.n)).catch(() => {});
    }, 700);
    try {
      return await post<{ ok: boolean; message?: string }>("/api/rescan", {});
    } finally {
      clearInterval(t);
    }
  },
  groups: () => get<Group[]>("/api/groups"),
  orbitals: () => get<OrbitalCalc[]>("/api/orbitals"),
  group: (id: number) => get<GroupDetail>(`/api/groups/${id}`),
  folder: (dir: string) => get<FolderData>(`/api/folder?dir=${encodeURIComponent(dir)}`),
  calc: (id: number) => get<CalcDetail>(`/api/calcs/${id}`),
  todo: () => get<Todo>("/api/todo"),
  settings: () => get<Settings>("/api/settings"),
  saveSettings: (s: Partial<Settings>) => put("/api/settings", s),
  fchkInfo: (id: number) => get<FchkInfo>(`/api/calcs/${id}/fchk`),
  fchkRun: (id: number) => post<FchkResult>(`/api/calcs/${id}/fchk`, {}),
  fchkOpen: () => post("/api/fchk/open", {}),
  saveNote: (target: string, target_id: string, text: string) => put("/api/notes", { target, target_id, text }),
  notes: (target: string) => get<{ target_id: string; text: string }[]>(`/api/notes?target=${target}`),
  confirmGroup: (group_id: number, name: string) => post<{ ok: boolean; group_id: number }>("/api/groups/confirm", { group_id, name }),
  moveCalc: (calc_key: string, user_group_id: number | null, new_group_name?: string) =>
    post<{ ok: boolean; group_id: number }>("/api/groups/move", { calc_key, user_group_id, new_group_name }),
  edgeDecision: (parent_key: string, child_key: string, kind: string, decision: "confirmed" | "rejected") =>
    post("/api/edges/decision", { parent_key, child_key, kind, decision }),
  search: (q: string) => get<{ id: number; display_name: string; group_id: number; status: string }[]>(`/api/search?q=${encodeURIComponent(q)}`),
  diagrams: () => get<Diagram[]>("/api/compare/diagrams"),
  /** finished: true＝完成形として保存（今の値を記録）、false＝完成形から外す、省略＝作業中の保存 */
  saveDiagram: (d: { id?: number | null; title: string; spec: DiagramSpec; finished?: boolean }) => post<Diagram>("/api/compare/diagrams", d),
  deleteDiagram: (id: number) => req("DELETE", `/api/compare/diagrams/${id}`),
  compute: (spec: DiagramSpec) => post<DiagramResult>("/api/compare/compute", spec),
  choices: () => get<Choice[]>("/api/compare/choices"),
  spin: () => get<SpinPair[]>("/api/compare/spin"),
  auto: () => get<AutoSystem[]>("/api/compare/auto"),
  autoCheck: () => get<FinishedCheck>("/api/compare/auto/check"),
  feedback: () => get<AutoFeedback[]>("/api/compare/feedback"),
  addFeedback: (f: { kind: AutoFeedback["kind"]; sys_key: string; data: Record<string, string>; label: string }) =>
    post<{ ok: boolean; id: number }>("/api/compare/feedback", f),
  deleteFeedback: (id: number) => req("DELETE", `/api/compare/feedback/${id}`),
  rawRange: async (fileId: number, start: number, end: number): Promise<Uint8Array> =>
    IS_WEB
      ? readFileRange(fileId, start, end)
      : new Uint8Array(await (await fetchOk(`/api/files/${fileId}/raw?start=${start}&end=${end}`)).arrayBuffer()),
  /** ファイル全体を読む（読んだ割合を onProgress に 0〜1 で知らせる）。 */
  rawTextProgress: async (fileId: number, size: number, onProgress: (p: number) => void): Promise<string> => {
    const CH = 8 * 1024 * 1024;
    const dec = new TextDecoder();
    let out = "";
    if (IS_WEB) {
      for (let pos = 0; pos < size; pos += CH) {
        out += dec.decode(await readFileRange(fileId, pos, Math.min(size, pos + CH)), { stream: true });
        onProgress(Math.min(1, (pos + CH) / size));
      }
      return out + dec.decode();
    }
    const res = await fetchOk(`/api/files/${fileId}/raw`);
    if (!res.body) return res.text();
    const rd = res.body.getReader();
    let got = 0;
    for (;;) {
      const { done, value } = await rd.read();
      if (done) break;
      got += value.length;
      out += dec.decode(value, { stream: true });
      onProgress(size ? Math.min(1, got / size) : 0);
    }
    return out + dec.decode();
  },
  rawText: async (fileId: number) => (IS_WEB ? readFileText(fileId) : (await fetchOk(`/api/files/${fileId}/raw`)).text()),
};
