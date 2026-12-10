// ブラウザ版で使う Python（backend/ のうちパーサと索引まわり）を public/py/backend.zip にまとめる。
// Node だけで動く（Vercel などのビルド環境に Python がなくてもよい）。
import { readdirSync, readFileSync, statSync, writeFileSync, mkdirSync } from "node:fs";
import { join, relative, dirname, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateRawSync } from "node:zlib";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const backend = join(root, "backend");
const out = join(here, "..", "public", "py", "backend.zip");
const SKIP = new Set(["app.py", "cli.py"]);

function walk(d) {
  const r = [];
  for (const n of readdirSync(d).sort()) {
    const p = join(d, n);
    if (statSync(p).isDirectory()) {
      if (n === "static" || n === "__pycache__") continue;
      r.push(...walk(p));
    } else if (n.endsWith(".py") && !SKIP.has(n)) r.push(p);
  }
  return r;
}

const T = new Uint32Array(256);
for (let n = 0; n < 256; n++) {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  T[n] = c >>> 0;
}
const crc32 = (b) => {
  let c = 0xffffffff;
  for (const x of b) c = T[(c ^ x) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
};

const parts = [], central = [];
let off = 0;
const DOS_TIME = 0, DOS_DATE = (1 << 5) | 1; // 1980-01-01（中身が同じなら同じ zip になる）
for (const p of walk(backend)) {
  const name = Buffer.from(relative(root, p).split(sep).join("/"));
  const data = readFileSync(p);
  const comp = deflateRawSync(data, { level: 9 });
  const crc = crc32(data);
  const lh = Buffer.alloc(30);
  lh.writeUInt32LE(0x04034b50, 0); lh.writeUInt16LE(20, 4); lh.writeUInt16LE(0x0800, 6); lh.writeUInt16LE(8, 8);
  lh.writeUInt16LE(DOS_TIME, 10); lh.writeUInt16LE(DOS_DATE, 12); lh.writeUInt32LE(crc, 14);
  lh.writeUInt32LE(comp.length, 18); lh.writeUInt32LE(data.length, 22); lh.writeUInt16LE(name.length, 26); lh.writeUInt16LE(0, 28);
  parts.push(lh, name, comp);
  const ch = Buffer.alloc(46);
  ch.writeUInt32LE(0x02014b50, 0); ch.writeUInt16LE(20, 4); ch.writeUInt16LE(20, 6); ch.writeUInt16LE(0x0800, 8); ch.writeUInt16LE(8, 10);
  ch.writeUInt16LE(DOS_TIME, 12); ch.writeUInt16LE(DOS_DATE, 14); ch.writeUInt32LE(crc, 16);
  ch.writeUInt32LE(comp.length, 20); ch.writeUInt32LE(data.length, 24); ch.writeUInt16LE(name.length, 28);
  ch.writeUInt32LE(off, 42);
  central.push(ch, name);
  off += 30 + name.length + comp.length;
}
const cd = Buffer.concat(central);
const end = Buffer.alloc(22);
end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(central.length / 2, 8); end.writeUInt16LE(central.length / 2, 10);
end.writeUInt32LE(cd.length, 12); end.writeUInt32LE(off, 16);
mkdirSync(dirname(out), { recursive: true });
const buf = Buffer.concat([...parts, cd, end]);
writeFileSync(out, buf);
console.log("packed", out, buf.length, "bytes,", central.length / 2, "files");

// 初回の準備で読み込むファイルの大きさ（進み具合のバーに使う。圧縮して送られても、ここは元の大きさ）
const pyo = join(here, "..", "public", "pyodide");
const sizes = { "py/backend.zip": buf.length };
for (const n of ["pyodide.asm.wasm", "pyodide.asm.js", "python_stdlib.zip", "pyodide-lock.json"]) sizes["pyodide/" + n] = statSync(join(pyo, n)).size;
for (const n of readdirSync(pyo)) if (/^sqlite3-.*\.zip$/.test(n)) sizes["pyodide/" + n] = statSync(join(pyo, n)).size;
writeFileSync(join(here, "..", "public", "py", "sizes.json"), JSON.stringify(sizes));
