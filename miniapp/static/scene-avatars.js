import { errorText, request } from "./api.js";

const code = /^av_[A-Za-z0-9_-]{16}$/;
const isCode = (value) => typeof value === "string" && code.test(value);
export const isPhoto = (value) =>
  typeof value === "string" &&
  value.length <= 174787 &&
  /^data:image\/(jpeg|png);base64,[A-Za-z0-9+/]+={0,2}$/.test(value);

async function exchange(payload, signal) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  signal?.throwIfAborted();
  signal?.addEventListener("abort", cancel, { once: true });
  const timeout = setTimeout(cancel, 15000);
  try {
    const response = await request("./app/avatars", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    const data = await response.json();
    signal?.throwIfAborted();
    return data;
  } catch (error) {
    signal?.throwIfAborted();
    if (error.code && error.name !== "AbortError") throw error;
    throw new Error(errorText.AVATAR_UNAVAILABLE);
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener("abort", cancel);
  }
}

// Only replace exact, typed references in participant records. Never load a URL from a file.
function replaceAvatars(scene, replacements) {
  const participants = scene.participants.map((person) => {
    if (!replacements.has(person.avatar)) return person;
    const updated = { ...person };
    const value = replacements.get(person.avatar);
    if (value) updated.avatar = value;
    else delete updated.avatar;
    return updated;
  });
  return { ...scene, participants };
}

export async function compactAvatars(scene, signal) {
  const photos = [...new Set(scene.participants.map((p) => p.avatar).filter(isPhoto))];
  if (!photos.length) return scene;
  const { codes } = await exchange({ photos }, signal);
  if (!Array.isArray(codes) || codes.length !== photos.length || !codes.every(isCode))
    throw new Error(errorText.AVATAR_UNAVAILABLE);
  return replaceAvatars(scene, new Map(photos.map((photo, i) => [photo, codes[i]])));
}

export async function restoreAvatars(scene, enabled, signal) {
  if (!Array.isArray(scene?.participants) || scene.participants.length !== 2) return { scene };
  const values = scene.participants.map((p) => p?.avatar);
  if (values.some((v) => typeof v === "string" && v.startsWith("av_") && !isCode(v)))
    throw new Error(errorText.AVATAR_INVALID);
  const codes = [...new Set(values.filter(isCode))];
  if (!codes.length) return { scene };

  let photos = codes.map(() => null);
  let warning = "Фото по коду доступно в Mini App. Откройте JSON в Telegram или выберите файл «С фото».";
  if (enabled) {
    try {
      const result = await exchange({ codes }, signal);
      if (
        !Array.isArray(result.photos) ||
        result.photos.length !== codes.length ||
        !result.photos.every((v) => v === null || isPhoto(v))
      )
        throw new Error(errorText.AVATAR_UNAVAILABLE);
      photos = result.photos;
      warning = errorText.AVATAR_MISSING;
    } catch (error) {
      signal?.throwIfAborted();
      warning = error.message;
    }
  }
  return {
    scene: replaceAvatars(scene, new Map(codes.map((ref, i) => [ref, photos[i]]))),
    warning: photos.includes(null) ? warning : null,
  };
}
