import assert from "node:assert/strict";
import test from "node:test";

globalThis.window = { Telegram: { WebApp: { initData: "synthetic" } } };
const { compactAvatars, restoreAvatars } = await import("../miniapp/static/scene-avatars.js");
const photo = "data:image/jpeg;base64,YQ==";
const photo2 = "data:image/png;base64,Yg==";
const code = "av_A234567890_-abcd";
const code2 = "av_B234567890_-abcd";
const make = (...values) => ({
  participants: values.map((avatar, i) => ({ id: "user" + i, ...(avatar ? { avatar } : {}) })),
  events: [
    { kind: "message", text: code },
    { kind: "gift", asset: "https://t.me/nft/DiamondRing-1" },
  ],
});

test("only typed photo references are exchanged, repeated photos use one code", async (t) => {
  const original = make(photo, photo);
  const requests = [];
  t.mock.method(globalThis, "fetch", async (path, options) => {
    assert.equal(path, "./app/avatars");
    assert.equal(options.headers.Authorization, "tma synthetic");
    const payload = JSON.parse(options.body);
    requests.push(payload);
    return Response.json(payload.photos ? { codes: [code] } : { photos: [photo] });
  });
  const compact = await compactAvatars(original);
  assert.deepEqual(compact, make(code, code));
  assert.deepEqual(original, make(photo, photo));
  const result = await restoreAvatars(compact, true);
  assert.equal(result.warning, null);
  assert.deepEqual(result.scene, original);
  assert.deepEqual(requests, [{ photos: [photo] }, { codes: [code] }]);
  assert.deepEqual(compact, make(code, code));
});

test("two different photos preserve participant order and old backups work offline", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async (path, options) => {
    const data = JSON.parse(options.body);
    if (data.photos) {
      assert.deepEqual(data.photos, [photo, photo2]);
      return Response.json({ codes: [code, code2] });
    }
    assert.deepEqual(data.codes, [code, code2]);
    return Response.json({ photos: [photo, photo2] });
  });
  assert.deepEqual((await restoreAvatars(make(photo, photo2), true)).scene, make(photo, photo2));
  assert.deepEqual(await compactAvatars(make(null, null)), make(null, null));
  assert.equal(mock.mock.callCount(), 0);
  const compact = await compactAvatars(make(photo, photo2));
  assert.deepEqual(compact, make(code, code2));
  assert.deepEqual((await restoreAvatars(compact, true)).scene, make(photo, photo2));
  assert.equal(mock.mock.callCount(), 2);
});

test("a missing photo requires a warning and leaves all other photos intact", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () => Response.json({ photos: [photo, null] }));
  let response = await restoreAvatars(make(code, code2), true);
  assert.match(response.warning, /не найдено/);
  assert.deepEqual(response.scene, make(photo, null));
  mock.mock.mockImplementationOnce(async () => Response.json({ code: "AVATAR_MISSING" }, { status: 404 }));
  response = await restoreAvatars(make(code, photo2), true);
  assert.match(response.warning, /исходном аккаунте/);
  assert.deepEqual(response.scene, make(null, photo2));
  response = await restoreAvatars(make(photo, code), false);
  assert.match(response.warning, /Telegram/);
  assert.deepEqual(response.scene, make(photo, null));
  assert.equal(mock.mock.callCount(), 2);
});

test("malformed codes, network addresses and invalid gateway data cannot turn into photos", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ codes: ["bad"], photos: ["https://example.org/a.jpg"] }),
  );
  await assert.rejects(restoreAvatars(make("av_../escape", photo), true), /avatar/);
  const external = make("https://example.org/a.jpg", null);
  assert.equal((await restoreAvatars(external, true)).scene, external);
  assert.equal(mock.mock.callCount(), 0);
  await assert.rejects(compactAvatars(make(photo, null)), /доступ к фото/);
  const restored = await restoreAvatars(make(code, null), true);
  assert.match(restored.warning, /доступ к фото/);
  assert.deepEqual(restored.scene, make(null, null));
});

test("cancelling import never returns a stripped scene", async (t) => {
  const controller = new AbortController();
  t.mock.method(globalThis, "fetch", async () => {
    controller.abort();
    return Response.json({ photos: [photo] });
  });
  await assert.rejects(restoreAvatars(make(code, null), true, controller.signal), { name: "AbortError" });
});
