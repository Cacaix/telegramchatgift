import { $, button, el, field, icon, input, preciseTime } from "./ui.js";
import {
  adjacentFrame,
  checkTypingSpeed,
  dotScale,
  peerTypingAt,
  frameAt,
  giftFrame,
  keyIssue,
  keyboardWindows,
  loadEmoji,
  manualWindows,
  positionAt,
  setTyping,
  typingSlots,
  typingSteps,
} from "./timeline.js";
import { typingEditor } from "./scene-tools.js";
import { keyboardPreview } from "./keyboard-timeline.js";
import { emojiField } from "./emoji-picker.js";
import {
  checkGiftFields,
  giftControls,
  giftDisplay,
  noticeNodes,
  ruleFor,
  switchGift,
} from "./gift-events.js";
import { errorText, request, tg } from "./api.js";
import { createVideoPanel } from "./videos.js";
import { saveScene, SCENE_LIMIT } from "./files.js";
import { resolveSceneGifts } from "./scene-gifts.js";
import { isPhoto, restoreAvatars } from "./scene-avatars.js";
document.querySelectorAll("[data-icon]").forEach((b) => b.prepend(icon(b.dataset.icon)));
const clone = (obj) => JSON.parse(JSON.stringify(obj));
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
let telegramGifts = false;
let telegramSession = false;
let avatarCodes = false;
let liveAvailable = false;
let emojiGroups, devices, frameRates, giftRules;
let previewDrafts = [];
let showKeyboard;
// A quick off/on comparison should keep the selected messages and tempos.
// Any edit creates a different scene, so stale settings cannot leak into a new draft.
const mutedKeyboards = new WeakMap();
let draft,
  storeKey,
  gifts = new Map(),
  undo = [],
  redo = [],
  toastTimer;
let clock = 0,
  playing = false,
  animationId,
  goBack,
  importing;
const sources = new Map(),
  instances = new Map();
function toast(text) {
  clearTimeout(toastTimer);
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 3600);
}
// Only visible chat gifts follow the playhead. Shelf tiles keep their hover behaviour.
const chatGifts = new Map();
const visibility = new IntersectionObserver(
  (entries) => {
    for (const { target, isIntersecting } of entries) {
      const gift = chatGifts.get(target);
      if (!gift) continue;
      gift.visible = isIntersecting;
      syncGift(gift);
    }
  },
  { root: $("#messages") },
);
function syncGift(gift) {
  if (!gift.visible) return;
  const { item, atMs, still } = gift;
  const frame = reduceMotion.matches
    ? still
    : giftFrame(clock, draft.output, atMs, item.frameRate, item.totalFrames);
  if (frame === gift.frame) return;
  gift.frame = frame;
  item.goToAndStop(frame, true);
}

function artwork(ref, mode = "still", atMs = 0) {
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
    if (mode === "timeline") {
      chatGifts.set(box, { item, atMs, still, visible: false });
      visibility.observe(box);
    } else if (mode === "animate" && !reduceMotion.matches) item.play();
    else item.goToAndStop(still, true);
    if (mode === "hover") {
      const owner = box.parentElement;
      owner.onpointerenter = () => {
        if (!reduceMotion.matches) item.goToAndPlay(0, true);
      };
      owner.onpointerleave = () => item.goToAndStop(still, true);
    }
  });
  return box;
}
new MutationObserver(() => {
  for (const [box, anim] of instances)
    if (!box.isConnected) {
      if (chatGifts.delete(box)) visibility.unobserve(box);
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
    output: { profile: "android-xhdpi-dark-v1", fps: 30, durationMs: 9000, typingMs: 1800 },
    events: [
      {
        id: "first",
        senderId: "peer",
        kind: "message",
        text: "У меня для тебя сюрприз!",
        atMs: 1200,
        chatTime: "19:00",
      },
      {
        id: "reply",
        senderId: "me",
        kind: "message",
        text: "Интересно, какой?",
        atMs: 2800,
        chatTime: "19:00",
      },
      {
        id: "surprise",
        senderId: "peer",
        atMs: 4300,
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
        atMs: 7000,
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
  ["", "Без статуса"],
  ["online", "в сети"],
  ["typing", "печатает"],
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
function drawKeyboard() {
  const enabled = draft.keyboard.mode === "live";
  const toggle = $("#keyboardToggle");
  $("#keyboardBar").hidden = !liveAvailable && !enabled;
  toggle.setAttribute("aria-checked", String(enabled));
  const slots = typingSlots(draft);
  const selected = new Set(draft.keyboard.replyIds);
  const rates = new Set(slots.filter(({ e }) => selected.has(e.id)).map(({ rate }) => rate));
  const [rate] = rates;
  const speed = rates.size > 1 ? "разный темп" : rate ? rate + " наж./с" : "авто";
  const display = { manual: "по таймлайну", typing: "при наборе", hidden: "скрыта" }[
    draft.keyboard.visibility
  ];
  $("#keyboardHint").textContent = !enabled
    ? "Показывать нажатия в MP4"
    : !liveAvailable
      ? "FlorisBoard недоступна на этом рендерере"
      : (display || selected.size + " из " + slots.length) + " · " + (selected.size ? speed : "без набора");
  $(".live-composer").hidden = !enabled;
  previewDrafts = typingSteps(draft, true);
  showKeyboard = keyboardPreview($("#keyboardPreview"), draft, slots, previewDrafts);
}
function chooseTyping(scene = draft) {
  let back;
  if (sheet.open) {
    // When an edit needs more time, Back must restore the unsaved form, including its inputs.
    const title = $("#modalTitle").textContent,
      previous = goBack,
      nodes = [...content.childNodes],
      scroll = sheet.scrollTop;
    back = () => {
      modal(title, previous);
      content.replaceChildren(...nodes);
      sheet.scrollTop = scroll;
    };
  }
  const position = Math.min(clock, scene.output.durationMs);
  typingEditor(
    scene,
    modal,
    (next) => {
      const keepTime = scene === draft && position < scene.output.durationMs;
      commit(next, { preserveKeyboard: true });
      if (keepTime) seek(position);
    },
    {
      back,
      position,
      initial: mutedKeyboards.get(scene),
    },
  );
}
function toggleKeyboard() {
  const next = clone(draft);
  if (next.keyboard.mode === "live") {
    mutedKeyboards.set(next, draft.keyboard);
    next.keyboard = { mode: "off" };
  } else if (mutedKeyboards.has(draft)) {
    next.keyboard = mutedKeyboards.get(draft);
  } else {
    setTyping(next);
    const slots = typingSlots(next);
    if (next.keyboard.mode === "off") return chooseTyping();
    if (slots.length !== next.keyboard.replyIds.length)
      toast("Часть реплик появится сразу. Выбрать набор можно в настройках клавиатуры.");
  }
  commit(next);
}
function validate(s, catalog = gifts) {
  if (
    s?.schema !== "scene.v1" ||
    s.purpose !== "private-demo" ||
    !["off", "live"].includes(s.keyboard?.mode) ||
    s.output?.profile !== "android-xhdpi-dark-v1" ||
    !Array.isArray(s.participants) ||
    s.participants.length !== 2 ||
    !Array.isArray(s.events)
  )
    throw new Error(
      "Выберите сцену scene.v1 с двумя участниками, private-demo и клавиатурой off или live.",
    );
  const output = s.output;
  if (!frameRates.includes(output.fps) || ("device" in output && !devices.has(output.device)))
    throw new Error("Проверьте модель экрана и частоту кадров в настройках видео.");
  if ("evenWidth" in output && typeof output.evenWidth !== "boolean")
    throw new Error("Для evenWidth укажите true или false.");
  if ("showLabel" in output && typeof output.showLabel !== "boolean")
    throw new Error("Для showLabel укажите true или false.");
  if (
    "typingMs" in output &&
    (!Number.isInteger(output.typingMs) || output.typingMs < 0 || output.typingMs > 10000)
  )
    throw new Error("Для typingMs укажите целое число от 0 до 10 000 мс.");
  const validId = (id) => typeof id === "string" && /^[a-z][a-z0-9_-]{0,63}$/.test(id);
  const names = new Set(s.participants.map((p) => p.id));
  if (
    !validId(s.id) ||
    !names.has(s.selfId) ||
    names.size !== 2 ||
    s.participants.some(
      (p) =>
        !validId(p.id) || typeof p.name !== "string" || !p.name.trim() || Array.from(p.name).length > 128,
    )
  )
    throw new Error("Проверьте имена и идентификаторы участников.");
  for (const p of s.participants) {
    if ("status" in p && (!p.status || !statuses.has(p.status)))
      throw new Error("Выберите статус из списка.");
    if ("avatar" in p && !isPhoto(p.avatar)) throw new Error("Выберите фото заново.");
  }
  if (
    new Set(
      s.events
        .filter((e) => e?.kind === "gift")
        .map((e) => e.asset)
        .filter((a) => typeof a === "string" && (a.startsWith("tg-") || a.startsWith("https://t.me/nft/"))),
    ).size > 8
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
    if (row.kind === "gift" && !catalog.has(row.asset) && !/^tg-[0-9a-f]{40}@1$/.test(row.asset))
      throw new Error(errorText.ASSET_MISSING);
    checkGiftFields(giftRules, row, catalog.get(row.asset)?.kind);
    const text = row.kind === "gift" ? row.caption : row.text;
    if (
      (row.kind === "message" || text !== undefined) &&
      (typeof text !== "string" ||
        !text.trim() ||
        Array.from(text).length > (row.kind === "gift" ? 128 : 4096))
    )
      throw new Error("Проверьте текст сообщения или подпись подарка.");
    time = row.chatTime;
    min = row.atMs + 250;
  }
  if (!Number.isInteger(s.output.durationMs) || s.output.durationMs > 120000)
    throw new Error("Максимальная длина ролика — 120 секунд.");
  const { durationMs, fps } = s.output;
  if (
    durationMs < min ||
    s.events.some((e) => e.kind === "gift" && frameAt(e.atMs + 250, fps) + 5 > frameAt(durationMs, fps))
  )
    throw new Error("Увеличьте длительность ролика, чтобы последнее событие попало в кадр.");
  checkTypingSpeed(s.keyboard);
  manualWindows(s.keyboard, s.output);
  if (s.keyboard.mode === "live") {
    const ids = s.keyboard.replyIds;
    if (!Array.isArray(ids) || (!ids.length && s.keyboard.visibility !== "manual"))
      throw new Error("Выберите исходящие реплики для набора.");
    const chosen = typingSlots(s).filter((slot) => ids.includes(slot.e.id));
    if (chosen.length !== ids.length || chosen.some((slot, i) => slot.e.id !== ids[i]))
      throw new Error("Проверьте порядок исходящих сообщений для набора.");
    const skipped = chosen.find((slot) => slot.reason);
    if (skipped?.issue) throw new Error("Набор недоступен — " + skipped.issue + ".");
    if (skipped && s.keyboard.visibility === "manual")
      throw new Error("Набор не помещается в интервал показа клавиатуры. Увеличьте интервал или скорость.");
    if (skipped) throw new Error(errorText[skipped.reason]);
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
function commit(next, { preserveKeyboard = false } = {}) {
  if (!preserveKeyboard && next.keyboard.mode === "live" && draft.keyboard.mode === "live") {
    next = { ...next };
    if (setTyping(next, draft)) {
      validate({ ...next, keyboard: { mode: "off" } });
      return chooseTyping(next);
    }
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
      let label = e.text;
      if (e.kind === "gift") {
        const g = gifts.get(e.asset);
        const action = g && ruleFor(giftRules, e, g.kind);
        label = [action?.label, giftName(g), e.caption].filter(Boolean).join(" · ");
      }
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
      const jump = button(preciseTime(e.atMs), "time", () => jumpToEvent(i));
      jump.title = "Показать в предпросмотре";
      jump.setAttribute("aria-label", "Перейти к событию " + (i + 1) + " · " + jump.textContent);
      line.append(
        handle,
        b,
        jump,
        button("Изменить событие " + (i + 1), "ico", () => editEvent(i), "more", true),
      );
      return line;
    }),
  );
  portrait(peer, $("#profile"));
  const showLabel = draft.output.showLabel !== false;
  const topLabel = showLabel && !!(peer.status || draft.output.typingMs);
  $("#presence").textContent = peer.status
    ? statuses.get(peer.status)
    : showLabel && !topLabel
      ? "ПОСТАНОВКА"
      : "";
  $("#presence").classList.toggle("online", peer.status === "online");
  $("#stageMark").hidden = !topLabel;
  $("#contact").textContent = peer.name;
  const device = devices.get(draft.output.device ?? "original");
  const format = device.name + " · " + draft.output.fps + " fps";
  $("#dimensions").replaceChildren(el("span", "truncate", format), icon("down", 14));
  $("#dimensions").title = format;
  $("#duration").textContent = preciseTime(draft.output.durationMs);
  const { durationMs, fps } = draft.output;
  const windows = ["typing", "manual"].includes(draft.keyboard.visibility) ? keyboardWindows(draft) : [];
  $("#marks").replaceChildren(
    ...windows.map(({ open, close }) => {
      const band = el("span", "keyboard-band");
      band.style.left = (open * 100) / frameAt(durationMs, fps) + "%";
      band.style.width = ((close - open) * 100) / frameAt(durationMs, fps) + "%";
      return band;
    }),
    ...draft.events.map((e) => {
      const mark = el("i", e.kind === "gift" ? "gift" : e.senderId === draft.selfId ? "mine" : "");
      mark.style.left = (e.atMs * 100) / draft.output.durationMs + "%";
      return mark;
    }),
  );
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
function describeGift(row) {
  const gift = gifts.get(row.asset);
  return giftDisplay(ruleFor(giftRules, row, gift.kind), row, row.senderId === draft.selfId, {
    sender: actor(row.senderId).name,
    peer: people()[0].name,
    gift: giftName(gift),
  });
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
  const display = describeGift(e);
  const card = el(
    "div",
    "gift-card",
    artwork(e.asset, "timeline", e.atMs),
    el("strong", "truncate", display.title),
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
    const ribbon = el("span", "gift-ribbon", display.ribbon);
    ribbon.classList.toggle("red", display.ribbon !== "подарок");
    card.append(ribbon, el("span", "gift-edition", giftName(g)));
    if (!e.caption) {
      const details = el("dl", "gift-details");
      for (const [label, value] of [
        ["Модель", g.model],
        ["Фон", g.backdrop],
        ["Значок", g.pattern],
      ]) {
        details.append(el("dt", "", label), el("dd", "", value));
      }
      card.append(details);
    }
  }
  if (e.caption) card.append(el("span", "", e.caption));
  if (!e.caption && g.kind === "regular") {
    const recipient = mine && !ruleFor(giftRules, e, g.kind).title;
    card.append(el("span", "", recipient ? "Получатель · " + people()[0].name : g.title));
  }
  card.append(el("span", "view-gift", "Посмотреть"));
  b.append(el("span", "service", ...noticeNodes(display.parts)), card);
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
      if (row.kind !== "gift" || ruleFor(giftRules, row, gifts.get(row.asset)?.kind)?.celebrate === false)
        continue;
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
          (falling ? random() * width : side === 1 ? travel : width - travel) +
          18 * Math.sin(t * 5 + angle);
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
  if (draft) seek(clock);
});

const compact = matchMedia("(max-width: 760px)");
let currentLine;
// Keep the notice in view even if a long caption makes the card taller than the panel.
function revealLatest(panel) {
  if (!panel.clientHeight) return;
  const last = panel.lastElementChild;
  const bottom = panel.scrollHeight - panel.clientHeight;
  panel.scrollTop = last?.classList.contains("gift-chat") ? Math.min(bottom, last.offsetTop - 8) : bottom;
}
new ResizeObserver(([entry]) => revealLatest(entry.target)).observe($("#messages"));

function jumpToEvent(index) {
  const row = draft.events[index];
  if (!row) return;
  stop();
  if (compact.matches && !main.classList.contains("show-preview")) {
    tab(true);
    $("#play").focus({ preventScroll: true });
  }
  seek(row.atMs);
  revealLatest($("#messages"));
}
function followEvent(count, reset) {
  const events = $("#events");
  const line = events.children[count - 1];
  if (line === currentLine) return;
  currentLine?.removeAttribute("aria-current");
  currentLine = line;
  if (!line) return;
  line.setAttribute("aria-current", "step");
  if (reset || compact.matches || document.body.classList.contains("zoomed")) return;
  // Scroll inside the event list only. The document and the user's focus stay put.
  const row = line.getBoundingClientRect();
  const bounds = events.getBoundingClientRect();
  if (row.bottom > bounds.bottom) events.scrollTop += row.bottom - bounds.bottom;
  else if (row.top < bounds.top) events.scrollTop += row.top - bounds.top;
}
function seek(ms, reset = false) {
  clock = ms = Math.floor(ms);
  if (draft.keyboard.mode === "live") {
    showKeyboard(ms);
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
  const { count, previous, next } = positionAt(draft.events, ms);
  const peer = draft.participants.find((p) => p.id !== draft.selfId);
  const elapsed = peerTypingAt(draft, peer, ms, next);
  $("#presence").hidden = elapsed !== null || !$("#presence").textContent;
  $("#typingStatus").hidden = elapsed === null;
  if (elapsed !== null) {
    const dots = $("#typingStatus .typing-dots").children;
    for (let i = 0; i < dots.length; i++) {
      const scale = reduceMotion.matches ? 0.75 : dotScale(elapsed, i);
      dots[i].style.transform = "scale(" + scale + ")";
    }
  }
  $("#previousEvent").disabled = previous < 0;
  $("#nextEvent").disabled = next < 0;
  followEvent(count, reset);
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
  if (changed) revealLatest(messages);
  for (const gift of chatGifts.values()) syncGift(gift);
  drawConfetti(ms, count);
  $("#seek").value = ms;
  $("#seek").style.setProperty("--pos", (ms * 100) / draft.output.durationMs + "%");
  updateReadout();
}
function updateReadout() {
  const time = preciseTime(playing ? Math.floor(clock / 100) * 100 : clock);
  if ($("#current").textContent !== time) $("#current").textContent = time;
  const label = time + " из " + $("#duration").textContent;
  if ($("#seek").getAttribute("aria-valuetext") !== label) $("#seek").setAttribute("aria-valuetext", label);
}
function stop() {
  playing = false;
  cancelAnimationFrame(animationId);
  $("#play").replaceChildren(icon("play"));
  $("#play").setAttribute("aria-label", "Воспроизвести");
  if (draft) updateReadout();
}
function play() {
  if (playing) return stop();
  playing = true;
  if (clock >= draft.output.durationMs) seek(0, true);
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
function releasePanel() {
  importing?.abort();
  importing = null;
  videos.release();
}
function modal(title, back) {
  releasePanel();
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
  releasePanel();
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
function settings(focus, showPeople = !!focus) {
  modal("Настройки сцены");
  const next = clone(draft);
  const names = people().map((p) => input("text", p.name, { required: true, maxLength: 128 }));
  const date = input("date", draft.chatDate, { required: true, min: "1970-01-02", max: "2038-01-18" });
  const fps = el("select");
  for (const n of frameRates) fps.append(new Option(n + (n === 24 ? " кадра/с" : " кадров/с"), n));
  fps.value = draft.output.fps;
  const model = el("select");
  for (const device of devices.values()) model.append(new Option(device.name, device.id));
  model.value = draft.output.device ?? "original";
  const formatNote = el("p", "hint format-note");
  const evenWidth = input("checkbox", "", { checked: !!draft.output.evenWidth });
  const compatibility = el("label", "check-line compatibility", evenWidth, "Совместимость с плеерами");
  function describeFormat() {
    const { width, height } = devices.get(model.value);
    const odd = width % 2 === 1;
    compatibility.hidden = !odd;
    const exact = odd && !evenWidth.checked;
    const pixels = width + (odd && evenWidth.checked ? 1 : 0);
    const note = exact
      ? " · H.264 4:4:4. Не все плееры поддерживают этот формат."
      : odd
        ? " · H.264 4:2:0. Ширина увеличена на 1 пиксель."
        : " · H.264";
    formatNote.textContent = "MP4 · " + pixels + " × " + height + note;
  }
  model.onchange = () => {
    // Prefer 4:2:0 for newly selected models. An imported scene keeps its exact width.
    evenWidth.checked = devices.get(model.value).width % 2 === 1;
    describeFormat();
  };
  evenWidth.onchange = describeFormat;
  describeFormat();
  const label = input("checkbox", "", { checked: draft.output.showLabel !== false });
  const automatic = input("checkbox", "", { checked: !!draft.output.typingMs });
  const lead = input("number", (draft.output.typingMs || 1800) / 1000, {
    min: 0.001,
    max: 10,
    step: 0.001,
    required: true,
    disabled: !automatic.checked,
  });
  const typingNote = el("p", "hint");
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
    next.output.device = model.value;
    if (!compatibility.hidden && evenWidth.checked) next.output.evenWidth = true;
    else delete next.output.evenWidth;
    next.output.showLabel = label.checked;
    next.output.typingMs = automatic.checked ? Math.round(lead.value * 1000) : 0;
    next.output.durationMs = Math.round(length.value * 1000);
    commit(next);
  });
  const actors = el(
    "div",
    "stack",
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
  );
  const video = el(
    "div",
    "stack video-settings",
    field("Модель экрана", model),
    formatNote,
    compatibility,
    el("div", "inline", field("Длительность, с", length), field("Частота кадров", fps)),
    el("label", "check-line", label, "Показывать «ПОСТАНОВКА»"),
    el(
      "div",
      "inline",
      el("label", "check-line", automatic, "«Печатает» перед входящими"),
      field("Время, с", lead),
    ),
    typingNote,
  );
  function describeTyping() {
    const peer = next.participants.find((p) => p.id !== perspective.value);
    const always = peer?.status === "typing";
    automatic.disabled = always;
    lead.disabled = always || !automatic.checked;
    const gap = next.events.some(
      (e, i) =>
        e.kind === "message" && e.senderId === peer.id && e.atMs > (i ? next.events[i - 1].atMs + 250 : 0),
    );
    typingNote.textContent = always
      ? "Сейчас «печатает» видно весь ролик. Для автоматического режима смените статус во вкладке «Участники»."
      : automatic.checked && !gap
        ? "Оставьте паузу перед входящим сообщением, чтобы успел появиться статус."
        : "Статус появится перед сообщением собеседника. Если пауза короче, время сократится.";
  }
  automatic.onchange = describeTyping;
  actors.addEventListener("change", describeTyping);
  describeTyping();
  const tabs = el("div", "choice");
  const videoTab = button("Видео", "", () => selectPanel(false));
  const peopleTab = button("Участники", "", () => selectPanel(true));
  tabs.append(videoTab, peopleTab);
  function selectPanel(peopleActive) {
    actors.hidden = !peopleActive;
    video.hidden = peopleActive;
    peopleTab.setAttribute("aria-pressed", String(peopleActive));
    videoTab.setAttribute("aria-pressed", String(!peopleActive));
  }
  selectPanel(showPeople);
  // Native constraints can fail on the other tab. Reveal the first invalid field.
  form.addEventListener(
    "invalid",
    () => selectPanel(actors.contains(form.querySelector(":invalid"))),
    true,
  );
  form.append(tabs, video, actors, actions);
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
  const maxChars = gift ? 128 : 4096;
  const text = input("textarea", gift ? row.caption || "" : row.text, {
    // The scene limit counts Unicode code points. HTML maxlength counts UTF-16 units.
    maxLength: maxChars * 2,
    required: !gift,
    placeholder: gift ? "Например, «С днём рождения!»" : "Текст сообщения",
  });
  const at = input("number", row.atMs / 1000, { step: 0.001, required: true, min: 0, max: 119.75 });
  const time = input("time", row.chatTime, { required: true });
  const warning = el("small", "hint input-note");
  warning.setAttribute("role", "status");
  warning.id = "input-note";
  text.setAttribute("aria-describedby", warning.id);
  function checkText() {
    const excess = Array.from(text.value).length - maxChars;
    const message = excess > 0 ? "Сократите текст до " + maxChars + " символов." : "";
    text.setCustomValidity(message);
    const live = !gift && draft.keyboard.mode === "live" && row.senderId === draft.selfId;
    const issue = !message && live && keyIssue(text.value);
    warning.textContent = message || (issue ? "Реплика появится сразу — " + issue + "." : "");
    warning.hidden = !warning.textContent;
  }
  text.oninput = checkText;
  checkText();
  let giftEditor;
  const choices = el("div", "choice");
  for (const p of people()) {
    const b = button("", p.id === draft.selfId ? "me" : "", () => {
      row.senderId = p.id;
      checkText();
      giftEditor?.refresh();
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
      giftEditor?.read();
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
        next.output.durationMs = Math.min(
          120000,
          Math.max(next.output.durationMs, row.atMs + (gift ? 3200 : 1800)),
        );
      }
      commit(next);
      if (gift) seek(row.atMs);
      if (adding) $("#events").scrollTop = $("#events").scrollHeight;
    },
    extras,
  );
  form.append(el("div", "field", gift ? "Кто совершает действие" : "Отправитель", choices));
  if (gift) {
    const g = gifts.get(row.asset);
    const change = button("", "selected-gift", () => {
      read();
      picker(
        (asset) => {
          const retained = switchGift(giftRules, row, asset, gifts.get(asset).kind);
          editEvent(index, null, row);
          if (!retained) toast("Для нового типа подарка выбрано «Авто».");
        },
        () => editEvent(index, null, row),
      );
    });
    change.append(
      artwork(row.asset, "animate"),
      el("span", "stack", giftName(g), el("small", "", giftInfo(g))),
      icon("right", 18),
    );
    form.classList.add("gift-form");
    form.append(change);
    if (g) {
      giftEditor = giftControls(giftRules, row, g, describeGift);
      form.append(giftEditor.box);
    }
  }
  form.append(
    emojiField(gift ? "Подпись к подарку · необязательно" : "Сообщение", text, emojiGroups, maxChars),
    warning,
    el("div", "inline", field("В ролике, с", at), field("Время в чате", time)),
    actions,
  );
  content.append(form);
  if (!gift) text.focus();
}
async function loadTelegramGift(reference, signal) {
  try {
    const result = await request("./app/telegram-gifts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reference }),
      signal,
    });
    return await result.json();
  } catch (error) {
    if (error instanceof TypeError) throw new Error(errorText.TELEGRAM_UNAVAILABLE);
    throw error;
  }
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
      const entry = await loadTelegramGift(value.trim());
      gifts.set(entry.asset, entry);
      shelf();
      if (form.isConnected) select(entry.asset);
    } catch (err) {
      if (form.isConnected) {
        const error = el("p", "error", err.message);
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
function more() {
  modal("Действия со сценой");
  content.append(
    button("Недавние видео", "list-action", videos.history, "video"),
    button("Загрузить JSON", "list-action", () => $("#import").click(), "upload"),
    button(
      "Сохранить JSON",
      "list-action",
      () => {
        modal("Сохранить JSON", more);
        saveScene(draft, telegramSession, content, gifts, avatarCodes);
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
const videos = createVideoPanel({
  modal,
  dismiss,
  more,
  getScene() {
    if (draft.events.some((e) => e.kind === "gift" && !gifts.has(e.asset)))
      throw new Error(errorText.ASSET_MISSING);
    return draft;
  },
  correction(job) {
    // The author may have changed drafts since starting the export. Resolve
    // references against the current scene and never replace it with an old one.
    const index = draft.events.findIndex((e) => e.id === job.eventId);
    if (index >= 0)
      return button(
        "Проверить событие " + (index + 1) + " · " + preciseTime(draft.events[index].atMs),
        "primary",
        () => editEvent(index),
        "edit",
      );
    if (["DRAFT_UNDERSAMPLED", "KEY_UNAVAILABLE", "DRAFT_MISMATCH", "IME_UNAVAILABLE"].includes(job.code))
      return button("Настройки клавиатуры", "primary", () => chooseTyping(), "keyboard");
    return null;
  },
  onKeyboard(available) {
    if (available === liveAvailable) return;
    liveAvailable = available;
    drawKeyboard();
    seek(clock);
  },
});
let editorY = 0;
function tab(preview) {
  const changing = preview !== main.classList.contains("show-preview");
  if (changing && preview) editorY = window.scrollY;
  main.classList.toggle("show-preview", preview);
  $("#editTab").setAttribute("aria-pressed", !preview);
  $("#previewTab").setAttribute("aria-pressed", preview);
  if (preview) seek(clock, true);
  else stop();
  if (changing && compact.matches) window.scrollTo(0, preview ? 0 : editorY);
  backState();
}
function zoom() {
  const active = document.body.classList.toggle("zoomed");
  for (const id of ["#zoom", "#mobileZoom"]) {
    $(id).replaceChildren(icon(active ? "shrink" : "expand"));
    $(id).setAttribute("aria-label", active ? "Свернуть предпросмотр" : "Развернуть предпросмотр");
  }
  revealLatest($("#messages"));
  backState();
}
$("#undo").onclick = () => historyStep(undo, redo);
$("#keyboardToggle").prepend(icon("keyboard", 24));
$("#keyboardToggle").onclick = toggleKeyboard;
$("#typingOptions").onclick = () => chooseTyping();
$(".live-composer").prepend(
  button("Настроить показ клавиатуры", "ico", () => chooseTyping(), "keyboard", true),
);
$(".live-composer").append(icon("plane", 18));
$("#redo").onclick = () => historyStep(redo, undo);
$("#editTab").onclick = () => tab(false);
$("#previewTab").onclick = () => tab(true);
$("#more").onclick = more;
$("#options").onclick = $("#dimensions").onclick = () => settings();
$("#editPeople").onclick = () => settings(null, true);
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
const moveEvent = (direction) => jumpToEvent(positionAt(draft.events, clock)[direction]);
$("#previousEvent").onclick = () => moveEvent("previous");
$("#nextEvent").onclick = () => moveEvent("next");
$("#seek").onkeydown = (event) => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  const forward = event.key === "ArrowRight";
  if (event.shiftKey) return moveEvent(forward ? "next" : "previous");
  stop();
  seek(adjacentFrame(clock, draft.output, forward ? 1 : -1));
};
$("#seek").oninput = (e) => {
  stop();
  seek(Number(e.target.value));
};
$("#zoom").onclick = $("#mobileZoom").onclick = zoom;
$("#import").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (file) importScene(file);
};
async function importScene(file, fallback) {
  modal("Загрузить JSON", more);
  importing = new AbortController();
  const { signal } = importing;
  const status = el("p", "hint", "Читаем сцену…");
  status.setAttribute("role", "status");
  content.append(status);
  try {
    if (file.size > SCENE_LIMIT) throw new Error("Выберите JSON размером до 1 МБ.");
    let doc = fallback;
    if (!doc) {
      const parsed = JSON.parse(await file.text());
      if (signal.aborted) return;
      status.textContent = "Проверяем фото…";
      const restored = await restoreAvatars(parsed, avatarCodes, signal);
      if (signal.aborted) return;
      doc = restored.scene;
      if (restored.warning) {
        status.textContent = restored.warning;
        content.append(
          button("Повторить", "primary", () => importScene(file)),
          button("Продолжить с инициалами", "secondary", () => importScene(file, doc)),
          button("Выбрать другой JSON", "list-action", () => $("#import").click(), "upload"),
        );
        return;
      }
    }
    const { scene, catalog } = await resolveSceneGifts(doc, gifts, {
      validate,
      load: telegramGifts ? loadTelegramGift : null,
      progress: (n, total) => {
        status.textContent = "Загружаем подарки из Telegram… " + n + " из " + total;
      },
      signal,
    });
    if (signal.aborted) return;
    gifts = catalog;
    commit(scene, { preserveKeyboard: true });
    shelf();
  } catch (err) {
    if (signal.aborted) return;
    status.remove();
    showError(
      err instanceof SyntaxError || err instanceof TypeError
        ? new Error("Не удалось прочитать сцену. Проверьте формат JSON.")
        : err,
    );
    content.append(button("Выбрать JSON", "primary", () => $("#import").click(), "upload"));
  }
}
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
    const [data, emoji, actions] = await Promise.all([
      request("./app/catalog").then((response) => response.json()),
      request("./emoji.json").then((response) => response.json()),
      request("./gift-actions.json", { cache: "no-cache" }).then((response) => response.json()),
    ]);
    giftRules = actions;
    devices = new Map(data.devices.map((d) => [d.id, d]));
    frameRates = data.fps;
    loadEmoji(emoji);
    emojiGroups = emoji;
    telegramGifts = data.telegramGifts === true;
    telegramSession = data.user !== "local";
    avatarCodes = telegramSession && data.avatarCodes === true;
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
    videos.start();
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
