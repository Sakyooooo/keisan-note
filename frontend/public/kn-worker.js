/* 計算ノート ブラウザ版のワーカー。
 * Pyodide（ブラウザの中で動く Python）で、ローカル版と同じ backend のコードを動かす。
 * ファイルはこのワーカーの中で読むだけで、どこにも送らない（ネットワークに出るのはこのサイト自身の
 * プログラムを読み込むときだけ）。索引はブラウザの IndexedDB に保存する。
 */
/* global importScripts, loadPyodide, FileReaderSync */
const BASE = self.location.href.replace(/[^/]*$/, "");
importScripts(BASE + "pyodide/pyodide.js");

let py = null;
let web = null;
const MB = 1024 * 1024;
const FCHK_STOP = ["Alpha MO coefficients", "Beta MO coefficients", "Total SCF Density"];

function post(msg) {
  self.postMessage(msg);
}

function syncfs(populate) {
  return new Promise((res, rej) => py.FS.syncfs(populate, (e) => (e ? rej(e) : res())));
}

// Python のエラーは長い traceback の最後の行だけ
function errText(e) {
  const lines = String((e && e.message) || e).trim().split("\n");
  return /^Traceback/.test(lines[0]) ? lines[lines.length - 1] : lines[0];
}

let saveTimer = null;
function saveSoon() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => syncfs(false).catch((e) => post({ type: "unsaved", error: errText(e) })), 300);
}

let bootPromise = null;

function progress(phase, pct, cap, extra) {
  post({ type: "progress", stage: "boot", phase, pct, cap: cap ?? pct, ...(extra || {}) });
}

// 大きなファイルを先に読み込んで、何バイト届いたかで進み具合を出す（読み込んだものはブラウザのキャッシュに残り、
// このあと Pyodide が同じファイルを読むときはキャッシュから取る）
async function prefetch(from, to) {
  let sizes = {};
  try {
    sizes = await (await fetch(BASE + "py/sizes.json", { cache: "no-cache" })).json();
  } catch {
    /* 大きさがわからなくても動く */
  }
  const names = Object.keys(sizes);
  if (!names.length) return;
  const total = names.reduce((a, n) => a + sizes[n], 0);
  let got = 0;
  let last = 0;
  const report = () => {
    const now = Date.now();
    if (now - last < 120 && got < total) return;
    last = now;
    const mb = (x) => (x / 1024 / 1024).toFixed(1);
    progress(`Python を読み込み中（${mb(Math.min(got, total))} / ${mb(total)} MB）`, from + ((to - from) * Math.min(got, total)) / total);
  };
  await Promise.all(
    names.map(async (n) => {
      try {
        const res = await fetch(BASE + n, n.endsWith(".zip") && n.startsWith("py/") ? { cache: "no-cache" } : {});
        if (!res.body) return;
        const rd = res.body.getReader();
        for (;;) {
          const { done, value } = await rd.read();
          if (done) break;
          got += value.length;
          report();
        }
      } catch {
        /* 失敗しても本番の読み込みで改めて取る */
      }
    })
  );
  got = total;
  report();
}

function boot() {
  if (!bootPromise) {
    bootPromise = (async () => {
      progress("Python を読み込み中…", 0, 5);
      await prefetch(0, 70);
      progress("Python を起動中…", 70, 86);
      py = await loadPyodide({ indexURL: BASE + "pyodide/" });
      progress("データベースを準備中…", 86, 92);
      await py.loadPackage("sqlite3");
      progress("計算ノートを準備中…", 92, 99);
      const zip = await (await fetch(BASE + "py/backend.zip", { cache: "no-cache" })).arrayBuffer();
      py.unpackArchive(zip, "zip", { extractDir: "/py" });
      py.runPython("import sys; sys.path.insert(0, '/py')");
      py.FS.mkdirTree("/persist");
      py.FS.mount(py.FS.filesystems.IDBFS, {}, "/persist");
      await syncfs(true);
      web = py.pyimport("backend.web_entry");
      progress("準備ができました", 100, 100, { done: true });
      return true;
    })();
    bootPromise.catch(() => (bootPromise = null));
  }
  return bootPromise;
}

async function init({ dbKey, label }) {
  await boot();
  web.open_db(`/persist/index_${dbKey}.sqlite`, label);
  return true;
}

function mkdirs(p) {
  const d = p.replace(/\/[^/]*$/, "");
  if (d) py.FS.mkdirTree(d);
}

function readPart(file, ext, rs) {
  // fchk はヘッダー（MO 係数の手前）まで、cube は先頭だけ読めば足りる
  if (ext === ".fchk" || ext === ".fch") {
    let pos = 0;
    const chunks = [];
    const dec = new TextDecoder();
    let tail = "";
    while (pos < file.size) {
      const buf = rs.readAsArrayBuffer(file.slice(pos, pos + 4 * MB));
      chunks.push(new Uint8Array(buf));
      pos += buf.byteLength;
      const txt = tail + dec.decode(buf, { stream: true });
      if (FCHK_STOP.some((s) => txt.includes(s))) break;
      tail = txt.slice(-64);
    }
    const out = new Uint8Array(chunks.reduce((a, c) => a + c.length, 0));
    let o = 0;
    for (const c of chunks) {
      out.set(c, o);
      o += c.length;
    }
    return out;
  }
  if (ext === ".cub" || ext === ".cube") return new Uint8Array(rs.readAsArrayBuffer(file.slice(0, 1 * MB)));
  return new Uint8Array(rs.readAsArrayBuffer(file));
}

function hex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function quickHash(file, rs) {
  const parts = [rs.readAsArrayBuffer(file.slice(0, MB))];
  if (file.size > 2 * MB) parts.push(rs.readAsArrayBuffer(file.slice(file.size - MB)));
  parts.push(new TextEncoder().encode(String(file.size)).buffer);
  const all = new Uint8Array(parts.reduce((a, p) => a + p.byteLength, 0));
  let o = 0;
  for (const p of parts) {
    all.set(new Uint8Array(p), o);
    o += p.byteLength;
  }
  return hex(await crypto.subtle.digest("SHA-1", all));
}

async function fullHash(file, rs) {
  return hex(await crypto.subtle.digest("SHA-1", rs.readAsArrayBuffer(file)));
}

// 重複の確認（同じサイズのファイルだけ）。changed は、これから読み直すファイル
async function findHashes(plan, byPath, rs) {
  const changed = new Set(plan.parse);
  const hashes = {};
  const n = plan.same_size.length;
  let k = 0;
  for (const group of plan.same_size) {
    const say = (p) => post({ type: "progress", stage: "scan", phase: "同じファイルがないか確認中", path: p, pct: 5 + (10 * k) / n, cap: 5 + (10 * (k + 1)) / n });
    const q = {};
    for (const p of group) {
      const known = plan.known_hashes[p];
      let qh = known && !changed.has(p) ? known[0] : null;
      if (!qh) {
        say(p);
        try {
          qh = await quickHash(byPath.get(p).file, rs);
        } catch (err) {
          continue;
        }
        hashes[p] = [qh, null];
      }
      (q[qh] = q[qh] || []).push(p);
    }
    for (const same of Object.values(q)) {
      if (same.length < 2) continue;
      for (const p of same) {
        const known = plan.known_hashes[p];
        if (known && known[1] && !changed.has(p) && !hashes[p]) continue;
        say(p);
        let fh;
        try {
          fh = await fullHash(byPath.get(p).file, rs);
        } catch (err) {
          continue;
        }
        hashes[p] = [hashes[p] ? hashes[p][0] : known ? known[0] : null, fh];
      }
    }
    k++;
  }
  return hashes;
}

async function doScan({ entries }) {
  const t0 = Date.now();
  const rs = new FileReaderSync();
  const byPath = new Map(entries.map((e) => [e.path, e]));
  const meta = JSON.stringify(entries.map((e) => ({ path: e.path, size: e.size, mtime: e.mtime })));
  const plan = JSON.parse(web.plan_json(meta));
  const hashes = await findHashes(plan, byPath, rs);

  // 読むファイルは 1 つずつメモリに置いて、読み終わったらすぐ片づける（全部をいちどに置くと、log が何 GB もあるフォルダで足りなくなる）
  const n = plan.parse.length;
  const unreadable = [];
  let i = 0;
  const summing = () => post({ type: "progress", stage: "scan", phase: "計算をまとめています…", pct: 92, cap: 99 });
  const provide = (p) => {
    const at = (k) => 15 + (77 * k) / n;
    post({ type: "progress", stage: "scan", phase: "ファイルを読み込み中", i, n, path: p, pct: at(i), cap: at(i + 1) });
    i++;
    const ext = (p.match(/\.[^./]+$/) || [""])[0].toLowerCase();
    const full = "/data/" + p;
    mkdirs(full);
    try {
      py.FS.writeFile(full, readPart(byPath.get(p).file, ext, rs), { canOwn: true });
    } catch (err) {
      unreadable.push(p); // 読めないファイルは飛ばす（索引には「読めなかったファイル」として残り、次の再スキャンで読み直す）
      throw err;
    }
  };
  const release = (p) => {
    try {
      py.FS.unlink("/data/" + p);
    } catch {
      /* 置けなかったファイル */
    }
    if (i >= n) summing();
  };
  if (!n) summing();
  const stats = JSON.parse(web.scan_json(meta, JSON.stringify(hashes), provide, release));
  stats.elapsed_s = Math.round((Date.now() - t0) / 10) / 100;
  stats.unreadable = unreadable;
  await syncfs(false);
  return stats;
}

// ORCA の molden → .fchk。numpy と IOData は変換のときだけ読み込む（約 15 MB。2 回目からはブラウザのキャッシュ）
let fchkReady = null;
async function toFchk({ molden, name, charge }) {
  await boot();
  if (!fchkReady) {
    fchkReady = (async () => {
      post({ type: "progress", stage: "fchk", phase: "変換の部品（numpy・IOData）を読み込み中…" });
      await py.loadPackage(["numpy", "attrs"]);
      await py.loadPackage(BASE + "pyodide/qc_iodata-1.0.1-py3-none-any.whl");
    })();
    fchkReady.catch(() => (fchkReady = null));
  }
  await fchkReady;
  post({ type: "progress", stage: "fchk", phase: "変換中…（原子や基底関数が多いと数分かかります）" });
  const dir = "/tmp/fchk";
  py.FS.mkdirTree(dir);
  const src = `${dir}/in.molden.input`;
  const dst = `${dir}/out.fchk`;
  py.FS.writeFile(src, molden);
  try {
    const note = web.molden_to_fchk(src, dst, charge ?? null, name);
    const data = py.FS.readFile(dst);
    return { data, note };
  } finally {
    for (const f of [src, dst]) {
      try {
        py.FS.unlink(f);
      } catch {
        /* ignore */
      }
    }
  }
}

function api({ method, path, query, body }) {
  const out = JSON.parse(web.api(method, path, JSON.stringify(query || {}), body === undefined ? "" : JSON.stringify(body)));
  if (method !== "GET") saveSoon();
  return out;
}

self.onmessage = async (ev) => {
  const { id, type, args } = ev.data;
  try {
    let result;
    if (type === "boot") result = await boot();
    else if (type === "init") result = await init(args);
    else if (type === "scan") result = await doScan(args);
    else if (type === "api") result = api(args);
    else if (type === "fchk") result = await toFchk(args);
    else if (type === "label") result = web.set_label(args.label);
    else throw new Error("unknown " + type);
    post({ id, ok: true, result });
  } catch (e) {
    post({ id, ok: false, error: errText(e) });
  }
};
