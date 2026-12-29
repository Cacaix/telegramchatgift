// All times are integer milliseconds. Match studio.staging.domain.first_frame exactly.
export const frameAt = (ms, fps) => Math.ceil((ms * fps) / 1000);
const firstMs = (frame, fps) => Math.floor(((frame - 1) * 1000) / fps) + 1;
const hasKeys = (text) => !/[^а-яА-ЯёЁa-zA-Z0-9 .,?!:;-]|  /.test(text);
const keyboard = (replyIds) => (replyIds.length ? { mode: "live", replyIds } : { mode: "off" });

// Frame timestamps in the native capture are integer milliseconds rounded down.
// An event timestamp can be between frames. Jumps still land on the exact event.
export function positionAt(events, ms) {
  let count = 0;
  while (count < events.length && events[count].atMs <= ms) count++;
  const previous = events[count - 1]?.atMs === ms ? count - 2 : count - 1;
  return { count, previous, next: count < events.length ? count : -1 };
}

export function adjacentFrame(ms, { fps, durationMs }, direction) {
  const frame = direction > 0 ? frameAt(ms + 1, fps) : frameAt(ms, fps) - 1;
  return Math.max(0, Math.min(durationMs, Math.floor((frame * 1000) / fps)));
}

// Match StudioPlan.GiftTrack.update, including a loop and the final displayed sample.
export function giftFrame(ms, { fps, durationMs }, atMs, frameRate, totalFrames) {
  const sample = frameAt(Math.min(durationMs, ms + 1), fps) - 1;
  const elapsed = Math.max(0, Math.floor((sample * 1000) / fps) - atMs);
  return Math.floor((elapsed * frameRate) / 1000) % totalFrames;
}

function slotFor(e, previous, fps) {
  const prior = frameAt(previous?.atMs || 0, fps);
  const send = frameAt(e.atMs, fps);
  const start = Math.max(prior + 1, send - frameAt(180 * e.text.length + 160, fps));
  const span = send - start;
  const earliest = firstMs(prior + 1 + 2 * e.text.length, fps);
  const reason = !hasKeys(e.text)
    ? "KEY_UNAVAILABLE"
    : span < 2 * e.text.length
      ? "DRAFT_UNDERSAMPLED"
      : "";
  return { e, start, span, earliest, reason };
}

export function typingSlots(scene) {
  const slots = [];
  scene.events.forEach((e, i) => {
    if (e.kind === "message" && e.senderId === scene.selfId)
      slots.push(slotFor(e, scene.events[i - 1], scene.output.fps));
  });
  return slots;
}

export function setTyping(scene, previous) {
  // A deliberately excluded reply stays instant through ordinary timeline edits.
  const excluded = new Set(
    previous
      ? typingSlots(previous)
          .filter(({ e, reason }) => !reason && !previous.keyboard.replyIds?.includes(e.id))
          .map(({ e }) => e.id)
      : [],
  );
  scene.keyboard = keyboard(
    typingSlots(scene)
      .filter(({ e, reason }) => !reason && !excluded.has(e.id))
      .map(({ e }) => e.id),
  );
}

export function typingSteps(scene) {
  const ids = new Set(scene.keyboard.replyIds);
  const steps = [];
  for (const { e, start, span } of typingSlots(scene)) {
    if (!ids.has(e.id)) continue;
    for (let i = 0; i < e.text.length; i++) {
      const down = start + Math.floor((i * span) / e.text.length);
      const end = start + Math.floor(((i + 1) * span) / e.text.length);
      const release = down + Math.ceil((end - down) / 2);
      steps.push({ at: Math.floor((release * 1000) / scene.output.fps), text: e.text.slice(0, i + 1) });
    }
    steps.push({ at: e.atMs, text: "" });
  }
  return steps;
}

// Only an explicit selection may insert pauses. Shift the suffix, preserving all other gaps.
export function planTyping(scene, selected) {
  const ids = [],
    changes = new Map(),
    events = [];
  let shift = 0;
  for (const original of scene.events) {
    const row = { ...original, atMs: original.atMs + shift };
    if (row.kind === "message" && row.senderId === scene.selfId && selected.has(row.id)) {
      const slot = slotFor(row, events.at(-1), scene.output.fps);
      if (slot.reason === "KEY_UNAVAILABLE") throw new Error("Для этой реплики нет подходящих клавиш.");
      const delta = Math.max(0, slot.earliest - row.atMs);
      if (delta) changes.set(row.id, delta);
      row.atMs += delta;
      shift += delta;
      ids.push(row.id);
    }
    events.push(row);
  }
  const output = { ...scene.output, durationMs: scene.output.durationMs + shift };
  return { scene: { ...scene, output, events, keyboard: keyboard(ids) }, changes, shift };
}

const tempos = { fast: 0.72, normal: 1, slow: 1.35 };
const length = (text) => Array.from(text).length;
function readingTime(row, factor) {
  if (!row) return 0;
  if (row.kind === "gift") return Math.max(2500, Math.round(3200 * factor));
  const base = 760 + 54 * length(row.text) + (/[?!.…]$/.test(row.text) ? 160 : 0);
  return Math.round(Math.max(800, Math.min(7500, base * factor)) / 50) * 50;
}

function speakers(scene) {
  const peer = scene.participants.find((p) => p.id !== scene.selfId);
  const self = scene.participants.find((p) => p.id === scene.selfId);
  const aliases = new Map();
  for (const person of [peer, self]) {
    const name = person.name.toLowerCase().trim();
    aliases.set(name, aliases.has(name) && aliases.get(name) !== person.id ? null : person.id);
  }
  // Reserved aliases also disambiguate identical names and names such as «Я» or «1».
  return aliases.set("1", peer.id).set("2", self.id).set("я", self.id).set("собеседник", peer.id);
}

export function parseDialogue(scene, text, first, initialTime) {
  const names = speakers(scene);
  let senderId = first,
    chatTime = initialTime;
  const rows = [];
  for (const [i, source] of text.split(/\r\n?|\n/).entries()) {
    let line = source.trim();
    if (!line) continue;
    const fail = (reason) => {
      throw new Error("Строка " + (i + 1) + ". " + reason);
    };
    const time = line.match(/^\[(\d{1,2}:\d\d)\]\s*/);
    if (time) {
      const value = time[1].padStart(5, "0");
      if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value)) fail("Укажите время от 00:00 до 23:59.");
      if (rows.length && value < chatTime) fail("Время в чате должно идти по порядку.");
      chatTime = value;
      line = line.slice(time[0].length);
    } else if (/^\[\d+:/.test(line)) fail("Укажите время в формате [19:00].");
    const prefix = line.match(/^([^:]{1,128}):/u);
    if (prefix) {
      const name = prefix[1].trim().toLowerCase();
      const rest = line.slice(prefix[0].length);
      if (names.has(name) || /^(?:\s|$)/.test(rest)) {
        if (!names.get(name))
          fail("Укажите имя участника или начните с «1:» для собеседника и «2:» для себя.");
        senderId = names.get(name);
        line = rest.trim();
      }
    }
    if (!line) fail("Добавьте текст сообщения.");
    if (length(line) > 4096) fail("В сообщении больше 4096 символов.");
    rows.push({ kind: "message", senderId, text: line, chatTime });
    if (rows.length > 200) fail("В сцене может быть до 200 событий.");
    senderId = scene.participants.find((p) => p.id !== senderId).id;
  }
  if (!rows.length) throw new Error("Введите хотя бы одну реплику.");
  return rows;
}

export function insertDialogue(scene, text, { append, first, tempo, type, time }) {
  const rows = parseDialogue(scene, text, first, time);
  const events = append ? [...scene.events] : [];
  const originalCount = events.length;
  if (events.length + rows.length > 200)
    throw new Error("Вместе получится больше 200 событий. Сократите диалог.");
  if (events.length && rows[0].chatTime < events.at(-1).chatTime)
    throw new Error("Начните с " + events.at(-1).chatTime + " или позже.");
  const factor = tempos[tempo];
  const ids = new Set(scene.events.map((row) => row.id));
  const replies = append ? [...(scene.keyboard.replyIds || [])] : [];
  const startReplies = replies.length;
  let number = 0;
  for (const row of rows) {
    do {
      row.id = "line-" + ++number;
    } while (ids.has(row.id));
    const previous = events.at(-1);
    const start = previous?.atMs || 0;
    row.atMs = start + readingTime(previous, factor);
    if (append && events.length === originalCount) row.atMs = Math.max(row.atMs, scene.output.durationMs);
    if (type && row.senderId === scene.selfId && hasKeys(row.text)) {
      const { earliest } = slotFor(row, previous, scene.output.fps);
      const typingTime = Math.round(((135 * row.text.length + 240) * factor) / 50) * 50;
      row.atMs = Math.max(row.atMs, earliest, start + typingTime);
      replies.push(row.id);
    }
    events.push(row);
  }
  const last = events.at(-1);
  const durationMs = last.atMs + Math.max(1500, readingTime(last, factor));
  if (durationMs > 120000)
    throw new Error(
      "Получается " +
        Math.ceil(durationMs / 1000) +
        " с. Лимит — 120 с. Ускорьте темп или сократите диалог.",
    );
  const output = { ...scene.output, durationMs };
  return {
    scene: { ...scene, output, events, keyboard: keyboard(replies) },
    rows,
    typed: replies.length - startReplies,
  };
}
