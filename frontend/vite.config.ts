import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// ブラウザ版の CSP：読み込んだ計算ファイルを外へ送れないように、通信先をこのサイト自身だけに限る。
// Vercel では vercel.json のヘッダーでも同じものを送る（変えるときは両方そろえる）。
// GitHub Pages はヘッダーを付けられないので、ページに <meta> で埋め込む（frame-ancestors は meta では効かないので除く）。
const WEB_CSP = [
  "default-src 'self'",
  "script-src 'self' 'wasm-unsafe-eval'", // Pyodide（WebAssembly）に必要
  "worker-src 'self' blob:",
  "connect-src 'self'",
  "img-src 'self' data: blob:",
  "style-src 'self' 'unsafe-inline'", // Plotly・3Dmol がスタイルを直接書き込む
  "font-src 'self' data:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

// ローカル版：ビルド結果は backend/static に置き、Python 側から配信する（利用者は Node 不要）
// ブラウザ版（--mode web）：dist-web に出力し、GitHub Pages で配信する
export default defineConfig(({ mode }) => {
  const web = mode === "web";
  return {
    plugins: [
      react(),
      {
        name: "web-csp",
        apply: "build",
        transformIndexHtml: (html) =>
          web ? html.replace('<meta charset="utf-8" />', `<meta charset="utf-8" />\n    <meta http-equiv="Content-Security-Policy" content="${WEB_CSP}" />\n    <meta name="referrer" content="no-referrer" />\n    <link rel="manifest" href="manifest.webmanifest" />\n    <meta name="theme-color" content="#0B5F86" />\n    <link rel="apple-touch-icon" href="icons/apple-180.png" />`) : html,
      },
    ],
    base: web ? "./" : "/",
    define: { "import.meta.env.VITE_TARGET": JSON.stringify(web ? "web" : "local") },
    publicDir: web ? "public" : false,
    build: {
      outDir: web ? "dist-web" : "../backend/static",
      emptyOutDir: true,
      chunkSizeWarningLimit: 6000,
    },
    // Host をそのまま渡す（Origin と食い違うと、ローカル版がほかのサイトからの操作とみなして断る）
    server: { proxy: { "/api": { target: "http://127.0.0.1:8765", changeOrigin: false } } },
  };
});
