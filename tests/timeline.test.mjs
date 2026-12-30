// Run with node --test tests/timeline.test.mjs. No browser, Telegram account or npm install required.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  adjacentFrame,
  checkTypingSpeed,
  dotScale,
  peerTypingAt,
  frameAt,
  giftFrame,
  loadEmoji,
  keyboardLevel,
  keyboardWindows,
  manualWindows,
  minimumTypingSpeed,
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

test("the speed example releases at the same frames as the renderer and round-trips through JSON", () => {
  const scene = JSON.parse(
    readFileSync(new URL("../docs/examples/typing-speed.scene.json", import.meta.url)),
  );
  const plan = planTyping(scene, new Set(scene.keyboard.replyIds));
  assert.equal(plan.shift, 0);
  assert.deepEqual(plan.scene, scene);
  assert.deepEqual(
    typingSlots(scene).map(({ start, span, rate }) => [start, span, rate]),
    [
      [15, 75, 2],
      [129, 36, 10],
    ],
  );
  const steps = typingSteps(JSON.parse(JSON.stringify(plan.scene)));
  assert.deepEqual(
    steps.map(({ at }) => at),
    [
      600, 1100, 1600, 2100, 2600, 3000, 4366, 4466, 4566, 4666, 4766, 4866, 4966, 5066, 5166, 5266, 5366,
      5466, 5500,
    ],
  );
  assert.equal(steps[4].text, "Иду 👋");
  assert.equal(steps[5].text, "");
  assert.equal(steps.at(-2).text, "Уже у двери!");
});

test("fixed speeds reserve just enough whole frames at all export rates, including complex emoji", () => {
  for (const fps of [24, 30, 60]) {
    for (let rate = 1; rate <= 12; rate++) {
      const scene = example();
      scene.output.fps = fps;
      scene.events[0].atMs = 57;
      Object.assign(scene.events[1], { text: "👩🏿‍💻 👍🏽🇷🇺1️⃣", atMs: 307 });
      const chosen = new Set(["reply"]);
      const pace = { keysPerSecond: rate };
      const rejected = planTyping(scene, chosen, pace);
      assert.equal(rejected.blocked.length, 1);
      assert.equal(rejected.shift, 0);
      assert.deepEqual(rejected.scene.events, scene.events);
      const gap = rejected.blocked[0].earliest - scene.events[1].atMs;
      for (const row of scene.events.slice(1)) row.atMs += gap;
      scene.output.durationMs += gap;
      const { scene: next, shift, blocked } = planTyping(scene, chosen, pace);
      assert.deepEqual(blocked, []);
      assert.equal(shift, 0);
      scene.events[1].atMs--;
      assert.equal(planTyping(scene, chosen, pace).blocked.length, 1);
      scene.events[1].atMs++;
      const [slot] = typingSlots(next);
      assert.equal(slot.span, Math.ceil((5 * fps) / rate));
      assert.equal(slot.reason, "");
      assert.equal(slot.start, frameAt(57, fps) + 1);
      assert.equal(frameAt(slot.e.atMs - 1, fps), slot.start + slot.span - 1);
      assert.equal(next.events[2].atMs, scene.events[2].atMs + shift);
      const steps = typingSteps(next);
      assert.equal(steps.length, 6);
      assert.equal(steps[4].text, slot.e.text);
      for (let i = 0; i < 5; i++) {
        const release = frameAt(steps[i].at, fps);
        const down = slot.start + Math.floor((i * slot.span) / 5);
        assert.ok(release > down && release <= down + frameAt(100, fps));
        assert.ok(release < slot.start + Math.floor(((i + 1) * slot.span) / 5));
      }
      assert.equal(planTyping(next, new Set(["reply"])).shift, 0);
    }
  }
});

test("editing an overlong paced message is blocked without losing speed, moving events or enabling excluded replies", () => {
  const selected = new Set(["reply"]);
  const source = example();
  source.events[1].text = "Привет!";
  const { scene } = planTyping(source, selected, { keysPerSecond: 4, replySpeeds: { reply: 9 } });
  const next = structuredClone(scene);
  next.events[1].text += " А можно ещё подробнее?";
  assert.equal(setTyping(next, scene), true);
  assert.deepEqual(next.keyboard, scene.keyboard);
  assert.equal(next.events[1].atMs, scene.events[1].atMs);
  const extended = planTyping(next, selected);
  assert.equal(extended.shift, 0);
  assert.deepEqual(
    extended.blocked.map((s) => s.e.id),
    ["reply"],
  );
  assert.deepEqual(extended.scene.keyboard, scene.keyboard);
  assert.deepEqual(extended.scene.events, next.events);
  extended.scene.events[1].text = source.events[1].text;
  assert.equal(setTyping(extended.scene, next), false);
  assert.deepEqual(planTyping(next, new Set(["thanks"])).scene.keyboard, {
    mode: "live",
    replyIds: ["thanks"],
    keysPerSecond: 4,
  });
  assert.deepEqual(planTyping(scene, selected, {}).scene.keyboard, { mode: "live", replyIds: ["reply"] });
  assert.deepEqual(planTyping(scene, new Set()).scene.keyboard, { mode: "off" });
  next.events[1].text = "中";
  setTyping(next, scene);
  assert.deepEqual(next.keyboard, { mode: "off" });
});

test("reject malformed or orphan typing speeds on import", () => {
  const kb = { mode: "live", replyIds: ["a"] };
  for (const rate of [true, null, 0, -1, 13, 1.5, "6"]) {
    assert.throws(() => checkTypingSpeed({ ...kb, keysPerSecond: rate }));
    assert.throws(() => checkTypingSpeed({ ...kb, replySpeeds: { a: rate } }));
  }
  for (const replySpeeds of [null, [], 2, "6", { b: 5 }])
    assert.throws(() => checkTypingSpeed({ ...kb, replySpeeds }));
  assert.throws(() => checkTypingSpeed({ mode: "off", keysPerSecond: 5 }));
  assert.doesNotThrow(() => checkTypingSpeed({ ...kb, keysPerSecond: 1, replySpeeds: { a: 12 } }));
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

const manualScene = () =>
  JSON.parse(readFileSync(new URL("../docs/examples/keyboard-timeline.scene.json", import.meta.url)));
test("manual keyboard transitions follow frame boundaries and the draft waits for send", () => {
  const scene = manualScene();
  const windows = keyboardWindows(scene);
  assert.deepEqual(windows, [
    { open: 18, full: 24, close: 81, end: 87 },
    { open: 135, full: 141, close: 198, end: 204 },
  ]);
  for (const [sample, level] of [
    [0, 0],
    [18, 0],
    [21, 0.5],
    [24, 1],
    [81, 1],
    [84, 0.5],
    [87, 0],
    [135, 0],
    [141, 1],
    [204, 0],
    [221, 0],
  ])
    assert.equal(keyboardLevel(windows, sample), level);
  const steps = typingSteps(scene, true);
  assert.equal(steps[0].down, 1433);
  assert.equal(steps[4].key, "👋");
  assert.ok(steps[4].at < 2700);
  assert.equal(steps[5].at, 3200);
  assert.equal(steps[5].text, "");
  assert.equal(steps.at(-1).at, 6400);
  const selected = new Set(scene.keyboard.replyIds);
  assert.deepEqual(planTyping(scene, selected).scene, scene);
  const idle = planTyping(scene, new Set()).scene;
  assert.deepEqual(idle.keyboard.replyIds, []);
  assert.deepEqual(keyboardWindows(idle), windows);
  assert.deepEqual(typingSteps(idle), []);
  assert.equal(idle.keyboard.replySpeeds, undefined);
});

test("per-message and global limits follow actual fully-open windows at 24, 30 and 60 fps", () => {
  for (const fps of [24, 30, 60]) {
    const scene = manualScene();
    scene.output.fps = fps;
    const kb = scene.keyboard,
      selected = new Set(kb.replyIds);
    const slots = typingSlots(scene);
    assert.deepEqual(
      slots.map((s) => s.minRate),
      [3, 8],
    );
    assert.equal(minimumTypingSpeed(slots, selected, kb), 8);
    assert.equal(minimumTypingSpeed(slots, new Set(["on-my-way"]), kb), 1);
    assert.equal(minimumTypingSpeed(slots, selected, { replySpeeds: { here: 10 } }), 3);
    const snapshot = structuredClone(scene);
    for (let n = 1; n <= 12; n++) {
      const plan = planTyping(scene, selected, { ...kb, keysPerSecond: n });
      assert.equal(plan.shift, 0);
      assert.deepEqual(
        plan.blocked.map((s) => s.e.id),
        n < 8 ? ["here"] : [],
      );
      assert.deepEqual(plan.scene.events, snapshot.events);
      const per = planTyping(scene, selected, { ...kb, replySpeeds: { "on-my-way": n } });
      assert.deepEqual(
        per.blocked.map((s) => s.e.id),
        n < 3 ? ["on-my-way"] : [],
      );
    }
    assert.deepEqual(scene, snapshot);
    kb.intervals[1].openMs = 6100;
    delete kb.keysPerSecond;
    const tooShort = planTyping(scene, selected);
    assert.equal(tooShort.shift, 0);
    assert.equal(tooShort.blocked[0].e.id, "here");
    kb.intervals.pop();
    assert.equal(typingSlots(scene)[1].minRate, Infinity);
  }
});

test("automatic visibility merges rapid replies while hidden mode still types", () => {
  const scene = manualScene();
  delete scene.keyboard.intervals;
  scene.keyboard.visibility = "typing";
  assert.equal(keyboardWindows(scene).length, 2);
  scene.events.splice(2, 1);
  scene.events[2].atMs = 4500;
  assert.equal(keyboardWindows(scene).length, 1);
  const steps = typingSteps(scene);
  scene.keyboard.visibility = "hidden";
  assert.deepEqual(keyboardWindows(scene), []);
  assert.deepEqual(typingSteps(scene), steps);
  delete scene.keyboard.visibility;
  assert.deepEqual(keyboardWindows(scene), [{ open: 0, full: 0, close: 222, end: 222 }]);
});

test("manual intervals reject overlap, out-of-bounds times, short openings and stale settings", () => {
  const scene = manualScene();
  const validate = (intervals, visibility = "manual") =>
    manualWindows({ visibility, intervals }, scene.output);
  const entry = { openMs: 600, closeMs: 2700 };
  for (const intervals of [
    [],
    [null],
    Array(201).fill(entry),
    [{ ...entry, openMs: -1 }],
    [{ ...entry, closeMs: 7500 }],
    [{ ...entry, closeMs: 800 }],
    [{ ...entry, closeMs: 650 }],
    [entry, entry],
    [entry, { openMs: 2700, closeMs: 3500 }],
    [{ ...entry, extra: 1 }],
  ])
    assert.throws(() => validate(intervals));
  assert.throws(() => validate([entry], "hidden"));
  assert.deepEqual(validate([{ openMs: 0, closeMs: 7400 }]), [{ open: 0, full: 0, close: 222 }]);
});
