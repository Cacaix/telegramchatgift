// Public links belong in editable backups. The preview and renderer use catalog revisions.
const nft = /^(?:https:\/\/)?t\.me\/nft\/([a-z][a-z0-9_-]{0,95}-[1-9][0-9]{0,12})\/?$/i;
const revision = /^[a-z][a-z0-9_-]{0,63}@[1-9][0-9]{0,63}$/;

function giftUrl(value) {
  if (typeof value !== "string" || value.length > 160) return null;
  const match = nft.exec(value.trim());
  return match ? "https://t.me/nft/" + match[1] : null;
}

function publicLink(gift) {
  return gift?.kind === "collectible" ? giftUrl(gift.url) : null;
}

export function portableScene(scene, gifts) {
  if (!gifts) return scene;
  const events = scene.events.map((row) => {
    const url = row.kind === "gift" && publicLink(gifts.get(row.asset));
    return url ? { ...row, asset: url } : row;
  });
  return { ...scene, events };
}

async function fetchGift(load, url, signal) {
  // The gateway allows one import at a time and spaces requests by 500 ms.
  for (let attempt = 0; ; attempt++) {
    signal?.throwIfAborted();
    try {
      return await load(url, signal);
    } catch (error) {
      if (error.code !== "GIFT_BUSY" || attempt >= 2) throw error;
      await new Promise((resolve) => setTimeout(resolve, 550));
    }
  }
}

export async function resolveSceneGifts(doc, gifts, { validate, load, progress, signal }) {
  const catalog = new Map(gifts);
  const known = new Map();
  for (const gift of gifts.values()) {
    const url = publicLink(gift);
    if (url) known.set(url.toLowerCase(), gift.asset);
  }

  // Validate the entire scene, including actions and the Telegram gift limit,
  // before requesting any missing collectibles. Stage changes until all succeed.
  const pending = new Map();
  if (!Array.isArray(doc?.events) || doc.events.length > 200) {
    throw new Error("В сценарии должно быть от 1 до 200 событий.");
  }
  const events = doc.events.map((row, index) => {
    if (row?.kind !== "gift") return row;
    const url = giftUrl(row.asset);
    if (!url) {
      if (typeof row.asset !== "string" || !revision.test(row.asset))
        throw new Error(
          "Событие " + (index + 1) + ". Проверьте ссылку t.me/nft/… или код подарка в поле «asset».",
        );
      return row;
    }
    const key = url.toLowerCase();
    if (known.has(key)) return { ...row, asset: known.get(key) };
    if (!pending.has(key)) {
      pending.set(key, { url, number: index + 1 });
      catalog.set(key, { kind: "collectible" });
    }
    return { ...row, asset: key };
  });
  const scene = { ...doc, events };
  validate(scene, catalog);

  let count = 0;
  for (const [key, { url, number }] of pending) {
    signal?.throwIfAborted();
    try {
      if (!load) throw new Error("Откройте JSON в Telegram, чтобы загрузить этот подарок.");
      progress?.(++count, pending.size);
      const gift = await fetchGift(load, url, signal);
      signal?.throwIfAborted();
      if (publicLink(gift)?.toLowerCase() !== key || !/^tg-[0-9a-f]{40}@1$/.test(gift.asset))
        throw new Error("Полученный подарок не совпадает со ссылкой.");
      known.set(key, gift.asset);
      catalog.delete(key);
      catalog.set(gift.asset, gift);
    } catch (error) {
      signal?.throwIfAborted();
      throw new Error("Событие " + number + ". " + error.message, { cause: error });
    }
  }
  if (pending.size) {
    for (const row of events) {
      if (row.kind === "gift" && pending.has(row.asset)) row.asset = known.get(row.asset);
    }
    validate(scene, catalog);
  }
  return { scene, catalog };
}
