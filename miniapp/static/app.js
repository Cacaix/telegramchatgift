"use strict";

const $ = (selector) => document.querySelector(selector);
const tg = window.Telegram?.WebApp;
const glyphs = {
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
    fill: ["play", "pause"].includes(name) ? "currentColor" : "none",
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
document.querySelectorAll("[data-icon]").forEach((b) => b.prepend(icon(b.dataset.icon)));
const clone = (obj) => JSON.parse(JSON.stringify(obj));
const pad = (num) => String(num).padStart(2, "0");
const stamp = (ms) => pad(Math.floor(ms / 60000)) + ":" + pad(Math.floor(ms / 1000) % 60);
const prettyDate = (s) =>
  new Date(s + "T12:00:00").toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
const titles = {
  "love-heart": "Сердце",
  "red-rose": "Роза",
  "gift-box": "Коробка с подарком",
  "teddy-bear": "Мишка",
  "diamond-ring": "Кольцо",
  "bouquet-of-flowers": "Букет",
  "champagne-bottle": "Шампанское",
  "birthday-cake": "Торт",
  gem: "Бриллиант",
  trophy: "Кубок",
};
const giftName = (g) =>
  g?.kind === "regular"
    ? titles[g.asset.split("@")[0]] || titles[g.title.toLowerCase().replaceAll(" ", "-")] || g.title
    : g?.edition
      ? g.title + " #" + String(g.edition).replace(/\B(?=(\d{3})+(?!\d))/g, " ")
      : g?.title || "Подарок";
const giftInfo = (g) =>
  !g ? "Выберите подарок заново" : g.kind === "regular" ? g.stars + " Stars" : g.model;
const sheet = $("#sheet"),
  content = $("#content"),
  main = $("main");
const auth = tg?.initData ? { Authorization: "tma " + tg.initData } : {};
let telegramGifts = false;
let liveAvailable = false;
let previewDrafts = [];
let draft,
  storeKey,
  gifts = new Map(),
  undo = [],
  redo = [],
  toastTimer;
let clock = 0,
  playing = false,
  animationId,
  generation = 0,
  renderController,
  resultUrl,
  goBack;
const sources = new Map(),
  instances = new Map();
const errorText = {
  IME_UNAVAILABLE: "На этом рендерере нет FlorisBoard. Выключите клавиатуру и повторите попытку.",
  KEY_UNAVAILABLE: "Используйте русские или английские буквы, цифры и знаки .,?!:;- без двойных пробелов.",
  DRAFT_UNDERSAMPLED: "Недостаточно времени на нажатия. Увеличьте паузу перед отправкой.",
  GIFT_REFERENCE: "Проверьте ссылку t.me/nft/… или укажите числовой ID подарка.",
  GIFT_NOT_FOUND: "Telegram не нашёл этот подарок. Проверьте ссылку или номер.",
  GIFT_UNSUPPORTED: "Формат этого подарка пока не поддерживается.",
  GIFT_BUSY: "Telegram занят. Подождите пару секунд и повторите запрос.",
  GIFT_LIMIT: "В одной сцене можно использовать до восьми разных подарков из Telegram.",
  TELEGRAM_UNAVAILABLE: "Нет ответа от Telegram. Повторите попытку позже.",
  OPEN_IN_TELEGRAM: "Откройте студию заново через меню бота в Telegram.",
  ACCESS_DENIED: "Этот аккаунт не имеет доступа к студии.",
  WORKER_BUSY: "Сейчас создаётся другое видео. Повторите через несколько секунд.",
  NOT_READY: "Рендерер временно недоступен. Черновик останется на устройстве. Повторите попытку позже.",
  WARMING_UP: "Рендерер ещё запускается. Попробуйте через несколько секунд.",
  LAYOUT_OVERFLOW: "Сообщение не помещается на экране. Сократите текст.",
  ASSET_MISSING: "Одного из подарков больше нет в каталоге. Выберите другой.",
  INVALID_ORIGIN: "Адрес не совпадает с настройками студии.",
  EXPIRED: "Срок ссылки истёк. Создайте видео заново.",
  DELIVERY_BUSY: "Бот отправляет другой файл. Попробуйте через несколько секунд.",
  DELIVERY_FAILED: "Не удалось подтвердить отправку. Проверьте чат с ботом или скачайте в браузере.",
  BOT_CHAT_UNAVAILABLE: "Откройте личный чат с ботом, нажмите «Старт» и повторите отправку.",
  DOCUMENT_LIMIT: "Этот файл слишком большой для бота. Скачайте его в браузере.",
};
async function request(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { ...auth, ...options.headers } });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(errorText[err.code] || err.message || "Ошибка сервера. Попробуйте ещё раз.");
  }
  return response;
}
function toast(text) {
  clearTimeout(toastTimer);
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 3600);
}
function artwork(ref, mode = "still") {
  const box = el("div", "art");
  const fallback = icon("gift");
  fallback.classList.add("placeholder");
  box.append(fallback);
  if (!window.lottie || !gifts.has(ref)) return box;
  if (!sources.has(ref)) {
    sources.set(
      ref,
      request("./app/gifts/" + ref)
        .then((r) => r.json())
        .catch(() => {
          sources.delete(ref);
          return null;
        }),
    );
  }
  sources.get(ref).then((data) => {
    if (!box.isConnected || !data) return;
    box.replaceChildren();
    const item = lottie.loadAnimation({
      container: box,
      renderer: "svg",
      animationData: clone(data),
      loop: false,
      autoplay: false,
      rendererSettings: { progressiveLoad: false, hideOnTransparent: true },
    });
    instances.set(box, item);
    const still = Math.min(
      item.totalFrames - 1,
      Math.floor(item.frameRate * (ref === "love-heart@1" ? 2.45 : 1.45)),
    );
    if (mode === "animate" && !matchMedia("(prefers-reduced-motion: reduce)").matches) item.play();
    else item.goToAndStop(still, true);
    if (mode === "hover") {
      const owner = box.parentElement;
      owner.onpointerenter = () => {
        if (!matchMedia("(prefers-reduced-motion: reduce)").matches) item.goToAndPlay(0, true);
      };
      owner.onpointerleave = () => item.goToAndStop(still, true);
    }
  });
  return box;
}
new MutationObserver(() => {
  for (const [box, anim] of instances)
    if (!box.isConnected) {
      instances.delete(box);
      anim.destroy();
    }
}).observe(document.body, { subtree: true, childList: true });
function example() {
  const ref = gifts.has("love-heart@1") ? "love-heart@1" : gifts.keys().next().value;
  return {
    schema: "scene.v1",
    id: "mini-chat",
    purpose: "private-demo",
    chatDate: "2026-02-14",
    selfId: "me",
    participants: [
      { id: "peer", name: "Мира", status: "online" },
      { id: "me", name: "Саша" },
    ],
    keyboard: { mode: "off" },
    output: { profile: "android-xhdpi-dark-v1", fps: 30, durationMs: 9000 },
    events: [
      {
        id: "first",
        senderId: "peer",
        kind: "message",
        text: "У меня для тебя сюрприз!",
        atMs: 0,
        chatTime: "19:00",
      },
      {
        id: "reply",
        senderId: "me",
        kind: "message",
        text: "Интересно, какой?",
        atMs: 1500,
        chatTime: "19:00",
      },
      {
        id: "surprise",
        senderId: "peer",
        atMs: 3000,
        chatTime: "19:01",
        ...(ref
          ? { kind: "gift", asset: ref, caption: "Для тебя, с любовью!" }
          : { kind: "message", text: "Билеты на концерт!" }),
      },
      {
        id: "thanks",
        senderId: "me",
        kind: "message",
        text: "Вау! Спасибо!",
        atMs: 6500,
        chatTime: "19:01",
      },
    ],
  };
}
function actor(id) {
  return draft.participants.find((p) => p.id === id);
}
function people() {
  return [...draft.participants].sort(
    (a, b) => Number(a.id === draft.selfId) - Number(b.id === draft.selfId),
  );
}
const statuses = new Map([
  ["", "Постановка"],
  ["online", "в сети"],
  ["demo", "демонстрация"],
  ["recently", "был недавно"],
  ["long_ago", "был давно"],
  ["very_long_ago", "был очень давно"],
]);
function portrait(person, node = el("span", "avatar")) {
  if (person.avatar) {
    const photo = el("img");
    photo.alt = "";
    photo.src = person.avatar;
    node.replaceChildren(photo);
  } else node.replaceChildren(Array.from(person.name.trim())[0] || "?");
  return node;
}
async function squarePhoto(file) {
  if (!file || !/^image\/(jpeg|png|webp)$/.test(file.type) || file.size > 12 * 1024 * 1024)
    throw new Error("Выберите JPEG, PNG или WebP до 12 МБ.");
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const w = img.naturalWidth,
      h = img.naturalHeight,
      size = Math.min(w, h);
    const canvas = el("canvas");
    canvas.width = canvas.height = 256;
    const ctx = canvas.getContext("2d", { alpha: false });
    ctx.fillStyle = "#1c2936";
    ctx.fillRect(0, 0, 256, 256);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, (w - size) / 2, (h - size) / 2, size, size, 0, 0, 256, 256);
    return canvas.toDataURL("image/jpeg", 0.88);
  } catch {
    throw new Error("Не удалось открыть фото. Выберите другое изображение.");
  } finally {
    URL.revokeObjectURL(url);
  }
}
function profileEditor(person, name, me, submit) {
  const role = me ? "Вы" : "Собеседник";
  const file = input("file", "", { accept: "image/jpeg,image/png,image/webp", hidden: true });
  const photo = portrait(person);
  const pick = button("Фото · " + role, "pick-photo", () => file.click(), null, true);
  pick.append(photo, el("span", "camera", icon("camera", 15)));
  const remove = button("Удалить", "remove-photo", () => {
    delete person.avatar;
    refresh();
  });
  remove.setAttribute("aria-label", "Удалить фото · " + role);
  const refresh = () => {
    portrait({ ...person, name: name.value }, photo);
    remove.hidden = !person.avatar;
  };
  name.oninput = refresh;
  refresh();
  file.onchange = async () => {
    if (!file.files.length) return;
    pick.disabled = submit.disabled = true;
    try {
      person.avatar = await squarePhoto(file.files[0]);
      refresh();
    } catch (err) {
      if (pick.isConnected) showError(err);
    } finally {
      file.value = "";
      pick.disabled = false;
      submit.disabled = !!content.querySelector(".pick-photo:disabled");
    }
  };
  const status = el("select");
  status.setAttribute("aria-label", "Статус · " + role);
  for (const [id, label] of statuses) status.append(new Option(label, id));
  status.value = person.status || "";
  status.onchange = () => {
    if (status.value) person.status = status.value;
    else delete person.status;
  };
  return el(
    "div",
    me ? "person-editor me" : "person-editor",
    el("div", "photo-control", file, pick, remove),
    el("div", "person-fields", field(role, name), status),
  );
}
// Match the frame allocation in studio.staging.domain. Never move a send time
// or rewrite the message to make it fit the keyboard.
function typingSlots(s) {
  const fps = s.output.fps;
  const frame = (ms) => Math.ceil((ms * fps) / 1000);
  const slots = [];
  s.events.forEach((e, i) => {
    if (e.kind !== "message" || e.senderId !== s.selfId) return;
    const send = frame(e.atMs);
    const start = Math.max(frame(s.events[i - 1]?.atMs || 0) + 1, send - frame(180 * e.text.length + 160));
    const span = send - start;
    const reason = /[^а-яА-ЯёЁa-zA-Z0-9 .,?!:;-]|  /.test(e.text)
      ? errorText.KEY_UNAVAILABLE
      : span < 2 * e.text.length
        ? errorText.DRAFT_UNDERSAMPLED
        : "";
    slots.push({ e, start, span, reason });
  });
  return slots;
}
function setTyping(s, previous) {
  // Keep the author's exclusions when a scene imported with a subset is edited.
  const excluded = new Set(
    previous
      ? typingSlots(previous)
          .filter(({ e, reason }) => !reason && !previous.keyboard.replyIds.includes(e.id))
          .map(({ e }) => e.id)
      : [],
  );
  const ids = typingSlots(s)
    .filter(({ e, reason }) => !reason && !excluded.has(e.id))
    .map((slot) => slot.e.id);
  s.keyboard = ids.length ? { mode: "live", replyIds: ids } : { mode: "off" };
}
function drawKeyboard() {
  const enabled = draft.keyboard.mode === "live";
  const toggle = $("#keyboardToggle");
  toggle.hidden = !liveAvailable && !enabled;
  toggle.setAttribute("aria-checked", String(enabled));
  const slots = typingSlots(draft);
  const selected = new Set(draft.keyboard.replyIds);
  $("#keyboardHint").textContent = !enabled
    ? "Показывать нажатия в MP4"
    : !liveAvailable
      ? "FlorisBoard недоступна на этом рендерере"
      : "Набор в MP4 · " + selected.size + " из " + slots.length + " исходящих";
  $(".live-composer").hidden = !enabled;
  previewDrafts = [];
  for (const { e, start, span } of slots) {
    if (!selected.has(e.id)) continue;
    for (let i = 0; i < e.text.length; i++) {
      const down = start + Math.floor((i * span) / e.text.length);
      const end = start + Math.floor(((i + 1) * span) / e.text.length);
      const release = down + Math.ceil((end - down) / 2);
      previewDrafts.push({
        at: Math.floor((release * 1000) / draft.output.fps),
        text: e.text.slice(0, i + 1),
      });
    }
    previewDrafts.push({ at: e.atMs, text: "" });
  }
}
function toggleKeyboard() {
  const next = clone(draft);
  if (next.keyboard.mode === "live") next.keyboard = { mode: "off" };
  else {
    setTyping(next);
    const slots = typingSlots(next);
    if (next.keyboard.mode === "off") return toast(slots[0]?.reason || "Добавьте исходящее сообщение.");
    if (slots.length !== next.keyboard.replyIds.length)
      toast("Реплики без значка клавиатуры появятся сразу.");
  }
  commit(next);
}
function validate(s) {
  if (
    s?.schema !== "scene.v1" ||
    s.purpose !== "private-demo" ||
    !["off", "live"].includes(s.keyboard?.mode) ||
    s.output?.profile !== "android-xhdpi-dark-v1" ||
    ![24, 30].includes(s.output.fps) ||
    !Array.isArray(s.participants) ||
    s.participants.length !== 2 ||
    !Array.isArray(s.events)
  )
    throw new Error("Выберите сцену scene.v1 с двумя участниками, private-demo и клавиатурой off или live.");
  const validId = (id) => typeof id === "string" && /^[a-z][a-z0-9_-]{0,63}$/.test(id);
  const names = new Set(s.participants.map((p) => p.id));
  if (
    !names.has(s.selfId) ||
    names.size !== 2 ||
    s.participants.some(
      (p) => !validId(p.id) || typeof p.name !== "string" || !p.name.trim() || p.name.length > 128,
    )
  )
    throw new Error("Проверьте имена и идентификаторы участников.");
  for (const p of s.participants) {
    if ("status" in p && (!p.status || !statuses.has(p.status)))
      throw new Error("Выберите статус из списка.");
    if (
      "avatar" in p &&
      (typeof p.avatar !== "string" ||
        p.avatar.length > 174787 ||
        !/^data:image\/(jpeg|png);base64,[A-Za-z0-9+/]+={0,2}$/.test(p.avatar))
    )
      throw new Error("Выберите фото заново.");
  }
  if (
    new Set(s.events.map((e) => e.asset).filter((a) => typeof a === "string" && a.startsWith("tg-"))).size > 8
  )
    throw new Error(errorText.GIFT_LIMIT);
  if (!s.chatDate) s.chatDate = "2025-12-25";
  if (
    !/^\d{4}-\d\d-\d\d$/.test(s.chatDate) ||
    s.chatDate < "1970-01-02" ||
    s.chatDate > "2038-01-18" ||
    isNaN(Date.parse(s.chatDate)) ||
    new Date(s.chatDate).toISOString().slice(0, 10) !== s.chatDate
  )
    throw new Error("Укажите дату со 2 января 1970 до 18 января 2038 года.");
  if (
    !s.events.length ||
    s.events.length > 200 ||
    new Set(s.events.map((e) => e.id)).size !== s.events.length
  )
    throw new Error("В сценарии должно быть от 1 до 200 событий с разными ID.");
  let min = 0,
    time = "00:00";
  for (const row of s.events) {
    if (!validId(row.id) || !names.has(row.senderId) || !["message", "gift"].includes(row.kind))
      throw new Error("Проверьте событие и отправителя.");
    if (!Number.isInteger(row.atMs) || row.atMs < min)
      throw new Error("Между событиями нужно оставить хотя бы 0,25 секунды.");
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(row.chatTime) || row.chatTime < time)
      throw new Error("Время в чате должно идти по порядку.");
    if (row.kind === "gift" && !gifts.has(row.asset) && !/^tg-[0-9a-f]{40}@1$/.test(row.asset))
      throw new Error(errorText.ASSET_MISSING);
    const text = row.kind === "gift" ? row.caption : row.text;
    if (
      (row.kind === "message" || text !== undefined) &&
      (typeof text !== "string" || !text.trim() || text.length > (row.kind === "gift" ? 128 : 4096))
    )
      throw new Error("Проверьте текст сообщения или подпись подарка.");
    time = row.chatTime;
    min = row.atMs + 250;
  }
  if (!Number.isInteger(s.output.durationMs) || s.output.durationMs > 120000)
    throw new Error("Максимальная длина ролика — 120 секунд.");
  if (s.output.durationMs < min + (s.events.at(-1).kind === "gift" ? 220 : 0))
    throw new Error("Увеличьте длительность ролика, чтобы последнее событие попало в кадр.");
  if (s.keyboard.mode === "live") {
    const ids = s.keyboard.replyIds;
    if (!Array.isArray(ids) || !ids.length) throw new Error("Выберите исходящие реплики для набора.");
    const chosen = typingSlots(s).filter((slot) => ids.includes(slot.e.id));
    if (chosen.length !== ids.length || chosen.some((slot, i) => slot.e.id !== ids[i]))
      throw new Error("Проверьте порядок исходящих сообщений для набора.");
    const skipped = chosen.find((slot) => slot.reason);
    if (skipped) throw new Error(skipped.reason);
  }
}
function save() {
  try {
    localStorage.setItem(storeKey, JSON.stringify(draft));
    $("#saved").replaceChildren(icon("cloud", 18), "Сохранено");
  } catch {
    $("#saved").textContent = "Без автосохранения";
  }
}
function commit(next, imported = false) {
  if (!imported && next.keyboard.mode === "live" && draft.keyboard.mode === "live") {
    setTyping(next, draft);
    if (next.keyboard.mode === "off") toast("Клавиатура выключена. Нет подходящих исходящих реплик.");
  }
  validate(next);
  undo.push(draft);
  if (undo.length > 40) undo.shift();
  redo = [];
  draft = next;
  save();
  draw();
  dismiss();
  tg?.HapticFeedback?.selectionChanged();
}
function historyStep(from, to) {
  if (!from.length || sheet.open) return;
  to.push(draft);
  draft = from.pop();
  save();
  draw();
}
function move(from, to) {
  if (to < 0 || to >= draft.events.length || from === to) return;
  const next = clone(draft);
  const times = next.events.map(({ atMs, chatTime }) => ({ atMs, chatTime }));
  next.events.splice(to, 0, next.events.splice(from, 1)[0]);
  next.events.forEach((e, i) => Object.assign(e, times[i]));
  try {
    commit(next);
  } catch (err) {
    if (sheet.open) showError(err);
    else toast(err.message);
  }
}
function drag(handle, row, index) {
  let y = 0,
    dest = index;
  handle.onpointerdown = (e) => {
    if (e.button !== 0) return;
    y = e.clientY;
    dest = index;
    handle.setPointerCapture(e.pointerId);
    row.classList.add("dragging");
  };
  handle.onpointermove = (e) => {
    if (!handle.hasPointerCapture(e.pointerId)) return;
    row.style.transform = "translateY(" + (e.clientY - y) + "px)";
    const list = $("#events"),
      box = list.getBoundingClientRect();
    if (e.clientY < box.top + 25) list.scrollTop -= 8;
    if (e.clientY > box.bottom - 25) list.scrollTop += 8;
    dest = Math.max(
      0,
      Math.min(
        list.children.length - 1,
        Math.floor((e.clientY - box.top + list.scrollTop) / row.offsetHeight),
      ),
    );
  };
  handle.onlostpointercapture = () => {
    row.classList.remove("dragging");
    row.style.transform = "";
    move(index, dest);
  };
  handle.onpointercancel = () => {
    dest = index;
  };
}
function draw() {
  stop();
  drawKeyboard();
  $("#undo").disabled = !undo.length;
  $("#redo").disabled = !redo.length;
  $("#export").disabled = false;
  const [peer] = people();
  $("#people").replaceChildren(
    ...people().map((p) => {
      const me = p.id === draft.selfId;
      const b = button("", "actor" + (me ? " me" : ""), () => settings(p.id));
      b.append(
        portrait(p),
        el("span", "actor-name", el("small", "", me ? "Вы" : "Собеседник"), el("strong", "", p.name)),
        icon("edit", 16),
      );
      return b;
    }),
  );
  $("#events").replaceChildren(
    ...draft.events.map((e, i) => {
      const who = actor(e.senderId);
      const line = el("div", "line" + (e.senderId === draft.selfId ? " me" : ""));
      const handle = button("Изменить порядок", "grip", () => editEvent(i), "grip", true);
      drag(handle, line, i);
      const b = button("", "event", () => editEvent(i));
      if (e.kind === "gift") b.append(artwork(e.asset));
      const label =
        e.kind === "gift" ? giftName(gifts.get(e.asset)) + (e.caption ? " · " + e.caption : "") : e.text;
      b.append(
        el(
          "span",
          "event-body",
          el("span", "meta", el("b", "truncate", who.name), el("small", "", e.chatTime)),
          el("span", "event-text truncate", label),
        ),
      );
      if (draft.keyboard.replyIds?.includes(e.id)) {
        const key = icon("keyboard", 16);
        key.classList.add("typed-message");
        b.querySelector(".meta").append(key);
        b.title = "С набором на клавиатуре";
      }
      line.append(
        handle,
        b,
        button(stamp(e.atMs), "time", () => editEvent(i)),
        button("Изменить событие " + (i + 1), "ico", () => editEvent(i), "more", true),
      );
      return line;
    }),
  );
  portrait(peer, $("#profile"));
  $("#presence").textContent = statuses.get(peer.status || "");
  $("#presence").classList.toggle("online", peer.status === "online");
  $("#stageMark").hidden = !peer.status;
  $("#contact").textContent = peer.name;
  $("#dimensions").textContent = "720 × 1600  ·  " + draft.output.fps + " fps";
  $("#duration").textContent = stamp(draft.output.durationMs);
  $("#seek").max = draft.output.durationMs;
  seek(draft.output.durationMs, true);
}
function shelf() {
  $("#shelf").hidden = !gifts.size;
  $("#allGifts").replaceChildren("Все " + gifts.size, icon("right", 16));
  const order = ["love-heart", "teddy-bear", "gift-box", "red-rose", "diamond-ring", "birthday-cake"].map(
    (s) => s + "@1",
  );
  const list = [...new Set([...order, ...gifts.keys()])].filter((ref) => gifts.has(ref)).slice(0, 6);
  $("#quick").replaceChildren(
    ...list.map((ref) => {
      const b = button(giftName(gifts.get(ref)), "quick", () => editEvent(-1, ref), null, true);
      b.append(artwork(ref, "hover"));
      return b;
    }),
  );
}
const patterns = new Map();
async function patternImage(ref) {
  const data = await (await request("./app/patterns/" + ref)).json();
  const tile = el("div");
  const item = lottie.loadAnimation({
    container: tile,
    renderer: "svg",
    animationData: data,
    autoplay: false,
    loop: false,
  });
  try {
    item.goToAndStop(0, true);
    const svg = tile.querySelector("svg");
    // Include empty space around each symbol when tiling the alpha mask.
    svg.setAttribute("viewBox", [-data.w * 0.4, -data.h * 0.4, data.w * 1.8, data.h * 1.8].join(" "));
    return "data:image/svg+xml;base64," + btoa(new XMLSerializer().serializeToString(svg));
  } finally {
    item.destroy();
  }
}
function chatItem(e, i) {
  const mine = e.senderId === draft.selfId;
  if (e.kind === "message") {
    const bubble = el("div", "bubble" + (mine ? " mine" : ""), e.text);
    bubble.onclick = () => editEvent(i);
    const time = el("small", "", e.chatTime);
    if (mine) time.append(icon("double", 14));
    bubble.append(time);
    return bubble;
  }
  const g = gifts.get(e.asset);
  const b = button("", "gift-chat", () => editEvent(i));
  if (!g) {
    b.append(el("span", "service", "Загрузите подарок заново"));
    return b;
  }
  const sender = actor(e.senderId).name;
  const card = el(
    "div",
    "gift-card",
    artwork(e.asset, playing ? "animate" : "still"),
    el("strong", "truncate", "Подарок от " + sender),
  );
  if (g.kind === "collectible") {
    card.classList.add("collectible");
    if (g.palette) {
      card.style.setProperty("--center", g.palette.center);
      card.style.setProperty("--edge", g.palette.edge);
      const pattern = el("div", "pattern");
      card.append(pattern);
      if (!patterns.has(e.asset))
        patterns.set(
          e.asset,
          patternImage(e.asset).catch(() => null),
        );
      patterns.get(e.asset).then((image) => {
        if (image && pattern.isConnected) {
          pattern.style.maskImage = "url(" + image + ")";
          pattern.style.backgroundColor = g.palette.pattern;
        }
      });
    }
    card.append(el("span", "gift-ribbon", "подарок"), el("span", "gift-edition", giftName(g)));
    if (!e.caption) {
      const details = el("dl", "gift-details");
      for (const [label, value] of [
        ["Модель", g.model],
        ["Узор", g.pattern],
        ["Фон", g.backdrop],
      ]) {
        details.append(el("dt", "", label), el("dd", "", value));
      }
      card.append(details);
    }
  }
  if (e.caption) card.append(el("span", "", e.caption));
  if (!e.caption && g.kind === "regular") card.append(el("span", "", giftName(g)));
  card.append(el("span", "view-gift", "Посмотреть"));
  const notice = sender + (mine ? " передал(а) подарок" : " передал(а) Вам подарок");
  b.append(el("span", "service", notice), card);
  return b;
}
// The preview follows the media clock. Seeking, pausing and replaying never
// leave an independent particle timer running behind the editor.
const confetti = $("#confetti");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
const paperColors = ["#2cbce8", "#9e04d0", "#fecb02", "#fd2357", "#278cfe", "#59b86c"];
function drawConfetti(ms, count) {
  let ctx;
  const { width, height } = confetti;
  if (!reduceMotion.matches) {
    for (let i = count - 1; i >= 0; i--) {
      const row = draft.events[i];
      const age = (ms - row.atMs) / 1000;
      if (age >= 3.2) break;
      if (row.kind !== "gift") continue;
      if (!ctx) {
        ctx = confetti.getContext("2d");
        if (!ctx) break;
        ctx.clearRect(0, 0, width, height);
      }
      // A repeatable set of trajectories per gift, including overlapping bursts.
      let seed = (i + 1) * 3571;
      const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
      for (let j = 0; j < 90; j++) {
        const falling = j >= 60;
        const t = age - (falling ? 0.65 + random() * 0.5 : 0);
        const v = 135 + random() * 470;
        const side = j % 2 === 0 ? 1 : -1;
        const angle = random() * Math.PI * 2;
        const travel = -12 + (v * (1 - Math.exp(-1.35 * t))) / 1.35;
        const x =
          (falling ? random() * width : side === 1 ? travel : width - travel) + 18 * Math.sin(t * 5 + angle);
        const y = falling
          ? -random() * 520 + 160 * t + 410 * t * t
          : 40 + random() * 785 - (420 + random() * 470) * t + 650 * t * t;
        const size = 4 + random() * 3;
        const color = paperColors[Math.floor(random() * paperColors.length)];
        if (t < 0 || y < -12 || y > height + 12) continue;
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(angle + side * t * 7);
        ctx.fillStyle = color;
        ctx.beginPath();
        if (j % 2) ctx.rect(-size * 1.35, -3, size * 2.7, 6);
        else ctx.arc(0, 0, size, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }
  }
  confetti.hidden = !ctx;
}
reduceMotion.addEventListener("change", () => {
  if (draft) drawConfetti(clock, draft.events.filter((e) => e.atMs <= clock).length);
});
function seek(ms, reset = false) {
  clock = ms;
  if (draft.keyboard.mode === "live") {
    const preview = $("#typingPreview");
    let text = "";
    for (const step of previewDrafts) {
      if (step.at > ms) break;
      text = step.text;
    }
    if (preview.textContent !== text) {
      preview.textContent = text;
      preview.scrollLeft = preview.scrollWidth;
    }
  }
  const messages = $("#messages");
  if (reset) messages.replaceChildren();
  if (!messages.children.length) messages.append(el("div", "day", prettyDate(draft.chatDate)));
  const count = draft.events.filter((e) => e.atMs <= ms).length;
  let changed = reset;
  while (messages.children.length > count + 1) {
    messages.lastChild.remove();
    changed = true;
  }
  while (messages.children.length < count + 1) {
    const i = messages.children.length - 1;
    messages.append(chatItem(draft.events[i], i));
    changed = true;
  }
  if (changed) messages.scrollTop = messages.scrollHeight;
  drawConfetti(ms, count);
  $("#seek").value = ms;
  $("#seek").style.setProperty("--pos", (ms * 100) / draft.output.durationMs + "%");
  $("#current").textContent = stamp(ms);
}
function stop() {
  playing = false;
  cancelAnimationFrame(animationId);
  $("#play").replaceChildren(icon("play"));
  $("#play").setAttribute("aria-label", "Воспроизвести");
  for (const [box, item] of instances) if (box.closest(".gift-chat")) item.pause();
}
function play() {
  if (playing) return stop();
  playing = true;
  if (clock >= draft.output.durationMs) seek(0, true);
  for (const [box, item] of instances) if (box.closest(".gift-chat")) item.play();
  $("#play").replaceChildren(icon("pause"));
  $("#play").setAttribute("aria-label", "Пауза");
  const start = performance.now() - clock;
  function tick(now) {
    seek(Math.min(draft.output.durationMs, Math.max(0, now - start)));
    if (clock >= draft.output.durationMs) stop();
    else animationId = requestAnimationFrame(tick);
  }
  animationId = requestAnimationFrame(tick);
}

function backState() {
  if (!tg?.isVersionAtLeast?.("6.1")) return;
  if (sheet.open || document.body.classList.contains("zoomed") || main.classList.contains("show-preview"))
    tg.BackButton.show();
  else tg.BackButton.hide();
}
function modal(title, back) {
  stop();
  $("#modalTitle").textContent = title;
  $("#back").hidden = !back;
  goBack = back;
  content.replaceChildren();
  if (!sheet.open) sheet.showModal();
  sheet.scrollTop = 0;
  backState();
}
function dismiss() {
  generation++;
  if (renderController) renderController.abort();
  renderController = null;
  if (resultUrl) URL.revokeObjectURL(resultUrl);
  resultUrl = null;
  if (sheet.open) sheet.close();
  content.replaceChildren();
  goBack = null;
  backState();
}
function back() {
  if (sheet.open) return goBack ? goBack() : dismiss();
  if (document.body.classList.contains("zoomed")) return zoom();
  tab(false);
}
function showError(err) {
  let msg = $("#content .error");
  if (!msg) {
    msg = el("p", "error");
    msg.setAttribute("role", "alert");
    content.append(msg);
  }
  msg.textContent = err.message;
  msg.scrollIntoView({ block: "nearest" });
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
function submitForm(label, fn, extras = []) {
  const form = el("form", "form");
  const submit = el("button", "primary", label);
  submit.type = "submit";
  form.onsubmit = (e) => {
    e.preventDefault();
    try {
      fn();
    } catch (err) {
      showError(err);
    }
  };
  return { form, actions: el("div", "controls", ...extras, submit) };
}
function settings(focus) {
  modal("Настройки сцены");
  const next = clone(draft);
  const names = people().map((p) => input("text", p.name, { required: true, maxLength: 128 }));
  const date = input("date", draft.chatDate, { required: true, min: "1970-01-02", max: "2038-01-18" });
  const fps = el("select");
  for (const n of [24, 30]) fps.append(new Option(n + " кадров/с", n));
  fps.value = draft.output.fps;
  const length = input("number", draft.output.durationMs / 1000, {
    min: 0.25,
    step: 0.001,
    max: 120,
    required: true,
  });
  const perspective = el("select");
  function viewpoints() {
    const selected = perspective.value || next.selfId;
    perspective.replaceChildren(
      ...people().map((p, i) => new Option(names[i].value.trim() || "Участник " + (i + 1), p.id)),
    );
    perspective.value = selected;
  }
  names.forEach((name) => name.addEventListener("input", viewpoints));
  viewpoints();
  const { form, actions } = submitForm("Сохранить", () => {
    next.selfId = perspective.value;
    people().forEach((p, i) => (next.participants.find((a) => a.id === p.id).name = names[i].value.trim()));
    next.chatDate = date.value;
    next.output.fps = Number(fps.value);
    next.output.durationMs = Math.round(length.value * 1000);
    commit(next);
  });
  form.append(
    ...people().map((p, i) =>
      profileEditor(
        next.participants.find((a) => a.id === p.id),
        names[i],
        p.id === next.selfId,
        actions.querySelector("button"),
      ),
    ),
    field("Чей экран показывать", perspective),
    field("Дата в чате", date),
    el("div", "inline", field("Длительность, с", length), field("Частота кадров", fps)),
    el(
      "p",
      "hint",
      "Вертикальное видео MP4, 720 × 1600. В шапке видны фото и статус собеседника. Пометка «ПОСТАНОВКА» сохраняется.",
    ),
    actions,
  );
  content.append(form);
  if (focus) names[people().findIndex((p) => p.id === focus)].focus();
}
function editEvent(index, ref, existing) {
  const adding = index === -1;
  const last = draft.events.at(-1);
  const row =
    existing ||
    (adding
      ? {
          id: "event-" + Date.now().toString(36),
          kind: ref ? "gift" : "message",
          senderId: last?.senderId === draft.selfId ? people()[0].id : draft.selfId,
          atMs: last ? last.atMs + (last.kind === "gift" ? 3000 : 1500) : 0,
          chatTime: last?.chatTime || "19:00",
          ...(ref ? { asset: ref } : { text: "" }),
        }
      : clone(draft.events[index]));
  const gift = row.kind === "gift";
  modal((adding ? "Добавить " : "Изменить ") + (gift ? "подарок" : "сообщение"));
  const text = input("textarea", gift ? row.caption || "" : row.text, {
    maxLength: gift ? 128 : 4096,
    required: !gift,
    placeholder: gift ? "Например, «С днём рождения!»" : "Текст сообщения",
  });
  const at = input("number", row.atMs / 1000, { step: 0.001, required: true, min: 0, max: 119.75 });
  const time = input("time", row.chatTime, { required: true });
  const choices = el("div", "choice");
  for (const p of people()) {
    const b = button("", p.id === draft.selfId ? "me" : "", () => {
      row.senderId = p.id;
      for (const child of choices.children) child.setAttribute("aria-pressed", child === b);
    });
    b.setAttribute("aria-pressed", row.senderId === p.id);
    b.append(portrait(p), el("span", "truncate", p.name));
    choices.append(b);
  }
  const read = () => {
    row.atMs = Math.round(Number(at.value) * 1000);
    row.chatTime = time.value;
    if (gift) {
      if (text.value.trim()) row.caption = text.value.trim();
      else delete row.caption;
    } else row.text = text.value.trim();
  };
  const extras = [];
  if (!adding) {
    const remove = button(
      "Удалить событие",
      "ico remove",
      () => {
        const next = clone(draft);
        next.events.splice(index, 1);
        try {
          commit(next);
        } catch (err) {
          showError(err);
        }
      },
      "trash",
      true,
    );
    remove.disabled = draft.events.length === 1;
    const up = button("Переместить выше", "ico", () => move(index, index - 1), "up", true);
    up.disabled = index === 0;
    const down = button("Переместить ниже", "ico", () => move(index, index + 1), "down", true);
    down.disabled = index === draft.events.length - 1;
    extras.push(remove, up, down);
  }
  const { form, actions } = submitForm(
    adding ? "Добавить" : "Сохранить",
    () => {
      read();
      const next = clone(draft);
      if (adding) next.events.push(row);
      else next.events[index] = row;
      next.events.sort((a, b) => a.atMs - b.atMs);
      if (adding || row.atMs !== draft.events[index].atMs) {
        next.output.durationMs = Math.max(next.output.durationMs, row.atMs + (gift ? 3200 : 1800));
      }
      commit(next);
      if (adding) $("#events").scrollTop = $("#events").scrollHeight;
    },
    extras,
  );
  form.append(el("div", "field", "Отправитель", choices));
  if (gift) {
    const g = gifts.get(row.asset);
    const change = button("", "selected-gift", () => {
      read();
      picker(
        (asset) => {
          row.asset = asset;
          editEvent(index, null, row);
        },
        () => editEvent(index, null, row),
      );
    });
    change.append(
      artwork(row.asset, "animate"),
      el("span", "stack", giftName(g), el("small", "", giftInfo(g))),
      icon("right", 18),
    );
    form.append(change);
  }
  form.append(
    field(gift ? "Подпись к подарку · необязательно" : "Сообщение", text),
    el("div", "inline", field("В ролике, с", at), field("Время в чате", time)),
    actions,
  );
  content.append(form);
  if (!gift) text.focus();
}
function telegramPicker(select, cancel) {
  modal("Подарки Telegram", cancel);
  const ref = input("text", "", {
    placeholder: "t.me/nft/DiamondRing-2",
    maxLength: 160,
    required: true,
    autocapitalize: "off",
    spellcheck: false,
    autocomplete: "off",
  });
  const submit = el("button", "primary", "Загрузить");
  const hint = el(
    "p",
    "hint",
    "Можно вставить ссылку t.me/nft/…, название с номером или ID обычного подарка.",
  );
  const form = el("form", "form", field("Ссылка на NFT или ID подарка", ref), submit, hint);
  const notice = el("p", "hint", "Запрашиваем каталог Telegram…");
  notice.setAttribute("role", "status");
  const list = el("div", "telegram-list");
  let pending = false;
  async function load(value) {
    if (pending) return;
    pending = true;
    content.querySelector(".error")?.remove();
    submit.disabled = ref.disabled = true;
    list.inert = true;
    submit.replaceChildren(el("span", "spin"), "Проверяем в Telegram…");
    try {
      const result = await request("./app/telegram-gifts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reference: value.trim() }),
      });
      const entry = await result.json();
      gifts.set(entry.asset, entry);
      shelf();
      if (form.isConnected) select(entry.asset);
    } catch (err) {
      if (form.isConnected) {
        const error = el(
          "p",
          "error",
          err instanceof TypeError ? errorText.TELEGRAM_UNAVAILABLE : err.message,
        );
        error.setAttribute("role", "alert");
        submit.after(error);
        error.scrollIntoView({ block: "nearest" });
      }
    } finally {
      submit.disabled = ref.disabled = pending = false;
      list.inert = false;
      submit.textContent = "Загрузить";
    }
  }
  form.onsubmit = (e) => {
    e.preventDefault();
    load(ref.value);
  };
  content.append(form, el("h3", "catalog-heading", "Доступны в Telegram"), notice, list);
  request("./app/telegram-gifts")
    .then((r) => r.json())
    .then((data) => {
      if (!form.isConnected) return;
      notice.hidden = data.gifts.length > 0;
      notice.textContent = "Сейчас нет доступных обычных подарков.";
      for (const entry of data.gifts) {
        const local = [...gifts.values()].find(
          (g) => g.kind === "regular" && g.title === entry.title && g.stars === entry.stars,
        );
        const b = button("", "telegram-row", () => load(entry.id));
        b.append(
          local
            ? artwork(local.asset)
            : entry.emoji
              ? el("span", "gift-symbol", entry.emoji)
              : icon("gift", 26),
          el("span", "truncate", local ? giftName(local) : entry.title),
          el("small", "", entry.stars + " Stars"),
          icon("right", 16),
        );
        list.append(b);
      }
    })
    .catch(() => {
      notice.textContent = errorText.TELEGRAM_UNAVAILABLE;
    });
}
function picker(select = (ref) => editEvent(-1, ref), cancel) {
  modal("Выберите подарок", cancel);
  if (telegramGifts)
    content.append(
      button(
        "Загрузить из Telegram",
        "primary",
        () => telegramPicker(select, () => picker(select, cancel)),
        "plane",
      ),
    );
  if (!gifts.size) {
    content.append(
      el(
        "p",
        "hint",
        telegramGifts
          ? "Загрузите первый подарок из Telegram."
          : "Каталог пока пуст. Установите набор подарков на сервере и обновите страницу.",
      ),
    );
    return;
  }
  const grid = el("div", "gift-grid"),
    tabs = el("div", "choice");
  function list(type) {
    for (const b of tabs.children) b.setAttribute("aria-pressed", b.dataset.kind === type);
    grid.replaceChildren();
    for (const g of gifts.values()) {
      if (type !== "all" && g.kind !== type) continue;
      const b = button("", "gift-option", () => select(g.asset));
      b.append(artwork(g.asset, "hover"), el("span", "", giftName(g)), el("small", "", giftInfo(g)));
      grid.append(b);
    }
    if (!grid.children.length) grid.append(el("p", "hint", "Нет подарков"));
  }
  for (const [type, label] of [
    ["all", "Все"],
    ["regular", "Обычные"],
    ["collectible", "Коллекционные"],
  ]) {
    const b = button(label, "", () => list(type));
    b.dataset.kind = type;
    tabs.append(b);
  }
  content.append(tabs, grid, el("p", "hint", "Подарки появятся только в ролике. Stars не списываются."));
  list("all");
}
function saveLink(url, name) {
  const a = el("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
}
function videoActions(blob, url, link) {
  const actions = el("div", "video-actions");
  const filename = "chat.mp4";
  const local = () => saveLink(url, filename);
  const download = button("Скачать MP4", "primary", local, "download");
  actions.append(download);
  if (!link) return actions;

  const hint = el("p", "hint", "Ссылка на скачивание действует до 10 минут.");
  hint.setAttribute("role", "status");
  const browser = el("a", "browser-download", "Скачать в браузере");
  browser.href = link;
  browser.target = "_blank";
  browser.rel = "noopener noreferrer";
  browser.onclick = (event) => {
    if (!tg?.openLink) return;
    try {
      tg.openLink(link);
      event.preventDefault();
    } catch {
      // The HTTPS anchor still works if the Telegram bridge is unavailable.
    }
  };
  download.onclick = () => {
    if (!tg?.isVersionAtLeast?.("8.0") || typeof tg.downloadFile !== "function") {
      browser.click();
      return;
    }
    hint.textContent = "Если загрузка не началась, скачайте видео в браузере.";
    try {
      tg.downloadFile({ url: link, file_name: filename }, (accepted) => {
        hint.textContent = accepted
          ? "Проверьте загрузки Telegram. Если файла нет, скачайте его в браузере."
          : "Загрузка не началась. Можно повторить попытку или скачать в браузере.";
      });
    } catch {
      browser.click();
    }
  };

  const key = link.match(/\/downloads\/([a-f0-9]{48})\.mp4$/)?.[1];
  if (key && blob.size <= 50_000_000) {
    const send = button(
      "Получить в чате с ботом",
      "secondary",
      async () => {
        send.disabled = true;
        send.replaceChildren(el("span", "spin"), "Отправляем файл…");
        try {
          await request("./app/send-video", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key }),
          });
          send.replaceChildren(icon("check", 18), "Файл отправлен в чат");
          hint.textContent = "Откройте личный чат с ботом, чтобы сохранить MP4.";
        } catch (err) {
          send.disabled = false;
          send.replaceChildren(icon("plane", 18), "Получить в чате с ботом");
          hint.textContent = err instanceof TypeError ? errorText.DELIVERY_FAILED : err.message;
        }
      },
      "plane",
    );
    actions.append(send);
  }
  const links = el("div", "save-options", browser);
  // The device share sheet can save the already received video even after the URL expires.
  if (navigator.share && navigator.canShare && typeof File === "function") {
    const data = { files: [new File([blob], filename, { type: blob.type })] };
    let supported = false;
    try {
      supported = navigator.canShare(data);
    } catch {
      // Some embedded browsers expose sharing but disallow file checks.
    }
    if (supported) {
      links.append(
        button("Поделиться", "", async () => {
          try {
            await navigator.share(data);
          } catch (err) {
            if (err.name !== "AbortError")
              hint.textContent = "Не удалось открыть меню. Скачайте видео в браузере.";
          }
        }),
      );
    }
  }
  actions.append(links, hint);
  return actions;
}
function more() {
  modal("Действия со сценой");
  content.append(
    button("Загрузить JSON", "list-action", () => $("#import").click(), "upload"),
    button(
      "Сохранить JSON",
      "list-action",
      () => {
        const url = URL.createObjectURL(
          new Blob([JSON.stringify(draft, null, 2)], { type: "application/json" }),
        );
        saveLink(url, "chat.scene.json");
        setTimeout(() => URL.revokeObjectURL(url), 12000);
        dismiss();
      },
      "download",
    ),
    button(
      "Новый диалог",
      "list-action",
      () => {
        modal("Начать новый диалог?", more);
        content.append(
          el(
            "p",
            "hint",
            "В черновике останется первое сообщение. Участники и дата сохранятся. Изменение можно отменить.",
          ),
          button("Начать заново", "primary", () => {
            const next = clone(draft);
            next.events = [
              {
                id: "start",
                kind: "message",
                text: "Привет!",
                senderId: people()[0].id,
                atMs: 0,
                chatTime: "19:00",
              },
            ];
            next.output.durationMs = 3000;
            commit(next);
            editEvent(0);
          }),
        );
      },
      "file",
    ),
    button("Открыть пример", "list-action", () => commit(example()), "undo"),
  );
}
async function renderVideo() {
  if (draft.events.some((e) => e.kind === "gift" && !gifts.has(e.asset))) {
    toast(errorText.ASSET_MISSING);
    return;
  }
  modal("Создание видео");
  const current = ++generation;
  const controller = (renderController = new AbortController());
  const status = el("strong", "", "Готовим сцену…"),
    detail = el("p", "hint", "Не закрывайте студию до конца рендера.");
  content.append(
    el("div", "rendering", el("span", "spin"), status, detail),
    button("Отменить", "secondary", dismiss),
  );
  try {
    const response = await request("./app/render", {
      method: "POST",
      body: JSON.stringify(draft),
      signal: controller.signal,
      headers: { "Content-Type": "application/json" },
    });
    if (response.headers.get("content-type") !== "video/mp4") throw new Error("Сервер не вернул видео.");
    const link = response.headers.get("X-Download-URL");
    const reader = response.body.getReader(),
      chunks = [];
    let bytes = 0;
    status.textContent = "Создаём видео…";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.length;
      chunks.push(value);
      detail.textContent = "Получено " + (bytes / 1048576).toFixed(1).replace(".", ",") + " МБ";
    }
    if (generation !== current) return;
    if (!bytes) throw new Error("Пришёл пустой ответ. Повторите попытку.");
    renderController = null;
    const blob = new Blob(chunks, { type: "video/mp4" });
    resultUrl = URL.createObjectURL(blob);
    const video = el("video", "result");
    video.controls = true;
    video.playsInline = true;
    video.src = resultUrl;
    video.preload = "auto";
    $("#modalTitle").textContent = "Видео готово";
    content.replaceChildren(
      video,
      el(
        "p",
        "hint",
        "MP4 · 720 × 1600 · " +
          stamp(draft.output.durationMs) +
          " · " +
          (bytes / 1048576).toFixed(1).replace(".", ",") +
          " МБ",
      ),
      videoActions(blob, resultUrl, link),
    );
    tg?.HapticFeedback?.notificationOccurred("success");
  } catch (err) {
    if (controller.signal.aborted || generation !== current) return;
    renderController = null;
    $("#modalTitle").textContent = "Видео не создано";
    content.replaceChildren(
      el(
        "p",
        "error",
        err instanceof TypeError
          ? "Передача прервалась. Проверьте соединение и повторите попытку."
          : err.message,
      ),
      button("Повторить", "primary", renderVideo),
      button("К сценарию", "secondary", dismiss),
    );
  }
}
function tab(preview) {
  main.classList.toggle("show-preview", preview);
  $("#editTab").setAttribute("aria-pressed", !preview);
  $("#previewTab").setAttribute("aria-pressed", preview);
  if (preview) seek(clock, true);
  else stop();
  backState();
}
function zoom() {
  const active = document.body.classList.toggle("zoomed");
  for (const id of ["#zoom", "#mobileZoom"]) {
    $(id).replaceChildren(icon(active ? "shrink" : "expand"));
    $(id).setAttribute("aria-label", active ? "Свернуть предпросмотр" : "Развернуть предпросмотр");
  }
  $("#messages").scrollTop = $("#messages").scrollHeight;
  backState();
}
$("#undo").onclick = () => historyStep(undo, redo);
$("#keyboardToggle").prepend(icon("keyboard", 24));
$("#keyboardToggle").onclick = toggleKeyboard;
$(".live-composer").prepend(icon("keyboard", 21));
$(".live-composer").append(icon("plane", 18));
$("#redo").onclick = () => historyStep(redo, undo);
$("#editTab").onclick = () => tab(false);
$("#previewTab").onclick = () => tab(true);
$("#more").onclick = more;
$("#options").onclick = $("#editPeople").onclick = () => settings();
$("#addMessage").onclick = () => editEvent(-1);
$("#addGift").onclick = $("#allGifts").onclick = () => picker();
$("#close").onclick = dismiss;
$("#back").onclick = back;
sheet.oncancel = (e) => {
  e.preventDefault();
  back();
};
sheet.onclick = (e) => {
  if (e.target === sheet) {
    const r = sheet.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dismiss();
  }
};
$("#play").onclick = play;
$("#seek").oninput = (e) => {
  stop();
  seek(Number(e.target.value));
};
$("#zoom").onclick = $("#mobileZoom").onclick = zoom;
$("#export").onclick = renderVideo;
$("#import").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    if (file.size > 1048576) throw new Error("Выберите JSON размером до 1 МБ.");
    const doc = JSON.parse(await file.text());
    commit(doc, true);
  } catch (err) {
    showError(
      err instanceof SyntaxError || err instanceof TypeError
        ? new Error("Не удалось прочитать сцену. Проверьте формат JSON.")
        : err,
    );
  }
};
document.addEventListener("keydown", (e) => {
  if (sheet.open || !draft) return;
  if (e.key === "Escape" && document.body.classList.contains("zoomed")) zoom();
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
    e.preventDefault();
    if (e.shiftKey) historyStep(redo, undo);
    else historyStep(undo, redo);
  }
});
async function start() {
  if (tg) {
    tg.ready();
    tg.expand();
    if (tg.isVersionAtLeast("6.1")) {
      tg.BackButton.onClick(back);
      tg.setBackgroundColor("#101319");
    }
    if (tg.isVersionAtLeast("6.9")) tg.setHeaderColor("#101319");
  }
  try {
    const data = await (await request("./app/catalog")).json();
    telegramGifts = data.telegramGifts === true;
    gifts = new Map(data.gifts.map((item) => [item.asset, item]));
    storeKey = "chat-studio.v1." + data.user;
    draft = example();
    try {
      const cached = localStorage.getItem(storeKey);
      if (cached) {
        const previous = JSON.parse(cached);
        validate(previous);
        draft = previous;
        if (draft.events.some((e) => e.kind === "gift" && !gifts.has(e.asset)))
          toast(errorText.ASSET_MISSING);
      }
    } catch {
      toast("Черновик недоступен. Открыт пример.");
    }
    $("#startup").hidden = true;
    main.hidden = false;
    $("#saved").replaceChildren(icon("cloud", 18), "Черновик");
    draw();
    shelf();
    request("./app/features")
      .then((response) => response.json())
      .then((features) => {
        liveAvailable = features.liveKeyboard === true;
        drawKeyboard();
      })
      .catch(() => {});
    if (!gifts.size) $("#addGift").title = "Каталог пуст";
  } catch (err) {
    $("#startup").hidden = false;
    main.hidden = true;
    $("#startup").replaceChildren(
      el("p", "", err instanceof TypeError ? errorText.NOT_READY : err.message),
      button("Повторить", "secondary", start),
    );
  }
}
start();
