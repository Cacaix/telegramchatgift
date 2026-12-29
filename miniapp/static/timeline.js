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
