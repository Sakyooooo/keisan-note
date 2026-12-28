// エネルギー図を、構造が回せる 3D モデルのままの Word 文書（.docx）にする。
// または、Word に貼るとそうなる HTML としてコピーする。どちらも、図の線・数値・名前は 1 枚の画像、構造は 1 つずつ
// Word の 3D モデル（am3d:model3d）として、その上に重ねる。
import { DiagramResult } from "../api";
import { fullSvg, svgTextToPng } from "./EnergyDiagram";
import { addMolecule, Scene } from "./glb";
import { Atom, atomRadius, project, View } from "./molview";
import { renderScene } from "./render3d";

export const DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

type MolViews = Record<string, View>;

const EMU_CM = 360000;
const PAGE = { w: 29.7, h: 21, m: 1.2 }; // A4 横（cm）
const UNIT = 36000000; // Office の 3D モデルの長さの単位（1 m）
const FOV = 45; // 視野角（度）
const PAD = 1.06; // 遠近で手前の原子が少し大きく見える分の余白

const enc = (s: string) => new TextEncoder().encode(s);
const xml = (s: string) => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + s;
const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// ---------------------------------------------------------------- zip

let crcTable: Uint32Array | null = null;
function crc32(b: Uint8Array) {
  if (!crcTable) {
    crcTable = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      crcTable[n] = c >>> 0;
    }
  }
  let c = 0xffffffff;
  for (let k = 0; k < b.length; k++) c = crcTable[(c ^ b[k]) & 255] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

async function deflate(b: Uint8Array): Promise<Uint8Array | null> {
  try {
    const s = new Blob([b]).stream().pipeThrough(new CompressionStream("deflate-raw"));
    return new Uint8Array(await new Response(s).arrayBuffer());
  } catch {
    return null; // 古いブラウザ：圧縮しないで入れる
  }
}

async function zip(files: [string, Uint8Array][]): Promise<Uint8Array> {
  const out: Uint8Array[] = [], central: Uint8Array[] = [];
  let off = 0;
  for (const [name, data] of files) {
    const nm = enc(name), crc = crc32(data);
    const packed = name.endsWith(".png") ? null : await deflate(data);
    const body = packed && packed.length < data.length ? packed : data;
    const head = (sig: number, extra: number) => {
      const h = new Uint8Array(extra + nm.length), d = new DataView(h.buffer);
      let o = 0;
      const u16 = (v: number) => { d.setUint16(o, v, true); o += 2; };
      const u32 = (v: number) => { d.setUint32(o, v, true); o += 4; };
      u32(sig);
      if (sig === 0x02014b50) u16(20);
      u16(20); u16(0); u16(body === data ? 0 : 8); u16(0); u16(0x21);
      u32(crc); u32(body.length); u32(data.length); u16(nm.length); u16(0);
      if (sig === 0x02014b50) { u16(0); u16(0); u16(0); u32(0); u32(off); }
      h.set(nm, extra);
      return h;
    };
    const local = head(0x04034b50, 30);
    central.push(head(0x02014b50, 46));
    out.push(local, body);
    off += local.length + body.length;
  }
  const clen = central.reduce((a, c) => a + c.length, 0);
  const end = new Uint8Array(22), d = new DataView(end.buffer);
  d.setUint32(0, 0x06054b50, true);
  d.setUint16(8, files.length, true);
  d.setUint16(10, files.length, true);
  d.setUint32(12, clen, true);
  d.setUint32(16, off, true);
  const all = [...out, ...central, end];
  const res = new Uint8Array(all.reduce((a, c) => a + c.length, 0));
  let o = 0;
  for (const p of all) { res.set(p, o); o += p.length; }
  return res;
}

// ---------------------------------------------------------------- 図の部品

/** Word の 3D モデルのカメラ：カメラまでの距離・モデルの 1 単位の長さ・見える範囲 */
type Camera = { cam: number; viewport: number; mpu: number };
type Part = Camera & { x: number; y: number; w: number; h: number; png: Uint8Array; glb: Uint8Array; name: string };

const bytesOf = async (b: Blob) => new Uint8Array(await b.arrayBuffer());

/** 図の中の構造 1 つぶん。el は EnergyDiagram の data-mol が付いた <g> */
async function molPart(el: Element, res: DiagramResult, views: (MolViews | undefined)[], showH: boolean, emu: number): Promise<Part | null> {
  const [i, k] = el.getAttribute("data-mol")!.split(" ").map(Number);
  const [cx, cy, sc] = el.getAttribute("data-at")!.split(" ").map(Number);
  const st = res.states[i]?.structures?.[k];
  if (!st) return null;
  const pr = project(st.atoms as Atom[], views[i]?.[st.key], showH);
  if (!pr.pts.length) return null;
  const minZ = Math.min(...pr.pts.map((p) => p.z - atomRadius(p.el))), maxZ = Math.max(...pr.pts.map((p) => p.z + atomRadius(p.el)));
  const w = pr.maxX - pr.minX, h = pr.maxY - pr.minY, d = maxZ - minZ;
  // 3D モデル：中心を原点に置き、いちばん長い辺を 1 m として扱う
  const scene = new Scene();
  addMolecule(scene, pr, [-(pr.minX + pr.maxX) / 2, (pr.minY + pr.maxY) / 2, (minZ + maxZ) / 2], true);
  const size = Math.max(w, h, d);
  const half = (FOV / 2) * (Math.PI / 180);
  const cam = Math.hypot(w, h, d) / 2 / size / Math.sin(half);
  // 動かす前に見せる画像：3D にしたときと同じ見え方にするため、背景の白と元素記号は入れない
  const pw = w * sc * PAD, ph = h * sc * PAD;
  const only = el.cloneNode(true) as Element;
  only.querySelectorAll("rect, text").forEach((x) => x.remove());
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${pw}" height="${ph}" viewBox="${cx - pw / 2} ${cy - ph / 2} ${pw} ${ph}">`
    + new XMLSerializer().serializeToString(only) + "</svg>";
  return {
    x: cx - pw / 2, y: cy - ph / 2, w: pw, h: ph, name: st.name, glb: scene.toGlb(),
    png: await bytesOf(await svgTextToPng(svg, pw, ph, 4, null)),
    cam: Math.round(cam * UNIT), mpu: Math.round(1e6 / size),
    viewport: Math.round(size * sc * emu * 2 * cam * Math.tan(half)),
  };
}

const NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
  + 'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
  + 'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
  + 'xmlns:am3d="http://schemas.microsoft.com/office/drawing/2017/model3d"';

function anchor(o: { x: number; y: number; w: number; h: number; id: number; name: string; z: number; back?: boolean }, graphic: string) {
  return `<w:drawing><wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="${o.z}" behindDoc="${o.back ? 1 : 0}" locked="0" layoutInCell="1" allowOverlap="1">`
    + `<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="column"><wp:posOffset>${o.x}</wp:posOffset></wp:positionH>`
    + `<wp:positionV relativeFrom="paragraph"><wp:posOffset>${o.y}</wp:posOffset></wp:positionV>`
    + `<wp:extent cx="${o.w}" cy="${o.h}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>${o.back ? "<wp:wrapTopAndBottom/>" : "<wp:wrapNone/>"}`
    + `<wp:docPr id="${o.id}" name="${esc(o.name)}"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>`
    + `<a:graphic>${graphic}</a:graphic></wp:anchor></w:drawing>`;
}

const xfrm = (w: number, h: number) => `<a:xfrm><a:off x="0" y="0"/><a:ext cx="${w}" cy="${h}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>`;

function picture(rid: string, id: number, name: string, w: number, h: number) {
  return `<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="${id}" name="${esc(name)}"/><pic:cNvPicPr/></pic:nvPicPr>`
    + `<pic:blipFill><a:blip r:embed="${rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>${xfrm(w, h)}</pic:spPr></pic:pic></a:graphicData>`;
}

function light(rgb: [number, number, number], n: number, p: [number, number, number]) {
  return `<am3d:ptLight rad="0"><am3d:clr><a:scrgbClr r="${rgb[0]}" g="${rgb[1]}" b="${rgb[2]}"/></am3d:clr><am3d:intensity n="${n}" d="1000000"/>`
    + `<am3d:pos x="${p[0]}" y="${p[1]}" z="${p[2]}"/></am3d:ptLight>`;
}

function model(p: Camera, glb: string, png: string, w: number, h: number) {
  const one = 'n="1000000" d="1000000"';
  return `<a:graphicData uri="http://schemas.microsoft.com/office/drawing/2017/model3d"><am3d:model3d r:embed="${glb}"><am3d:spPr>${xfrm(w, h)}</am3d:spPr>`
    + `<am3d:camera><am3d:pos x="0" y="0" z="${p.cam}"/><am3d:up dx="0" dy="${UNIT}" dz="0"/><am3d:lookAt x="0" y="0" z="0"/><am3d:perspective fov="${FOV * 60000}"/></am3d:camera>`
    + `<am3d:trans><am3d:meterPerModelUnit n="${p.mpu}" d="1000000"/><am3d:preTrans dx="0" dy="0" dz="0"/><am3d:scale><am3d:sx ${one}/><am3d:sy ${one}/><am3d:sz ${one}/></am3d:scale>`
    + `<am3d:rot/><am3d:postTrans dx="0" dy="0" dz="0"/></am3d:trans>`
    + `<am3d:raster rName="Office3DRenderer" rVer="16.0.8326"><am3d:blip r:embed="${png}"/></am3d:raster><am3d:objViewport viewportSz="${p.viewport}"/>`
    + `<am3d:ambientLight><am3d:clr><a:scrgbClr r="50000" g="50000" b="50000"/></am3d:clr><am3d:illuminance n="500000" d="1000000"/></am3d:ambientLight>`
    + light([100000, 75000, 50000], 9765625, [21959998, 70920001, 16344003])
    + light([40000, 60000, 95000], 12250000, [-37964106, 51130435, 57631972])
    + light([86837, 72700, 100000], 3125000, [-37739122, 58056624, -34769649])
    + "</am3d:model3d></a:graphicData>";
}

/** 図を、線・数値・名前の画像 1 枚（back）と、構造の 3D モデル（parts）に分ける。emu は図の 1 単位の長さ */
async function split(svg: SVGSVGElement, res: DiagramResult, views: (MolViews | undefined)[], showH: boolean, maxWcm: number, maxHcm: number) {
  const { el, w, h } = fullSvg(svg);
  const emu = Math.min((maxWcm * EMU_CM) / w, (maxHcm * EMU_CM) / h);
  const parts: Part[] = [];
  for (const g of Array.from(el.querySelectorAll("[data-mol]"))) {
    const p = await molPart(g, res, views, showH, emu);
    if (!p) continue;
    parts.push(p);
    // 下の画像には、線を隠す白い背景だけを残す
    Array.from(g.children).forEach((c) => { if (c.tagName.toLowerCase() !== "rect") c.remove(); });
  }
  const back = await bytesOf(await svgTextToPng(new XMLSerializer().serializeToString(el), w, h, 3, "#fff"));
  return { w, h, emu, back, parts };
}

/** 図全体を .docx にする */
export async function diagramDocx(svg: SVGSVGElement, res: DiagramResult, views: (MolViews | undefined)[], showH: boolean): Promise<Uint8Array> {
  const { w, h, emu, back, parts } = await split(svg, res, views, showH, PAGE.w - 2 * PAGE.m, PAGE.h - 2 * PAGE.m - 0.8);
  const E = (v: number) => Math.round(v * emu);
  const R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const rels = [`<Relationship Id="rId1" Type="${R}/image" Target="media/image0.png"/>`];
  const files: [string, Uint8Array][] = [["word/media/image0.png", back]];
  let runs = `<w:r>${anchor({ x: 0, y: 0, w: E(w), h: E(h), id: 1, name: "エネルギー図", z: 1000, back: true }, picture("rId1", 1, "エネルギー図", E(w), E(h)))}</w:r>`;
  parts.forEach((p, n) => {
    const k = n + 1, png = `rIdP${k}`, glb = `rIdM${k}`;
    rels.push(`<Relationship Id="${png}" Type="${R}/image" Target="media/image${k}.png"/>`,
      `<Relationship Id="${glb}" Type="http://schemas.microsoft.com/office/2017/06/relationships/model3d" Target="media/model3d${k}.glb"/>`);
    files.push([`word/media/image${k}.png`, p.png], [`word/media/model3d${k}.glb`, p.glb]);
    const at = { x: E(p.x), y: E(p.y), w: E(p.w), h: E(p.h), id: k + 1, name: `3D ${p.name}`, z: 2000 + k };
    runs += `<w:r><mc:AlternateContent><mc:Choice Requires="am3d">${anchor(at, model(p, glb, png, at.w, at.h))}</mc:Choice>`
      + `<mc:Fallback>${anchor(at, picture(png, at.id, at.name, at.w, at.h))}</mc:Fallback></mc:AlternateContent></w:r>`;
  });
  const tw = (cm: number) => Math.round((cm / 2.54) * 1440);
  const doc = `<w:document ${NS}><w:body><w:p>${runs}</w:p><w:sectPr><w:pgSz w:w="${tw(PAGE.w)}" w:h="${tw(PAGE.h)}" w:orient="landscape"/>`
    + `<w:pgMar w:top="${tw(PAGE.m)}" w:right="${tw(PAGE.m)}" w:bottom="${tw(PAGE.m)}" w:left="${tw(PAGE.m)}" w:header="0" w:footer="0" w:gutter="0"/></w:sectPr></w:body></w:document>`;
  const RELS = "http://schemas.openxmlformats.org/package/2006/relationships";
  return zip([
    ["[Content_Types].xml", enc(xml('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      + '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="glb" ContentType="model/gltf.binary"/>'
      + '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'))],
    ["_rels/.rels", enc(xml(`<Relationships xmlns="${RELS}"><Relationship Id="rId1" Type="${R}/officeDocument" Target="word/document.xml"/></Relationships>`))],
    ["word/document.xml", enc(xml(doc))],
    ["word/_rels/document.xml.rels", enc(xml(`<Relationships xmlns="${RELS}">${rels.join("")}</Relationships>`))],
    ...files,
  ]);
}

// ---------------------------------------------------------------- クリップボード用の HTML

const DML = "http://schemas.openxmlformats.org/drawingml/2006/main";
const CANVAS = "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas";
const REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const PT = 12700; // 1 pt の EMU

function base64(b: Uint8Array) {
  let s = "";
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000));
  return btoa(s);
}

/** gfxdata の base64。Word は 76 文字ごとの CRLF（最後にも）がないと読まない。コピーの途中で改行が変わらないように文字参照で書く */
const wrap76 = (s: string) => s.replace(/.{1,76}/g, "$&&#13;&#10;");

type Box = { x: number; y: number; w: number; h: number; id: number; name: string };

/** Word が HTML の図形に付ける o:gfxdata（図形 1 つ、またはグループ 1 つぶんの OOXML を zip にしたもの）。inner は lockedCanvas の中身 */
async function gfxdata(o: Box, inner: string, rels: string, media: [string, Uint8Array][]) {
  const x = `<a:off x="${o.x}" y="${o.y}"/><a:ext cx="${o.w}" cy="${o.h}"/>`;
  const drawing = `<a:graphic xmlns:a="${DML}"><a:graphicData uri="${CANVAS}"><lc:lockedCanvas xmlns:lc="${CANVAS}"><a:nvGrpSpPr><a:cNvPr id="0" name=""/><a:cNvGrpSpPr/></a:nvGrpSpPr>`
    + `<a:grpSpPr><a:xfrm>${x}<a:chOff x="${o.x}" y="${o.y}"/><a:chExt cx="${o.w}" cy="${o.h}"/></a:xfrm></a:grpSpPr>${inner}</lc:lockedCanvas></a:graphicData></a:graphic>`;
  const PKG = "http://schemas.openxmlformats.org/package/2006";
  return wrap76(base64(await zip([
    ["[Content_Types].xml", enc(xml(`<Types xmlns="${PKG}/content-types"><Default Extension="glb" ContentType="model/gltf.binary"/><Default Extension="png" ContentType="image/png"/>`
      + `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>`
      + `<Override PartName="/clipboard/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>`))],
    ["_rels/.rels", enc(xml(`<Relationships xmlns="${PKG}/relationships"><Relationship Id="rId1" Type="${REL}/drawing" Target="clipboard/drawings/drawing1.xml"/></Relationships>`))],
    ["clipboard/drawings/drawing1.xml", enc(xml(drawing))],
    ["clipboard/drawings/_rels/drawing1.xml.rels", enc(xml(`<Relationships xmlns="${PKG}/relationships">${rels}</Relationships>`))],
    ...media,
  ])));
}

function vshape(o: Box, z: number, gfx: string, png: Uint8Array, wrap = "") {
  const pt = (v: number) => (v / PT).toFixed(2) + "pt";
  return `<v:shape id="kn${o.id}" o:spid="_x0000_s${2000 + o.id}" type="#_x0000_t75" alt="${esc(o.name)}" style='position:absolute;margin-left:${pt(o.x)};margin-top:${pt(o.y)};`
    + `width:${pt(o.w)};height:${pt(o.h)};z-index:${z};visibility:visible;mso-wrap-distance-left:0;mso-wrap-distance-top:0;mso-wrap-distance-right:0;mso-wrap-distance-bottom:0;`
    + `mso-position-horizontal:absolute;mso-position-horizontal-relative:text;mso-position-vertical:absolute;mso-position-vertical-relative:text' o:gfxdata="${gfx}">`
    + `<v:imagedata src="data:image/png;base64,${base64(png)}" o:title=""/>${wrap}</v:shape>`;
}

const SHAPETYPE = '<v:shapetype id="_x0000_t75" coordsize="21600,21600" o:spt="75" o:preferrelative="t" path="m@4@5l@4@11@9@11@9@5xe" filled="f" stroked="f"><v:stroke joinstyle="miter"/>'
  + '<v:formulas><v:f eqn="if lineDrawn pixelLineWidth 0"/><v:f eqn="sum @0 1 0"/><v:f eqn="sum 0 0 @1"/><v:f eqn="prod @2 1 2"/><v:f eqn="prod @3 21600 pixelWidth"/>'
  + '<v:f eqn="prod @3 21600 pixelHeight"/><v:f eqn="sum @0 0 1"/><v:f eqn="prod @6 1 2"/><v:f eqn="prod @7 21600 pixelWidth"/><v:f eqn="sum @8 21600 0"/>'
  + '<v:f eqn="prod @7 21600 pixelHeight"/><v:f eqn="sum @10 21600 0"/></v:formulas><v:path o:extrusionok="f" gradientshapeok="t" o:connecttype="rect"/><o:lock v:ext="edit" aspectratio="t"/></v:shapetype>';

const at = (o: Box) => `<a:xfrm><a:off x="${o.x}" y="${o.y}"/><a:ext cx="${o.w}" cy="${o.h}"/></a:xfrm>`;
const relImg = (id: string, n: string) => `<Relationship Id="${id}" Type="${REL}/image" Target="../media/${n}"/>`;
const relGlb = (id: string, n: string) => `<Relationship Id="${id}" Type="http://schemas.microsoft.com/office/2017/06/relationships/model3d" Target="../media/${n}"/>`;

/** lockedCanvas に入れる 3D モデル 1 つ。glb・png は関係（rels）の番号 */
function modelFrame(o: Box, cam: Camera, glb: string, png: string) {
  const g = model(cam, glb, png, o.w, o.h).replace("<am3d:model3d ", `<am3d:model3d xmlns:am3d="http://schemas.microsoft.com/office/drawing/2017/model3d" xmlns:r="${REL}" `);
  return `<a:graphicFrame><a:nvGraphicFramePr><a:cNvPr id="${o.id}" name="${esc(o.name)}"/><a:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></a:cNvGraphicFramePr></a:nvGraphicFramePr>`
    + `<a:graphic>${g}</a:graphic>${at(o)}</a:graphicFrame>`;
}

/** 図形 1 つ（id は kn1）を、Word が読む HTML に包む。whole は Word 以外に貼ったときの画像 */
function clipHtml(o: Box, shape: string, whole: Uint8Array) {
  return '<html xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word" xmlns="http://www.w3.org/TR/REC-html40">'
    + `<body><p class=MsoNormal><!--[if gte vml 1]>${SHAPETYPE}${shape}<![endif]--><![if !vml]><img v:shapes="kn1" width=${Math.round(o.w / 9525)} height=${Math.round(o.h / 9525)} src="data:image/png;base64,${base64(whole)}"><![endif]></p></body></html>`;
}

/** 図全体を、Word に貼ると、構造が 3D モデルのまま 1 つのグループになる HTML にする。Word が自分で書く HTML（VML の図形＋o:gfxdata）と同じ形。
 *  Word 以外に貼ったときは、gfxdata を読めないので図全体の画像（whole、png）になる。max は図の大きさの上限（cm）。
 *  img の v:shapes は、画像が 3D の図とは別にもう 1 枚入らないようにするためのもの。 */
export async function diagramHtml(svg: SVGSVGElement, res: DiagramResult, views: (MolViews | undefined)[], showH: boolean, max: { w: number; h: number }, whole: Uint8Array): Promise<string> {
  const { w, h, emu, back, parts } = await split(svg, res, views, showH, max.w, max.h);
  const E = (v: number) => Math.round(v * emu);
  const bg: Box = { x: 0, y: 0, w: E(w), h: E(h), id: 1, name: "エネルギー図" };
  // 画像と全部の構造を 1 つのグループに入れる。ばらばらだと、図全体を動かしたり大きさを変えたりしにくい
  const media: [string, Uint8Array][] = [["clipboard/media/image1.png", back]];
  let rels = relImg("rId1", "image1.png");
  let items = `<a:pic><a:nvPicPr><a:cNvPr id="2" name="線と文字"/><a:cNvPicPr/></a:nvPicPr><a:blipFill><a:blip xmlns:r="${REL}" r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></a:blipFill>`
    + `<a:spPr>${at(bg)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></a:spPr></a:pic>`;
  parts.forEach((p, n) => {
    const o: Box = { x: E(p.x), y: E(p.y), w: E(p.w), h: E(p.h), id: n + 3, name: `3D ${p.name}` };
    const glb = `rId${2 * n + 2}`, png = `rId${2 * n + 3}`;
    items += modelFrame(o, p, glb, png);
    rels += relGlb(glb, `model3d${n + 1}.glb`) + relImg(png, `image${n + 2}.png`);
    media.push([`clipboard/media/image${n + 2}.png`, p.png], [`clipboard/media/model3d${n + 1}.glb`, p.glb]);
  });
  const ext = `<a:off x="0" y="0"/><a:ext cx="${bg.w}" cy="${bg.h}"/><a:chOff x="0" y="0"/><a:chExt cx="${bg.w}" cy="${bg.h}"/>`;
  const group = `<a:grpSp><a:nvGrpSpPr><a:cNvPr id="1" name="${bg.name}"/><a:cNvGrpSpPr/></a:nvGrpSpPr><a:grpSpPr><a:xfrm>${ext}</a:xfrm></a:grpSpPr>${items}</a:grpSp>`;
  const shape = vshape(bg, 1, await gfxdata(bg, group, rels, media), whole, '<w:wrap type="topAndBottom"/>');
  return clipHtml(bg, shape, whole);
}

const CM_PER_A = 1; // 構造だけを貼るときの大きさ（1 Å の長さの上限、cm）

/** 構造 1 つ（軌道の面があればそれも）を、Word に貼ると 3D モデルになる HTML にする。1 つだけなのでグループにはせず、
 *  貼ったあとそのままマウスで回せる。max は大きさの上限（cm） */
export async function structureHtml(scene: Scene, name: string, max = { w: 14, h: 11 }): Promise<string> {
  const [w0, h0, d0] = scene.center();
  const size = Math.max(w0, h0, d0);
  const half = (FOV / 2) * (Math.PI / 180);
  const dist = Math.hypot(w0, h0, d0) / 2 / Math.sin(half);
  // 遠近をつけたときの広がり（手前のものは大きく見える）に合わせて枠を決める
  let mx = 0, my = 0;
  for (const { pos } of scene.parts()) for (let k = 0; k < pos.length; k += 3) {
    const f = dist / (dist - pos[k + 2]);
    mx = Math.max(mx, Math.abs(pos[k]) * f);
    my = Math.max(my, Math.abs(pos[k + 1]) * f);
  }
  const w = 2 * mx * 1.02, h = 2 * my * 1.02;
  const emu = Math.min(CM_PER_A * EMU_CM, (max.w * EMU_CM) / w, (max.h * EMU_CM) / h);
  const canvas = renderScene(scene, dist, w, h, 1100 / Math.max(w, h));
  const png = await bytesOf(await new Promise<Blob>((ok, ng) => canvas.toBlob((b) => (b ? ok(b) : ng(new Error("画像を作れませんでした"))), "image/png")));
  const o: Box = { x: 0, y: 0, w: Math.round(w * emu), h: Math.round(h * emu), id: 1, name: `3D ${name}` };
  const cam: Camera = { cam: Math.round((dist / size) * UNIT), mpu: Math.round(1e6 / size), viewport: Math.round(emu * 2 * dist * Math.tan(half)) };
  const gfx = await gfxdata(o, modelFrame(o, cam, "rId1", "rId2"), relGlb("rId1", "model3d1.glb") + relImg("rId2", "image1.png"),
    [["clipboard/media/image1.png", png], ["clipboard/media/model3d1.glb", scene.toGlb()]]);
  return clipHtml(o, vshape(o, 1, gfx, png, '<w:wrap type="topAndBottom"/>'), png);
}

/** 手を加えずに HTML をクリップボードへ入れる（navigator.clipboard は Word 用の部分を消してしまう）。ボタンを押した直後でないと false */
export function copyHtml(html: string, plain: string): boolean {
  let done = false;
  const on = (e: ClipboardEvent) => {
    e.preventDefault();
    e.stopImmediatePropagation();
    e.clipboardData?.setData("text/html", html);
    e.clipboardData?.setData("text/plain", plain);
    done = true;
  };
  document.addEventListener("copy", on, true);
  try { return document.execCommand("copy") && done; } finally { document.removeEventListener("copy", on, true); }
}
