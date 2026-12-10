// design/app-icon.svg から frontend/public/icons/ の PNG を作る（Playwright の Chromium で描く）。使い方: node frontend/scripts/make-icons.cjs
const { chromium } = require('playwright'); const fs=require('fs');
const svg = fs.readFileSync(require('path').join(__dirname,'../../design/app-icon.svg'),'utf8');
const inner = svg.replace(/<rect[^>]*\/>/,'');
const variants = [
  ['icon-192.png',192,svg],['icon-512.png',512,svg],
  // iOS とマスク用は角丸と枠を OS に任せ、白で全面を塗る。マスク用は中身を小さくして安全域に入れる
  ['apple-180.png',180,inner.replace('<g ','<rect width="512" height="512" fill="#ffffff"/><g ')],
  ['maskable-512.png',512,inner.replace('<g transform="translate(64 64) scale(12)"','<rect width="512" height="512" fill="#ffffff"/><g transform="translate(102 102) scale(9.6)"')],
];
(async()=>{ const b=await chromium.launch();
 for (const [name,size,s] of variants){ const p=await b.newPage({viewport:{width:size,height:size}});
  await p.setContent(`<html><body style="margin:0;background:transparent">${s.replace('<svg ',`<svg width="${size}" height="${size}" `)}</body></html>`);
  await p.screenshot({path:require('path').join(__dirname,'../public/icons',name), omitBackground:true}); await p.close(); }
 await b.close(); })();
