import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import WebBoot from "./web/WebBoot";
import { IS_WEB } from "./web/host";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>{IS_WEB ? <WebBoot /> : <App />}</React.StrictMode>
);

// ブラウザ版はインストール（PWA）できるように Service Worker を登録する
if (IS_WEB && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  });
}
