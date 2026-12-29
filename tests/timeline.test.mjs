// Run with node --test tests/timeline.test.mjs. No browser, Telegram account or npm install required.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  adjacentFrame,
  frameAt,
  giftFrame,
  insertDialogue,
  parseDialogue,
  planTyping,
  positionAt,
  setTyping,
  typingSlots,
  typingSteps,
} from "../miniapp/static/timeline.js";

const example = () =>
  JSON.parse(readFileSync(new URL("../docs/examples/live-gift.scene.json", import.meta.url)));
const options = { append: false, tempo: "normal", type: true, first: "peer", time: "19:00" };

test("jump from a gap, directly on an event, before the first and after the last", () => {
  const events = [{ atMs: 200 }, { atMs: 1055 }, { atMs: 5000 }];
  assert.deepEqual(positionAt(events, 0), { count: 0, previous: -1, next: 0 });
  assert.deepEqual(positionAt(events, 200), { count: 1, previous: -1, next: 1 });
  assert.deepEqual(positionAt(events, 1054), { count: 1, previous: 0, next: 1 });
  assert.deepEqual(positionAt(events, 1055), { count: 2, previous: 0, next: 2 });
  assert.deepEqual(positionAt(events, 5000), { count: 3, previous: 1, next: -1 });
  assert.deepEqual(positionAt(events, 5100), { count: 3, previous: 2, next: -1 });
});

test("arrow keys step through exact frame timestamps in both directions", () => {
  for (const fps of [24, 30]) {
    const output = { fps, durationMs: 8734 };
    let ms = 0;
    for (let frame = 1; frame < frameAt(output.durationMs, fps); frame++) {
      const next = adjacentFrame(ms, output, 1);
      assert.equal(next, Math.floor((frame * 1000) / fps));
      assert.equal(adjacentFrame(next, output, -1), ms);
      ms = next;
    }
    assert.equal(adjacentFrame(ms, output, 1), output.durationMs);
    assert.equal(adjacentFrame(output.durationMs, output, -1), ms);
    assert.equal(adjacentFrame(0, output, -1), 0);
  }
});

test("seeking a looping gift uses the native clock and never renders a frame past the end", () => {
  for (const fps of [24, 30]) {
    const output = { fps, durationMs: 9000 };
    const animation = (ms) => giftFrame(ms, output, 3201, 60, 127);
    assert.equal(animation(3201), 0);
    for (let n = 9 * fps - 1; n >= 0; n--) {
      const ms = Math.floor((n * 1000) / fps);
      const expected = Math.floor((Math.max(0, ms - 3201) * 60) / 1000) % 127;
      assert.equal(animation(ms), expected);
      assert.equal(animation(ms + 1), expected);
    }
    assert.equal(animation(9000), animation(8999));
  }
});

test("speaker labels, clock, blank lines, bare text, links and emojis", () => {
  const text =
    "[8:01] Мира: Едем?\r\n\r\nЯ: Да! 🙂\r\n[08:02] Ты уже в пути?\n2: https://example.org/a:b\n1: Супер";
  const rows = parseDialogue(example(), text, "me", "19:00");
  assert.deepEqual(
    rows.map((e) => e.senderId),
    ["peer", "me", "peer", "me", "peer"],
  );
  assert.deepEqual(
    rows.map((e) => e.chatTime),
    ["08:01", "08:01", "08:02", "08:02", "08:02"],
  );
  assert.equal(rows[1].text, "Да! 🙂");
  assert.equal(rows[3].text, "https://example.org/a:b");
  assert.equal(parseDialogue(example(), "Беру билеты на 18:30", "me", "18:00")[0].senderId, "me");
});

test("compact names, ambiguous labels and reserved aliases stay unambiguous", () => {
  const scene = example();
  const compact = parseDialogue(scene, "Я:Привет\nМира:Ты где?\nhttps://example.org", "peer", "00:00");
  assert.deepEqual(
    compact.map((r) => r.text),
    ["Привет", "Ты где?", "https://example.org"],
  );
  const peer = scene.participants.find((p) => p.id !== scene.selfId);
  const self = scene.participants.find((p) => p.id === scene.selfId);
  peer.name = self.name = "Саша";
  assert.throws(() => parseDialogue(scene, "Саша:Привет", "peer", "00:00"), /1:.*2:/);
  peer.name = "Я";
  self.name = "1";
  const rows = parseDialogue(scene, "я:Раз\n1:Два\n2:Три\nСобеседник:Четыре", "peer", "00:00");
  assert.deepEqual(
    rows.map((r) => r.senderId),
    ["me", "peer", "me", "peer"],
  );
});

test("unknown speakers and out-of-order clocks identify the original line", () => {
  const scene = example();
  for (const bad of ["Лена: Стоп", "[09:01] Я: Раньше", "Я:", "[24:70] Сбой", "[19:5] Сбой"]) {
    assert.throws(() => parseDialogue(scene, "Привет\n\n" + bad, "peer", "19:00"), /Строка 3/);
  }
  assert.throws(() => parseDialogue(scene, " \n ", "me", "19:00"), /хотя бы/);
  assert.throws(() => parseDialogue(scene, "я: " + "x".repeat(4097), "me", "19:00"), /4096/);
  assert.throws(() => parseDialogue(scene, "a\n".repeat(201), "me", "19:00"), /200/);
  assert.throws(() => insertDialogue(scene, "Привет", { ...options, append: true }), /19:01/);
});

test("replacing keeps profiles but drops gifts, excluded symbols skip typing without text edits", () => {
  const scene = example();
  const result = insertDialogue(scene, "Ты тут?\nЯ: Да, уже иду!\nЯ: 🌨️\nЯ: да  да\nЯ: A-9", options);
  assert.deepEqual(scene, example());
  assert.equal(result.typed, 2);
  assert.deepEqual(result.scene.keyboard.replyIds, ["line-2", "line-5"]);
  assert.equal(result.scene.events[3].text, "да  да");
  assert.deepEqual(result.scene.participants, scene.participants);
  assert.equal(result.rows[0].atMs, 0);
  assert.ok(result.rows.every((e) => e.kind === "message"));
  assert.equal(result.scene.events.length, 5);
});

test("appending preserves existing slots, gifts, exclusions, duration and unique event ids", () => {
  const scene = example();
  scene.keyboard.replyIds = ["reply"];
  scene.events[0].id = "line-1";
  const { scene: next } = insertDialogue(scene, "Мира: Пока!\nЯ: Пока!", {
    ...options,
    append: true,
    time: "19:01",
  });
  assert.deepEqual(next.events.slice(0, 4), scene.events);
  assert.ok(next.events[4].atMs >= scene.output.durationMs);
  assert.equal(new Set(next.events.map((e) => e.id)).size, 6);
  assert.deepEqual(next.keyboard.replyIds, ["reply", "line-3"]);
  const allInstant = insertDialogue(scene, "Мира: Пока!\nЯ: Пока!", { ...options, type: false });
  assert.deepEqual(allInstant.scene.keyboard, { mode: "off" });
  assert.throws(() => insertDialogue(scene, "Реплика\n".repeat(130), options), /120/);
});

test("pace changes reading gaps and reserves two frames per key at both frame rates", () => {
  for (const fps of [24, 30]) {
    const scene = example();
    scene.output.fps = fps;
    let previous = 0;
    for (const tempo of ["fast", "normal", "slow"]) {
      const { scene: next } = insertDialogue(scene, "Я: Привет\nУже приехал?\nЯ: Нет, ещё пять минут.", {
        ...options,
        tempo,
      });
      assert.ok(next.output.durationMs > previous);
      previous = next.output.durationMs;
      assert.equal(next.keyboard.replyIds.length, 2);
      for (const { e, span, reason } of typingSlots(next)) {
        assert.equal(reason, "");
        assert.ok(span >= 2 * e.text.length);
      }
    }
  }
});

test("minimal extra pauses account for frame rounding, shift each suffix once and keep chat clocks", () => {
  for (const fps of [24, 30]) {
    for (const offset of [0, 1, 16, 33, 41, 234]) {
      const scene = example();
      scene.output.fps = fps;
      scene.events.forEach((e, i) => {
        e.atMs = offset + i * 250;
      });
      const before = structuredClone(scene);
      const { scene: next, changes, shift } = planTyping(scene, new Set(["thanks", "reply"]));
      assert.deepEqual(scene, before);
      assert.equal(changes.size, 2);
      assert.deepEqual(next.keyboard.replyIds, ["reply", "thanks"]);
      assert.equal(next.output.durationMs, scene.output.durationMs + shift);
      assert.equal(next.events[2].atMs - next.events[1].atMs, 250);
      assert.deepEqual(
        next.events.map((e) => e.chatTime),
        scene.events.map((e) => e.chatTime),
      );
      for (const { e, start, span, reason } of typingSlots(next)) {
        assert.equal(reason, "");
        assert.equal(span, 2 * e.text.length);
        assert.equal(frameAt(e.atMs - 1, fps) - start, span - 1);
      }
      const again = planTyping(next, new Set(next.keyboard.replyIds));
      assert.equal(again.shift, 0);
      assert.deepEqual(again.scene, next);
    }
  }
});

test("an explicit exclusion survives ordinary edits and the final character clears on send", () => {
  const scene = example();
  const { scene: edited } = planTyping(scene, new Set(["thanks"]));
  const next = structuredClone(edited);
  next.events[1].text = "Ого!";
  setTyping(next, edited);
  assert.deepEqual(next.keyboard.replyIds, ["thanks"]);
  const steps = typingSteps(next);
  assert.equal(steps.length, next.events[3].text.length + 1);
  assert.equal(steps.at(-2).text, next.events[3].text);
  assert.deepEqual(steps.at(-1), { at: next.events[3].atMs, text: "" });
  assert.ok(steps.every(({ at }, i) => !i || steps[i - 1].at < at));
  assert.deepEqual(planTyping(next, new Set()).scene.keyboard, { mode: "off" });
});

test("a requested pause over two minutes is exposed to the UI without mutating the scene", () => {
  const scene = example();
  scene.output.durationMs = 120000;
  scene.events[1].atMs = 250;
  const plan = planTyping(scene, new Set(["reply"]));
  assert.ok(plan.scene.output.durationMs > 120000);
  assert.equal(scene.output.durationMs, 120000);
});
