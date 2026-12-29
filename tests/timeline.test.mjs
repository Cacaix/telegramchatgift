// Run with node --test tests/timeline.test.mjs. No browser, Telegram account or npm install required.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  adjacentFrame,
  dotScale,
  peerTypingAt,
  frameAt,
  giftFrame,
  loadEmoji,
  planTyping,
  positionAt,
  setTyping,
  splitKeys,
  typingSlots,
  typingSteps,
} from "../miniapp/static/timeline.js";

const example = () =>
  JSON.parse(readFileSync(new URL("../docs/examples/live-gift.scene.json", import.meta.url)));
const groups = JSON.parse(readFileSync(new URL("../studio/resources/emoji.json", import.meta.url)));
loadEmoji(groups);

test("the complete FlorisBoard emoji catalog has a single tap for every entry", () => {
  const keys = Object.values(groups)
    .flat()
    .flatMap((row) => row.split(" "));
  assert.equal(new Set(keys).size, 3773);
  for (const key of keys) {
    assert.deepEqual(splitKeys(key), [key]);
  }
  const scene = example();
  for (let i = 0; i < keys.length; i += 100) {
    scene.events[1].text = keys.slice(i, i + 100).join(" ");
    const [slot] = typingSlots(scene);
    assert.equal(slot.issue, "");
  }
});

test("older WebViews match complete keys before their shorter variants", async () => {
  const saved = Intl.Segmenter;
  let legacy;
  try {
    Intl.Segmenter = undefined;
    legacy = await import("../miniapp/static/timeline.js?legacy");
  } finally {
    Intl.Segmenter = saved;
  }
  legacy.loadEmoji(groups);
  const keys = ["Т", "ы", " ", "🇺🇳", "🧑🏽‍🚀", "1️⃣", "1", "❤", "❤️", "❤️‍🔥", "👨‍👩‍👧‍👦", "!"];
  assert.deepEqual(legacy.splitKeys(keys.join("")), keys);
  assert.equal(legacy.keyIssue(keys.join("")), "");
  assert.match(legacy.keyIssue("🍒中"), /«中»/);
  for (const row of Object.values(groups).flat()) {
    for (const key of row.split(" ")) {
      assert.deepEqual(legacy.splitKeys(key), [key]);
      const plain = key.replaceAll("\uFE0F", "");
      assert.deepEqual(legacy.splitKeys(plain), [plain]);
    }
  }
});

test("preview and pause calculation use whole emoji keys even at the two-frame minimum", () => {
  const keys = ["Я", " ", "👌", "👍🏽", "🇷🇺", "❤️", "👩‍💻", "1️⃣", "👨‍👩‍👧‍👦", "A", "❤", "🥹", "!"];
  for (const fps of [24, 30, 60]) {
    const scene = example();
    scene.output.fps = fps;
    scene.events[1].text = keys.join("");
    scene.events[1].atMs = 250;
    const { scene: next } = planTyping(scene, new Set(["reply"]));
    const [slot] = typingSlots(next);
    assert.equal(slot.reason, "");
    assert.equal(slot.span, 2 * keys.length);
    assert.equal(frameAt(next.events[1].atMs - 1, fps), 2 * keys.length);
    const steps = typingSteps(next);
    assert.deepEqual(steps, [
      ...keys.map((_, i) => ({
        at: Math.floor((2 * (i + 1) * 1000) / fps),
        text: keys.slice(0, i + 1).join(""),
      })),
      { at: next.events[1].atMs, text: "" },
    ]);
  }
});

test("direct symbol keys, currency switches, long presses and multiple spaces stay available", () => {
  const scene = example();
  scene.events[1].text = "Ок  50% @user_1 +7 (999) #1/2*3=6 «Да» — №2… ₽ € £ ¥ ¢";
  const [slot] = typingSlots(scene);
  assert.equal(slot.issue, "");
  const { scene: next } = planTyping(scene, new Set(["reply"]));
  assert.equal(typingSteps(next).at(-2).text, scene.events[1].text);
});

test("unavailable keys have a concrete explanation and do not disable other replies", () => {
  const scene = example();
  scene.events[3].text = "Супер! ❤️‍🔥";
  for (const [key, issue] of [
    ["中", "«中»"],
    ["\n", "перенос строки"],
    ["🏽", "«🏽»"],
    ["\u200B", "U+200B"],
  ]) {
    scene.events[1].text = key + " Ок";
    const [slot] = typingSlots(scene);
    assert.equal(slot.reason, "KEY_UNAVAILABLE");
    assert.ok(slot.issue.includes(issue));
    setTyping(scene);
    assert.deepEqual(scene.keyboard.replyIds, ["thanks"]);
    assert.throws(() => planTyping(scene, new Set(["reply"])), /Набор недоступен/);
  }
});

test("peer typing follows incoming messages, perspective, short pauses and seeks", () => {
  const scene = JSON.parse(readFileSync(new URL("../docs/examples/iphone.scene.json", import.meta.url)));
  const peer = scene.participants[1];
  const at = (ms) => peerTypingAt(scene, peer, ms, positionAt(scene.events, ms).next);
  assert.deepEqual([0, 899, 900, 2699, 2700, 3300, 7000, 1200].map(at), [
    null,
    null,
    0,
    1799,
    null,
    null,
    null,
    300,
  ]);
  scene.output.typingMs = 10000;
  assert.equal(at(249), null);
  assert.equal(at(250), 0);
  scene.events[1].kind = "gift";
  assert.equal(at(1500), null);
  scene.selfId = "mira";
  assert.equal(at(3000), 50);
  scene.output.typingMs = 0;
  assert.equal(at(3000), null);
  peer.status = "typing";
  assert.equal(at(0), 0);
  assert.equal(at(4449), 4449);
  assert.equal(at(5500), 5500);
});

test("three typing dots peak left to right and repeat on the video clock", () => {
  for (const i of [0, 1, 2]) {
    const peak = 320 + i * 150;
    assert.equal(dotScale(peak, i), 1);
    assert.ok(dotScale(peak, i) > dotScale(peak, (i + 1) % 3));
    assert.equal(dotScale(peak + 800, i), 1);
    assert.ok(dotScale(0, i) > 0);
    assert.equal(dotScale(0, i), dotScale(peak + 320, i));
  }
});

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
  for (const fps of [24, 30, 60]) {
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
  for (const fps of [24, 30, 60]) {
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

test("minimal extra pauses account for frame rounding, shift each suffix once and keep chat clocks", () => {
  for (const fps of [24, 30, 60]) {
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
