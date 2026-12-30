import assert from "node:assert/strict";
import test from "node:test";
import { portableScene, resolveSceneGifts } from "../miniapp/static/scene-gifts.js";

const url = "https://t.me/nft/LightSword-83744";
const ring = "https://t.me/nft/DiamondRing-1";
const entry = (url, n = "a") => ({ asset: "tg-" + n.repeat(40) + "@1", kind: "collectible", url });
const catalog = () =>
  new Map([
    ["ring@1", { asset: "ring@1", kind: "collectible", url: ring }],
    ["rose@1", { asset: "rose@1", kind: "regular" }],
  ]);
const make = (...refs) => ({
  events: refs.map((asset, i) => ({
    id: "g" + i,
    kind: "gift",
    asset,
    caption: "Привет 💫",
    atMs: 300 * i,
  })),
});
const validate = (scene, gifts) => {
  for (const event of scene.events) if (event.kind === "gift") assert.ok(gifts.has(event.asset));
};

test("round-trip uses one link per collectible, preserves messages and legacy gifts", async () => {
  const gifts = catalog();
  const old = entry(null);
  gifts.set(old.asset, old);
  gifts.set("invalid@1", { kind: "collectible", url: "https://other.invalid/nft/Test-1" });
  const draft = make("rose@1", "ring@1", old.asset, "invalid@1");
  draft.events.push({ kind: "message", text: url });
  const original = structuredClone(draft);
  const backup = portableScene(draft, gifts);
  assert.deepEqual(
    backup.events.map((e) => e.asset),
    ["rose@1", ring, old.asset, "invalid@1", undefined],
  );
  assert.deepEqual(draft, original);
  const { scene } = await resolveSceneGifts(backup, gifts, { validate });
  assert.deepEqual(scene, original);
});

test("one edited link changes only that gift and repeated links load just once", async () => {
  const gifts = catalog();
  const backup = portableScene(make("ring@1", "ring@1", "ring@1"), gifts);
  backup.events[1].asset = url;
  backup.events[2].asset = " t.me/nft/lightsword-83744/ ";
  const before = structuredClone(backup);
  const calls = [],
    progress = [];
  const result = await resolveSceneGifts(backup, gifts, {
    validate,
    load: async (value) => {
      calls.push(value);
      return entry(value);
    },
    progress: (...args) => progress.push(args),
  });
  assert.deepEqual(calls, [url]);
  assert.deepEqual(progress, [[1, 1]]);
  assert.deepEqual(result.scene, make("ring@1", entry(url).asset, entry(url).asset));
  assert.deepEqual(portableScene(result.scene, result.catalog), make(ring, url, url));
  assert.deepEqual(backup, before);
  assert.deepEqual(gifts, catalog());
});

test("reject malformed links or invalid scenes before contacting Telegram", async () => {
  const load = () => assert.fail("unexpected request");
  for (const bad of [
    null,
    {},
    12,
    "https://example.org/nft/Watch-1",
    "http://t.me/nft/Test-1",
    "https://t.me@evil.test/nft/Test-1",
    "https://t.me/nft/Test-0",
    url + "?id=2",
    url + "#test",
    url + "/../x",
  ]) {
    await assert.rejects(
      resolveSceneGifts(make(url, bad), catalog(), { validate, load }),
      /Событие 2.*asset/,
    );
  }
  await assert.rejects(
    resolveSceneGifts(make(url), catalog(), {
      validate() {
        throw Error("bad scene");
      },
      load,
    }),
    /bad scene/,
  );
  await assert.rejects(
    resolveSceneGifts(make("rose@1", url), catalog(), { validate }),
    /Событие 2.*Telegram/,
  );
});

test("a failed lookup, mismatched response or cancellation cannot publish partial changes", async () => {
  const gifts = catalog();
  const other = "https://t.me/nft/Watch-2";
  const doc = make(url, other);
  for (const response of [
    entry(url),
    { ...entry(other), asset: "ring@1" },
    { ...entry(other), kind: "regular" },
  ]) {
    const load = async (value) => (value === url ? entry(url) : response);
    await assert.rejects(resolveSceneGifts(doc, gifts, { validate, load }), /Событие 2.*не совпадает/);
  }
  const controller = new AbortController();
  const calls = [];
  await assert.rejects(
    resolveSceneGifts(doc, gifts, {
      validate,
      signal: controller.signal,
      load: async (value) => {
        calls.push(value);
        controller.abort();
        return entry(value);
      },
    }),
    { name: "AbortError" },
  );
  assert.deepEqual(calls, [url]);
  assert.deepEqual(gifts, catalog());
  assert.deepEqual(doc, make(url, other));
});

test("retry only busy responses, load consecutive gifts in order and reuse the result", async () => {
  const other = "https://t.me/nft/Watch-2";
  const doc = make(url, other);
  const calls = [];
  const load = async (value) => {
    calls.push(value);
    if (calls.length === 2) throw Object.assign(new Error("busy"), { code: "GIFT_BUSY" });
    return entry(value, value === url ? "a" : "b");
  };
  const result = await resolveSceneGifts(doc, catalog(), { validate, load });
  assert.deepEqual(calls, [url, other, other]);
  const again = await resolveSceneGifts(doc, result.catalog, { validate });
  assert.deepEqual(again.scene, result.scene);
  assert.deepEqual(portableScene(again.scene, again.catalog), doc);
});
