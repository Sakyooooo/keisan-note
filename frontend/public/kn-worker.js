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

let saveTimer = null;
function saveSoon() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => syncfs(false).catch(() => {}), 300);
}

async function init({ dbKey, label }) {
  post({ type: "progress", phase: "Python を準備中…" });
  if (!py) {
    py = await loadPyodide({ indexURL: BASE + "pyodide/" });
    await py.loadPackage("sqlite3");
    const zip = await (await fetch(BASE + "py/backend.zip", { cache: "no-cache" })).arrayBuffer();
    py.unpackArchive(zip, "zip", { extractDir: "/py" });
    py.runPython("import sys; sys.path.insert(0, '/py')");
    py.FS.mkdirTree("/persist");
    py.FS.mount(py.FS.filesystems.IDBFS, {}, "/persist");
    await syncfs(true);
    web = py.pyimport("backend.web_entry");
  }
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

async function doScan({ entries }) {
  const t0 = Date.now();
  const rs = new FileReaderSync();
  const byPath = new Map(entries.map((e) => [e.path, e]));
  const meta = JSON.stringify(entries.map((e) => ({ path: e.path, size: e.size, mtime: e.mtime })));
  const plan = JSON.parse(web.plan_json(meta));
  const written = [];
  const unreadable = [];
  try {
    plan.parse.forEach((p, i) => {
      post({ type: "progress", phase: "読み込み中", i, n: plan.parse.length, path: p });
      const e = byPath.get(p);
      const ext = (p.match(/\.[^./]+$/) || [""])[0].toLowerCase();
      const full = "/data/" + p;
      mkdirs(full);
      let data;
      try {
        data = readPart(e.file, ext, rs);
      } catch (err) {
        // 読めないファイルは飛ばす（索引には「読めなかったファイル」として残る）
        unreadable.push(p);
        return;
      }
      py.FS.writeFile(full, data);
      written.push(full);
    });
    // 重複の確認（同じサイズのファイルだけ）
    const changed = new Set(plan.parse);
    const hashes = {};
    for (const group of plan.same_size) {
      const q = {};
      for (const p of group) {
        const known = plan.known_hashes[p];
        let qh = known && !changed.has(p) ? known[0] : null;
        if (!qh) {
          post({ type: "progress", phase: "重複を確認中", path: p });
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
          post({ type: "progress", phase: "重複を確認中（全体）", path: p });
          let fh;
          try {
            fh = await fullHash(byPath.get(p).file, rs);
          } catch (err) {
            continue;
          }
          hashes[p] = [hashes[p] ? hashes[p][0] : known ? known[0] : null, fh];
        }
      }
    }
    post({ type: "progress", phase: "計算をまとめています…" });
    const stats = JSON.parse(web.scan_json(meta, JSON.stringify(hashes)));
    stats.elapsed_s = Math.round((Date.now() - t0) / 10) / 100;
    stats.unreadable = unreadable;
    await syncfs(false);
    return stats;
  } finally {
    for (const f of written) {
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
    if (type === "init") result = await init(args);
    else if (type === "scan") result = await doScan(args);
    else if (type === "api") result = api(args);
    else if (type === "label") result = web.set_label(args.label);
    else throw new Error("unknown " + type);
    post({ id, ok: true, result });
  } catch (e) {
    post({ id, ok: false, error: String((e && e.message) || e) });
  }
};
