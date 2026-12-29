// All times are integer milliseconds. Match studio.staging.domain.first_frame exactly.
export const frameAt = (ms, fps) => Math.ceil((ms * fps) / 1000);
const firstMs = (frame, fps) => Math.floor(((frame - 1) * 1000) / fps) + 1;
const textKey = /^[а-яА-ЯёЁ\x20-\x7e₽€£¥¢№—–«»…•√π÷×¶∆°✓]$/;
const segmenter =
  typeof Intl.Segmenter === "function" && new Intl.Segmenter("ru", { granularity: "grapheme" });
const emoji = new Set();
let longest = 0;

export function loadEmoji(groups) {
  emoji.clear();
  longest = 0;
  for (const row of Object.values(groups).flat()) {
    for (const key of row.split(" ")) {
      emoji.add(key);
      emoji.add(key.replaceAll("\uFE0F", ""));
      longest = Math.max(longest, key.length);
    }
  }
}

// Older Telegram WebViews have no Intl.Segmenter. Match a whole known key
// before considering its parts, including flags, keycaps and ZWJ sequences.
export function splitKeys(text) {
  if (segmenter) return Array.from(segmenter.segment(text), (part) => part.segment);
  const keys = [];
  for (let i = 0; i < text.length; ) {
    let end = Math.min(text.length, i + longest);
    while (end > i && !emoji.has(text.slice(i, end))) end--;
    const key = end > i ? text.slice(i, end) : String.fromCodePoint(text.codePointAt(i));
    keys.push(key);
    i += key.length;
  }
  return keys;
}

function missingKey(keys) {
  const key = keys.find((key) => !textKey.test(key) && !emoji.has(key));
  if (!key) return "";
  if (/[\r\n]/.test(key)) return "перенос строки";
  if (/^[\p{C}\p{M}\s]+$/u.test(key))
    return "невидимый символ U+" + key.codePointAt(0).toString(16).toUpperCase().padStart(4, "0");
  return "нет клавиши «" + (key.trim() || key) + "»";
}

export const keyIssue = (text) => missingKey(splitKeys(text));

const keyboard = (replyIds) => (replyIds.length ? { mode: "live", replyIds } : { mode: "off" });

// Frame timestamps in the native capture are integer milliseconds rounded down.
// An event timestamp can be between frames. Jumps still land on the exact event.
export function positionAt(events, ms) {
  let count = 0;
  while (count < events.length && events[count].atMs <= ms) count++;
  const previous = events[count - 1]?.atMs === ms ? count - 2 : count - 1;
  return { count, previous, next: count < events.length ? count : -1 };
}

// As in the renderer, leave the previous insertion visible for its full 250 ms.
// Returning elapsed time (including zero) makes pause and reverse seeks deterministic.
export function peerTypingAt(scene, peer, ms, next) {
  if (peer.status === "typing") return ms;
  const lead = scene.output.typingMs;
  const event = scene.events[next];
  if (!lead || event?.kind !== "message" || event.senderId === scene.selfId) return null;
  const earliest = next === 0 ? 0 : scene.events[next - 1].atMs + 250;
  const start = Math.max(earliest, event.atMs - lead);
  return ms >= start && ms < event.atMs ? ms - start : null;
}

export function dotScale(elapsed, i) {
  const t = Math.max(0, elapsed - i * 150) % 800;
  const p = Math.max(0, Math.min(t, 640 - t) / 320);
  return (1.33 + p * (2 - p)) / 2.33;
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
  const keys = splitKeys(e.text);
  const issue = missingKey(keys);
  const start = Math.max(prior + 1, send - frameAt(180 * keys.length + 160, fps));
  const span = send - start;
  const earliest = firstMs(prior + 1 + 2 * keys.length, fps);
  const reason = issue ? "KEY_UNAVAILABLE" : span < 2 * keys.length ? "DRAFT_UNDERSAMPLED" : "";
  return { e, keys, start, span, earliest, reason, issue };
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
  for (const { e, keys, start, span } of typingSlots(scene)) {
    if (!ids.has(e.id)) continue;
    let text = "";
    for (let i = 0; i < keys.length; i++) {
      text += keys[i];
      const down = start + Math.floor((i * span) / keys.length);
      const end = start + Math.floor(((i + 1) * span) / keys.length);
      const release = down + Math.ceil((end - down) / 2);
      steps.push({ at: Math.floor((release * 1000) / scene.output.fps), text });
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
      if (slot.issue) throw new Error("Набор недоступен — " + slot.issue + ".");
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
