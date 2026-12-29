const $ = (selector) => document.querySelector(selector);
const glyphs = {
  dialogue:
    "M5 4h11a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H9l-5 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M22 9v8a2 2 0 0 1-2 2v3l-5-3h-5",
  keyboard:
    "M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M8 15h8",
  camera: "M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  plane: "M21 3 2 11l7 3 3 7 9-18z M9 14 21 3",
  undo: "M9 5 4 10l5 5M4 10h10a6 6 0 0 1 0 12h-2",
  redo: "m15 5 5 5-5 5m5-5H10a6 6 0 0 0 0 12h2",
  video: "M5 5h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm12 5 5-3v10l-5-3",
  gift: "M3 8h18v4H3zm2 4v9h14v-9M12 8v13M12 8C1 8 5-4 12 8Zm0 0c11 0 7-12 0 0Z",
  check: "m5 12 4 4L19 6",
  double: "m1 12 5 5 10-10m-5 9 2 2L23 7",
  cloud: "M8 18H6a5 5 0 0 1-.7-9.9 7 7 0 0 1 13.4 1.5A4.2 4.2 0 0 1 19 18h-1m-9-4 2.5 2.5L16 12",
  play: "M6 4a1 1 0 0 1 1.55-.83l12.1 8a1 1 0 0 1 0 1.66l-12.1 8A1 1 0 0 1 6 20z",
  pause: "M6 4h4v16H6zM14 4h4v16h-4z",
  previous: "M5 5v14M19 5 9 12l10 7z",
  next: "M19 5v14M5 5l10 7-10 7z",
  expand: "M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5",
  shrink: "M9 4v5H4m11-5v5h5M4 15h5v5m6 0v-5h5",
  plus: "M5 12h14M12 5v14",
  close: "M6 6l12 12M6 18 18 6",
  up: "m6 14 6-6 6 6",
  down: "m6 10 6 6 6-6",
  right: "m9 6 6 6-6 6",
  back: "M20 12H4m7-7-7 7 7 7",
  edit: "m14 5 5 5M4 20l5-1L21 7a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15z",
  settings:
    "M3 7h3m5 0h10M3 17h10m5 0h3M11 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Zm7 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z",
  list: "M4 6h.1M4 12h.1M4 18h.1M9 6h12M9 12h12M9 18h12",
  trash: "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  grip: "M9 5h.01M15 5h.01M9 12h.01M15 12h.01M9 19h.01M15 19h.01",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  upload: "M12 15V3m-5 5 5-5 5 5M4 15v5h16v-5",
  file: "M6 3h8l5 5v13H5V3zm8 0v6h5M9 14h6m-3-3v6",
};
function icon(name, size = 20) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const path = document.createElementNS(ns, "path");
  const props = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    "aria-hidden": true,
    fill: ["play", "pause", "previous", "next"].includes(name) ? "currentColor" : "none",
    stroke: "currentColor",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "stroke-width": name === "more" ? 3.6 : name === "grip" ? 3 : 1.85,
  };
  for (const [k, v] of Object.entries(props)) svg.setAttribute(k, v);
  path.setAttribute("d", glyphs[name]);
  svg.append(path);
  return svg;
}
function el(tag, cls, ...children) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.append(...children);
  return n;
}
function button(label, cls, fn, glyph, iconOnly = false) {
  const b = el("button", cls);
  b.type = "button";
  if (glyph) b.append(icon(glyph, 18));
  if (iconOnly) {
    b.title = label;
    b.setAttribute("aria-label", label);
  } else b.append(label);
  b.onclick = fn;
  return b;
}

const pad = (num) => String(num).padStart(2, "0");
const stamp = (ms) => pad(Math.floor(ms / 60000)) + ":" + pad(Math.floor(ms / 1000) % 60);

function saveLink(url, name) {
  const a = el("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
}

function input(type, value, attrs = {}) {
  const node = el(type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") node.type = type;
  Object.assign(node, attrs);
  node.value = value;
  return node;
}
function field(name, node) {
  return el("label", "field", name, node);
}

export function preciseTime(ms) {
  const fraction = String(Math.floor(ms) % 1000)
    .padStart(3, "0")
    .replace(/0+$/, "");
  return stamp(ms) + (fraction ? "," + fraction : "");
}

export { $, button, el, field, icon, input, saveLink, stamp };
