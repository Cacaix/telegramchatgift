// Run the actual Mini App handlers against a synthetic Telegram bridge and a local DOM stub.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const scene = JSON.parse(
  readFileSync(new URL("../docs/examples/gift-actions.scene.json", import.meta.url)),
);
const key = "1234abcd".repeat(6);
const origin = "https://studio.example.org";
const link = origin + "/telegramchat/downloads/" + key + ".json";
const bridge = { initData: "synthetic-launch" };
globalThis.window = { Telegram: { WebApp: bridge } };
globalThis.location = { origin };
const { fileActions, saveScene, serializeScene, SCENE_LIMIT } = await import("../miniapp/static/files.js");

// The UI helpers create SVG icons alongside the text. Capture just the controls
// and their callbacks, without needing a browser extension or Telegram account.
class Node {
  children = [];
  isConnected = true;
  setAttribute() {}
  append(...items) {
    this.children.push(...items);
  }
  replaceChildren(...items) {
    this.children = items;
  }
  replaceWith(node) {
    this.replacement = node;
  }
  click() {
    if (!this.disabled) return this.onclick({ preventDefault() {} });
  }
  get text() {
    return this.textContent ?? this.children.map((child) => child.text ?? child).join("");
  }
  find(label) {
    return this.children.find((node) => node.text === label);
  }
}
globalThis.document = { createElement: () => new Node(), createElementNS: () => new Node() };
function mockGateway(t, downloadUrl = link) {
  const calls = [];
  const fetch = t.mock.method(globalThis, "fetch", async (path, options) => {
    calls.push({ path, ...options });
    if (path === "./app/avatars") return Response.json({ codes: ["av_0123456789abcdef"] });
    if (path === "./app/scene-file")
      return Response.json({ downloadUrl, bytes: options.body.size, expiresIn: 600 }, { status: 201 });
    return Response.json({ ok: true });
  });
  return { calls, fetch };
}

test("pretty scene backups compact when UTF-8 indentation would prevent reimport", () => {
  assert.deepEqual(JSON.parse(serializeScene(scene)), scene);
  assert.match(serializeScene(scene), /\n  "schema"/);
  const large = structuredClone(scene);
  const length = Math.floor((SCENE_LIMIT - Buffer.byteLength(JSON.stringify(large)) - 30) / 2);
  large.events[0].caption = "я".repeat(length);
  assert.ok(Buffer.byteLength(JSON.stringify(large, null, 2)) > SCENE_LIMIT);
  assert.ok(Buffer.byteLength(serializeScene(large)) <= SCENE_LIMIT);
  assert.deepEqual(JSON.parse(serializeScene(large)), large);
});

test("save prepares only the scene, download uses the HTTPS URL and bot delivery requires its own click", async (t) => {
  const { calls } = mockGateway(t);
  const content = new Node();
  await saveScene(scene, true, content);
  const actions = content.children[1].replacement;
  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, "./app/scene-file");
  assert.equal(calls[0].headers.Authorization, "tma synthetic-launch");
  assert.deepEqual(JSON.parse(await calls[0].body.text()), scene);
  let file;
  bridge.isVersionAtLeast = (version) => version === "8.0";
  bridge.downloadFile = (args, callback) => {
    file = args;
    callback(false);
  };
  actions.find("Скачать JSON").click();
  assert.deepEqual(file, { url: link, file_name: "chat.scene.json" });
  assert.match(actions.text, /Загрузка не началась/);
  assert.equal(calls.length, 1);
  const send = actions.find("Получить в чате с ботом");
  await send.click();
  await send.click();
  assert.equal(send.disabled, true);
  assert.match(send.text, /Файл отправлен/);
  assert.equal(calls.length, 2);
  assert.equal(calls[1].path, "./app/send-scene");
  assert.equal(calls[1].headers.Authorization, "tma synthetic-launch");
  assert.deepEqual(JSON.parse(calls[1].body), { key });
});

test("saving to Telegram and copying JSON both use editable links without changing the draft", async (t) => {
  const { calls } = mockGateway(t);
  const draft = structuredClone(scene);
  const content = new Node();
  const url = "https://t.me/nft/DiamondRing-1";
  const gifts = new Map([
    ["diamond-ring-silver@1", { kind: "collectible", url }],
    ["heart-locket-valentine@1", { kind: "collectible" }],
  ]);
  let copied;
  const previous = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: {
      writeText: async (text) => {
        copied = text;
      },
    },
  });
  t.after(() => {
    if (previous) Object.defineProperty(navigator, "clipboard", previous);
    else delete navigator.clipboard;
  });
  await saveScene(draft, true, content, gifts);
  const saved = await calls[0].body.text();
  await content.children[2].find("Копировать JSON").click();
  assert.equal(copied, saved);
  const expected = structuredClone(scene);
  expected.events[1].asset = expected.events[4].asset = url;
  assert.deepEqual(JSON.parse(saved), expected);
  assert.deepEqual(draft, scene);
  assert.match(content.text, /«asset»/);
  assert.match(content.text, /прежний код/);
});

test("compact and embedded photo modes keep their own JSON, size and download controls", async (t) => {
  const { calls } = mockGateway(t);
  const draft = structuredClone(scene);
  const photo = "data:image/jpeg;base64," + "AAAA".repeat(1024);
  draft.participants[0].avatar = photo;
  const content = new Node();
  const url = "https://t.me/nft/DiamondRing-1";
  await saveScene(
    draft,
    true,
    content,
    new Map([["diamond-ring-silver@1", { kind: "collectible", url }]]),
    true,
  );
  const [modes, description, output] = content.children;
  assert.match(description.text, /вашего аккаунта/);
  assert.deepEqual(
    calls.map((c) => c.path),
    ["./app/avatars", "./app/scene-file"],
  );
  assert.deepEqual(JSON.parse(calls[0].body), { photos: [photo] });
  const compact = JSON.parse(await calls[1].body.text());
  assert.equal(compact.participants[0].avatar, "av_0123456789abcdef");
  assert.equal(compact.events[1].asset, url);
  const shortPanel = output.children[0];
  assert.ok(shortPanel.children[1].replacement.find("Скачать JSON"));
  assert.ok(shortPanel.children[1].replacement.find("Получить в чате с ботом"));
  await modes.find("С фото").click();
  assert.match(description.text, /встроено/);
  assert.equal(calls.length, 3);
  assert.equal(calls[2].path, "./app/scene-file");
  const full = JSON.parse(await calls[2].body.text());
  assert.equal(full.participants[0].avatar, photo);
  assert.equal(full.events[1].asset, url);
  assert.ok(calls[1].body.size < calls[2].body.size);
  assert.notEqual(shortPanel, output.children[0]);
  await modes.find("Короткий").click();
  assert.equal(output.children[0], shortPanel);
  assert.equal(calls.length, 3);
  assert.equal(draft.participants[0].avatar, photo);
});

test("photo service failure offers an explicit portable backup and never saves a broken code", async (t) => {
  const { calls, fetch } = mockGateway(t);
  fetch.mock.mockImplementationOnce(async () => Response.json({ code: "AVATAR_LIMIT" }, { status: 409 }));
  const draft = structuredClone(scene);
  draft.participants[1].avatar = "data:image/png;base64,AAAA";
  const content = new Node();
  await saveScene(draft, true, content, null, true);
  assert.match(content.text, /Хранилище фото заполнено/);
  assert.equal(calls.length, 0);
  await content.children[2].children[0].find("Сохранить с фото").click();
  assert.equal(calls.length, 1);
  assert.deepEqual(JSON.parse(await calls[0].body.text()), draft);
  const legacy = new Node();
  await saveScene(draft, true, legacy, null, false);
  assert.deepEqual(JSON.parse(await calls[1].body.text()), draft);
  assert.doesNotMatch(legacy.text, /Короткий/);
});

test("old clients and failing native download dialogs open a browser link", () => {
  const actions = fileActions(new Blob(["{}"]), null, link, 600, "json");
  const opened = [];
  bridge.openLink = (url) => opened.push(url);
  bridge.isVersionAtLeast = () => false;
  actions.find("Скачать JSON").click();
  bridge.isVersionAtLeast = () => true;
  bridge.downloadFile = () => {
    throw new Error("unavailable");
  };
  actions.find("Скачать JSON").click();
  assert.deepEqual(opened, [link, link]);
});

test("failed, unconfirmed and expired deliveries leave the button usable", async (t) => {
  const { fetch } = mockGateway(t);
  const actions = fileActions(new Blob(["{}"]), null, link, 600, "json");
  const send = actions.find("Получить в чате с ботом");
  for (const [status, response, expected] of [
    [502, { code: "BOT_CHAT_UNAVAILABLE" }, /Старт/],
    [200, { ok: false }, /Не удалось подтвердить/],
    [404, { code: "EXPIRED" }, /Сохранить JSON/],
  ]) {
    fetch.mock.mockImplementationOnce(async () => Response.json(response, { status }));
    await send.click();
    assert.equal(send.disabled, false);
    assert.match(actions.text, expected);
  }
  await send.click();
  assert.match(send.text, /Файл отправлен/);
});

test("bad links and expired sessions keep local recovery controls without sending", async (t) => {
  const { fetch } = mockGateway(t);
  for (const downloadUrl of [
    link.replace("https:", "http:"),
    link.replace("studio.", "other."),
    link.replace(".json", ".mp4"),
    null,
  ]) {
    fetch.mock.mockImplementationOnce(async (path, options) =>
      downloadUrl
        ? Response.json({ downloadUrl, bytes: options.body.size, expiresIn: 600 })
        : Response.json({ code: "OPEN_IN_TELEGRAM" }, { status: 401 }),
    );
    const content = new Node();
    await saveScene(scene, true, content);
    assert.match(content.text, /Повторить/);
    assert.match(content.text, /Копировать JSON/);
    assert.doesNotMatch(content.text, /Получить в чате/);
    assert.equal(content.children[1].replacement, undefined);
  }
});

test("video delivery still uses the MP4 endpoint and filename", async (t) => {
  const { calls } = mockGateway(t);
  const video = link.replace(".json", ".mp4");
  let file;
  bridge.isVersionAtLeast = () => true;
  bridge.downloadFile = (args, callback) => {
    file = args;
    callback(true);
  };
  const actions = fileActions(new Blob(["ftyp"]), "blob:local", video, 600);
  actions.find("Скачать MP4").click();
  assert.deepEqual(file, { url: video, file_name: "chat.mp4" });
  await actions.find("Получить в чате с ботом").click();
  assert.equal(calls[0].path, "./app/send-video");
});
