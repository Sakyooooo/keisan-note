import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// ローカル版：ビルド結果は backend/static に置き、Python 側から配信する（利用者は Node 不要）
// ブラウザ版（--mode web）：dist-web に出力し、GitHub Pages で配信する
export default defineConfig(({ mode }) => {
  const web = mode === "web";
  return {
    plugins: [react()],
    base: web ? "./" : "/",
    define: { "import.meta.env.VITE_TARGET": JSON.stringify(web ? "web" : "local") },
    publicDir: web ? "public" : false,
    build: {
      outDir: web ? "dist-web" : "../backend/static",
      emptyOutDir: true,
      chunkSizeWarningLimit: 6000,
    },
    server: { proxy: { "/api": "http://127.0.0.1:8765" } },
  };
});
