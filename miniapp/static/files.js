import { button, el, icon, saveLink } from "./ui.js";
import { errorText, request, tg } from "./api.js";
import { portableScene } from "./scene-gifts.js";
import { compactAvatars } from "./scene-avatars.js";

export const SCENE_LIMIT = 1024 * 1024;

export function fileKey(link, kind) {
  const match = link.match(/\/downloads\/([a-f0-9]{48})\.(mp4|json)$/);
  return match?.[2] === kind ? match[1] : null;
}

export function fileActions(blob, url, link, expiresIn, kind = "mp4") {
  const actions = el("div", "file-actions");
  const scene = kind === "json";
  const filename = scene ? "chat.scene.json" : "chat.mp4";
  const label = scene ? "JSON" : "MP4";
  const local = () => saveLink(url, filename);
  const download = button("Скачать " + label, "primary", local, "download");
  actions.append(download);
  if (!link) return actions;

  const hint = el(
    "p",
    "hint",
    "Ссылка действует ещё около " + Math.max(1, Math.ceil(expiresIn / 60)) + " мин.",
  );
  hint.setAttribute("role", "status");
  const browser = el("a", "browser-download", "Скачать в браузере");
  browser.href = link;
  browser.target = "_blank";
  browser.rel = "noopener noreferrer";
  browser.onclick = (event) => {
    if (!tg?.openLink) return;
    try {
      tg.openLink(link);
      event.preventDefault();
    } catch {
      // The HTTPS anchor still works if the Telegram bridge is unavailable.
    }
  };
  download.onclick = () => {
    if (!tg?.isVersionAtLeast?.("8.0") || typeof tg.downloadFile !== "function") {
      browser.click();
      return;
    }
    hint.textContent = "Если загрузка не началась, скачайте файл в браузере.";
    try {
      tg.downloadFile({ url: link, file_name: filename }, (accepted) => {
        hint.textContent = accepted
          ? "Проверьте загрузки Telegram. Если файла нет, скачайте его в браузере."
          : "Загрузка не началась. Можно повторить попытку или скачать в браузере.";
      });
    } catch {
      browser.click();
    }
  };

  const key = fileKey(link, kind);
  if (key && blob.size <= 50_000_000) {
    const send = button(
      "Получить в чате с ботом",
      "secondary",
      async () => {
        send.disabled = true;
        send.replaceChildren(el("span", "spin"), "Отправляем файл…");
        try {
          const response = await request(scene ? "./app/send-scene" : "./app/send-video", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key }),
          });
          const receipt = await response.json().catch(() => null);
          if (receipt?.ok !== true) throw new Error(errorText.DELIVERY_FAILED);
          send.replaceChildren(icon("check", 18), "Файл отправлен в чат");
          hint.textContent = "Откройте личный чат с ботом, чтобы сохранить " + label + ".";
        } catch (err) {
          send.disabled = false;
          send.replaceChildren(icon("plane", 18), "Получить в чате с ботом");
          hint.textContent =
            scene && err.code === "EXPIRED"
              ? "Ссылка устарела. Снова откройте «Сохранить JSON»."
              : err instanceof TypeError
                ? errorText.DELIVERY_FAILED
                : err.message;
        }
      },
      "plane",
    );
    actions.append(send);
  }
  const links = el("div", "save-options", browser);
  // The device share sheet can save the already received video even after the URL expires.
  if (!scene && navigator.share && navigator.canShare && typeof File === "function") {
    const data = { files: [new File([blob], filename, { type: blob.type })] };
    let supported = false;
    try {
      supported = navigator.canShare(data);
    } catch {
      // Some embedded browsers expose sharing but disallow file checks.
    }
    if (supported) {
      links.append(
        button("Поделиться", "", async () => {
          try {
            await navigator.share(data);
          } catch (err) {
            if (err.name !== "AbortError")
              hint.textContent = "Не удалось открыть меню. Скачайте файл в браузере.";
          }
        }),
      );
    }
  }
  actions.append(links, hint);
  return actions;
}

export function serializeScene(scene) {
  // Save a readable file unless indentation would exceed the editor's import limit.
  const pretty = JSON.stringify(scene, null, 2);
  return new Blob([pretty]).size <= SCENE_LIMIT ? pretty : JSON.stringify(scene);
}

function localScene(blob) {
  const url = URL.createObjectURL(blob);
  try {
    saveLink(url, "chat.scene.json");
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}

function copyButton(text) {
  const area = el("div", "scene-copy");
  const status = el("p", "hint");
  status.setAttribute("role", "status");
  const copy = button("Копировать JSON", "", async () => {
    try {
      await navigator.clipboard.writeText(text);
      status.textContent = "JSON скопирован.";
    } catch {
      const field = el("textarea");
      field.readOnly = true;
      field.setAttribute("aria-label", "JSON сцены");
      field.value = text;
      status.textContent = "Выделите и скопируйте текст сцены.";
      area.replaceChildren(status, field);
      field.focus();
      field.select();
    }
  });
  area.append(copy, status);
  return area;
}

export async function saveScene(scene, telegram, content, gifts, avatarCodes = false) {
  const backup = portableScene(scene, gifts);
  const hasPhotos = scene.participants.some((p) => p.avatar);
  if (!telegram || !avatarCodes || !hasPhotos) {
    if (telegram && hasPhotos)
      content.append(el("p", "hint", "Короткие коды сейчас недоступны. Фото встроено в JSON."));
    return showFile(scene, backup, telegram, content, gifts);
  }

  const short = button("Короткий", "", () => select(true));
  const full = button("С фото", "", () => select(false));
  const modes = el("div", "choice", short, full);
  modes.setAttribute("role", "group");
  modes.setAttribute("aria-label", "Как сохранить фото");
  const description = el("p", "hint");
  const output = el("div", "stack");
  content.append(modes, description, output);

  let active;
  const panels = new Map();
  async function select(compact) {
    if (active === compact) return;
    active = compact;
    short.setAttribute("aria-pressed", String(compact));
    full.setAttribute("aria-pressed", String(!compact));
    description.textContent = compact
      ? "В JSON будет короткий код. Фото хранится в студии и доступно только с вашего аккаунта Telegram."
      : "Фото встроено в JSON. Файл можно открыть с другого аккаунта.";
    if (panels.has(compact)) {
      output.replaceChildren(panels.get(compact));
      return;
    }
    const panel = el("div", "stack");
    output.replaceChildren(panel);
    let file = backup;
    if (compact) {
      const status = el("p", "hint", el("span", "spin"), "Сохраняем фото…");
      status.setAttribute("role", "status");
      panel.append(status);
      try {
        file = await compactAvatars(backup);
        if (!panel.isConnected) return;
        panel.replaceChildren();
      } catch (error) {
        if (!panel.isConnected) return;
        const message = el("p", "error", error.message);
        message.setAttribute("role", "alert");
        panel.replaceChildren(
          message,
          button("Повторить", "secondary", () => {
            active = null;
            return select(true);
          }),
          button("Сохранить с фото", "primary", () => select(false)),
        );
        return;
      }
    }
    await showFile(scene, file, telegram, panel, gifts);
    if (panel.isConnected) panels.set(compact, panel);
  }
  await select(true);
}

async function showFile(scene, backup, telegram, content, gifts) {
  const text = serializeScene(backup);
  const blob = new Blob([text], { type: "application/json" });
  const bytes = blob.size.toLocaleString("ru-RU");
  const info = el(
    "p",
    "scene-filename",
    icon("file", 20),
    "chat.scene.json",
    el("span", "hint", bytes + " Б"),
  );
  const body = el("div", "file-actions");
  const hint = el("p", "hint");
  hint.setAttribute("role", "status");
  content.append(info, body, copyButton(text));
  if (scene.events.some((row) => row.kind === "gift")) {
    content.append(
      el(
        "p",
        "hint",
        "Чтобы заменить подарок, вставьте новую ссылку t.me/nft/… в поле «asset» и загрузите JSON.",
      ),
    );
    const missing = scene.events.some(
      (row, i) =>
        row.kind === "gift" &&
        gifts?.get(row.asset)?.kind === "collectible" &&
        row.asset === backup.events[i].asset,
    );
    if (missing)
      content.append(
        el(
          "p",
          "hint",
          "Для подарков без известного номера сохранён прежний код. Его тоже можно заменить ссылкой.",
        ),
      );
  }
  const local = () => {
    try {
      localScene(blob);
      hint.textContent = "Проверьте загрузки браузера. Если файла нет, скопируйте JSON.";
    } catch {
      hint.textContent = "Браузер заблокировал загрузку. Скопируйте JSON.";
    }
  };
  if (blob.size > SCENE_LIMIT) {
    hint.textContent = "Сцена больше 1 МБ. Для загрузки в редактор сократите диалог или уберите фото.";
    body.append(button("Скачать на устройство", "primary", local, "download"), hint);
    return;
  }
  if (!telegram) {
    body.append(button("Скачать ещё раз", "primary", local, "download"), hint);
    local();
    return;
  }

  // A local blob URL cannot be used by Telegram's native download dialog.
  // Prepare an HTTPS link before the user taps a download or delivery button.
  async function prepare() {
    hint.replaceChildren(el("span", "spin"), "Готовим файл…");
    body.replaceChildren(hint);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await request("./app/scene-file", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: blob,
        signal: controller.signal,
      });
      const file = await response.json();
      const url = new URL(file.downloadUrl);
      if (
        url.protocol !== "https:" ||
        url.origin !== location.origin ||
        !fileKey(url.href, "json") ||
        file.bytes !== blob.size
      )
        throw new Error(errorText.INVALID_ORIGIN);
      if (body.isConnected) body.replaceWith(fileActions(blob, null, url.href, file.expiresIn, "json"));
    } catch (err) {
      if (!body.isConnected) return;
      hint.textContent = err.code
        ? err.message
        : "Не удалось получить ссылку. Повторите попытку или скопируйте JSON.";
      body.replaceChildren(
        hint,
        button("Повторить", "primary", prepare),
        button("Скачать на устройство", "secondary", local, "download"),
      );
    } finally {
      clearTimeout(timeout);
    }
  }
  await prepare();
}
