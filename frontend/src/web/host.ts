// ブラウザ版：フォルダの選択・ファイル一覧・ワーカー（Pyodide）とのやりとり。
// 選んだフォルダのファイルはこのブラウザの中で読むだけで、どこにも送らない。

export const IS_WEB = import.meta.env.VITE_TARGET === "web";

type Entry = { path: string; size: number; mtime: number; file: File };
export type Progress = { stage?: "boot" | "scan" | "fchk"; phase: string; pct?: number; cap?: number; i?: number; n?: number; path?: string; done?: boolean };

const SKIP_DIRS = new Set([".git", "__pycache__", ".ipynb_checkpoints"]);

let worker: Worker | null = null;
let seq = 0;
const pending = new Map<number, { res: (v: unknown) => void; rej: (e: Error) => void }>();
let onProgress: (p: Progress) => void = () => {};
let onFchk: (p: Progress) => void = () => {};
let entries: Entry[] = [];
// 画面の上に出すお知らせ（メモや図を保存できないとき・同じフォルダを別のタブでも開いているとき）
let notice: string | null = null;
let onNotice: (text: string | null) => void = () => {};
/** お知らせを受け取る。返り値は受け取りをやめる関数。ローカル版では何も来ない */
export function webNotice(f: (text: string | null) => void): () => void {
  onNotice = f;
  f(notice);
  return () => {
    onNotice = () => {};
  };
}
function tell(text: string | null) {
  notice = text;
  onNotice(text);
}

let dirHandle: FileSystemDirectoryHandle | null = null;
let fileList: File[] | null = null;
let label = "";

function call<T>(type: string, args: unknown): Promise<T> {
  if (!worker) {
    worker = new Worker(import.meta.env.BASE_URL + "kn-worker.js");
    worker.onmessage = (ev) => {
      const m = ev.data;
      if (m.type === "progress") return m.stage === "fchk" ? onFchk(m) : onProgress(m);
      if (m.type === "unsaved") {
        return tell("メモや図を、このブラウザに保存できませんでした（" + m.error + "）。ブラウザの空き容量を確認してください。" +
          "大事な図は「比較」の「定義を保存」でファイルに残せます。");
      }
      const p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      if (m.ok) p.res(m.result);
      else p.rej(new Error(m.error));
    };
  }
  const id = ++seq;
  return new Promise<T>((res, rej) => {
    pending.set(id, { res: res as (v: unknown) => void, rej });
    worker!.postMessage({ id, type, args });
  });
}

// ---------- 前回のフォルダを覚えておく（IndexedDB。中身ではなく「どのフォルダか」だけ） ----------
function idb(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    const r = indexedDB.open("keisan-note-handles", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("h");
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
async function saveHandle(h: FileSystemDirectoryHandle) {
  try {
    const db = await idb();
    db.transaction("h", "readwrite").objectStore("h").put(h, "last");
  } catch {
    /* 覚えられなくても動く */
  }
}
export async function lastHandle(): Promise<FileSystemDirectoryHandle | null> {
  try {
    const db = await idb();
    return await new Promise((res) => {
      const r = db.transaction("h").objectStore("h").get("last");
      r.onsuccess = () => res((r.result as FileSystemDirectoryHandle) || null);
      r.onerror = () => res(null);
    });
  } catch {
    return null;
  }
}

export const canPickDirectory = typeof (window as any).showDirectoryPicker === "function";

/** このフォルダの索引を、このタブが使っている印を付ける。もう別のタブが使っていれば知らせる
 * （タブごとに索引の写しを持つので、両方で編集すると、あとから保存したほうで上書きされる）。 */
const claimed = new Set<string>();
function claim(key: string) {
  if (claimed.has(key)) return;
  claimed.add(key);
  navigator.locks?.request("keisan-note:" + key, { ifAvailable: true }, (lock) => {
    if (lock) return new Promise(() => {}); // タブを閉じるまで持っておく
    tell("このフォルダは、別のタブかウィンドウでも開いています。両方でメモや図を変えると、あとから保存したほうだけが残ります。どちらかを閉じてください。");
  }).catch(() => {});
}

async function walk(h: FileSystemDirectoryHandle, prefix = ""): Promise<Entry[]> {
  const out: Entry[] = [];
  for await (const [name, child] of (h as any).entries() as AsyncIterable<[string, FileSystemHandle]>) {
    if (child.kind === "directory") {
      if (SKIP_DIRS.has(name)) continue;
      out.push(...(await walk(child as FileSystemDirectoryHandle, prefix + name + "/")));
    } else {
      try {
        const f = await (child as FileSystemFileHandle).getFile();
        out.push({ path: prefix + name, size: f.size, mtime: f.lastModified / 1000, file: f });
      } catch {
        /* 一覧を作っているあいだに消えた・開けないファイルは飛ばす */
      }
    }
  }
  return out;
}

function fromFileList(files: File[]): Entry[] {
  return files
    .map((f) => {
      const rel = ((f as any).webkitRelativePath as string) || f.name;
      const path = rel.split("/").slice(1).join("/") || f.name;
      return { path, size: f.size, mtime: f.lastModified / 1000, file: f };
    })
    .filter((e) => !e.path.split("/").some((s) => SKIP_DIRS.has(s)));
}

function dbKey(name: string) {
  return name.replace(/[^\w\-.぀-ヿ一-鿿]+/g, "_").slice(0, 60) || "folder";
}

/** フォルダを開く（showDirectoryPicker の結果か、<input webkitdirectory> のファイル一覧）。 */
export async function openFolder(src: { handle?: FileSystemDirectoryHandle; files?: File[] }, progress: (p: Progress) => void) {
  onProgress = progress;
  if (src.handle) {
    dirHandle = src.handle;
    fileList = null;
    label = src.handle.name;
    await saveHandle(src.handle);
  } else if (src.files && src.files.length) {
    dirHandle = null;
    fileList = src.files;
    label = (((src.files[0] as any).webkitRelativePath as string) || "").split("/")[0] || "フォルダ";
  }
  claim(dbKey(label));
  // メモや図の入った索引を、ブラウザの判断で消されにくくする（使えないブラウザでは何もしない）
  navigator.storage?.persist?.().catch(() => {});
  await call("init", { dbKey: dbKey(label), label });
  return rescan(progress);
}

/** フォルダを選ぶ前から Python の準備を始めておく（初回の待ち時間を短くする）。 */
export function warmUp(progress: (p: Progress) => void) {
  onProgress = progress;
  return call<boolean>("boot", {});
}

export async function rescan(progress?: (p: Progress) => void) {
  if (progress) onProgress = progress;
  onProgress({ stage: "scan", phase: "フォルダの中を確認中…", pct: 0, cap: 5 });
  entries = dirHandle ? await walk(dirHandle) : fromFileList(fileList || []);
  return call<Record<string, unknown>>("scan", { entries });
}

export function folderLabel() {
  return label;
}

export async function apiCall(method: string, url: string, body?: unknown): Promise<{ status: number; body?: unknown; text?: string; detail?: string }> {
  const u = new URL(url, "http://x");
  const query: Record<string, string> = {};
  u.searchParams.forEach((v, k) => (query[k] = v));
  return call("api", { method, path: u.pathname, query, body });
}

/** 索引のファイル id から、元のファイルの中身を読む（ブラウザの中だけで）。 */
export async function readFileText(fileId: number): Promise<string> {
  const r = await apiCall("GET", `/api/files/${fileId}/info`);
  const info = r.body as { path: string };
  const e = entries.find((x) => x.path === info.path);
  if (!e) throw new Error("ファイルが見つかりません：" + info.path);
  return e.file.text();
}

/** 元のファイルの一部（start〜end バイト）を読む。大きな fchk から必要なところだけ取るときに使う。 */
export async function readFileRange(fileId: number, start: number, end: number): Promise<Uint8Array> {
  const r = await apiCall("GET", `/api/files/${fileId}/info`);
  const info = r.body as { path: string };
  const e = entries.find((x) => x.path === info.path);
  if (!e) throw new Error("ファイルが見つかりません：" + info.path);
  return new Uint8Array(await e.file.slice(start, end).arrayBuffer());
}

/** ORCA の molden（索引のファイル id）を、このブラウザの中で .fchk に変換する。できた中身（バイト列）とメモを返す。 */
export async function moldenToFchk(fileId: number, name: string, charge: number | null, onPhase?: (s: string) => void) {
  const molden = await readFileText(fileId);
  onFchk = (p) => onPhase?.(p.phase);
  try {
    return await call<{ data: Uint8Array; note: string }>("fchk", { molden, name, charge });
  } finally {
    onFchk = () => {};
  }
}

// 動作確認用（開発者ツールから API を呼べるように）
(window as unknown as { __kn_api?: typeof apiCall }).__kn_api = apiCall;
