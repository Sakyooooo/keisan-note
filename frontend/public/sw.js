/* 計算ノート（インストール版）の Service Worker。
 * このサイト自身のファイル（画面・Pyodide・backend.zip）だけをキャッシュして、オフラインでも開けるようにする。
 * 計算ファイルは扱わない（読み込んだファイルはワーカーの中だけで読み、ここは通らない）。
 * 取り方：まずネットから取り（新しい版があればそれを使う）、つながらないときだけキャッシュを使う。
 */
const CACHE = "keisan-note-v1";

// 初回：画面の本体（index.html と、そこから読む JS・CSS）を先にキャッシュしておく
async function precache() {
  const c = await caches.open(CACHE);
  const res = await fetch("./", { cache: "no-cache" });
  if (!res.ok) return;
  const html = await res.clone().text();
  await c.put("./", res);
  const urls = ["manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png", "kn-worker.js"];
  for (const m of html.matchAll(/(?:src|href)="(\.?\/?assets\/[^"]+)"/g)) urls.push(m[1]);
  await Promise.all(urls.map((u) => c.add(u).catch(() => {})));
}
self.addEventListener("install", (e) => e.waitUntil(precache().catch(() => {}).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  e.respondWith(
    fetch(req)
      .then((res) => {
        if (res.ok && res.type === "basic") {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(() =>
        caches.match(req, { ignoreSearch: true }).then((r) => r || (req.mode === "navigate" ? caches.match("./") : undefined) || Response.error())
      )
  );
});
