import { $, button, el, icon, preciseTime, saveLink } from "./ui.js";
import { errorText, request, tg } from "./api.js";

const titles = {
  preparing: "Готовим сцену…",
  rendering: "Создаём видео…",
  verifying: "Проверяем MP4…",
  cancelling: "Отменяем…",
  ready: "Видео готово",
  cancelled: "Создание отменено",
  failed: "Видео не создано",
};
const active = (job) => ["preparing", "rendering", "verifying", "cancelling"].includes(job?.status);
const size = (job) => (job.bytes / 1048576).toFixed(1).replace(".", ",") + " МБ";
const percent = (job) => Math.floor((job.frames * 100) / job.totalFrames) + "%";
const format = (job) =>
  [job.width && job.height ? job.width + " × " + job.height : "", job.fps + " fps"]
    .filter(Boolean)
    .join(" · ");
const created = (job) => new Date(job.createdAt * 1000).toLocaleTimeString("ru-RU");
const duration = (job) =>
  preciseTime(job.status === "ready" ? Math.round((job.totalFrames * 1000) / job.fps) : job.durationMs);
const problem = (err) =>
  err instanceof TypeError ? "Нет связи со студией. Проверьте подключение." : err.message;
const post = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function videoActions(blob, url, link, expiresIn) {
  const actions = el("div", "video-actions");
  const filename = "chat.mp4";
  const local = () => saveLink(url, filename);
  const download = button("Скачать MP4", "primary", local, "download");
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
    hint.textContent = "Если загрузка не началась, скачайте видео в браузере.";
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

  const key = link.match(/\/downloads\/([a-f0-9]{48})\.mp4$/)?.[1];
  if (key && blob.size <= 50_000_000) {
    const send = button(
      "Получить в чате с ботом",
      "secondary",
      async () => {
        send.disabled = true;
        send.replaceChildren(el("span", "spin"), "Отправляем файл…");
        try {
          await request("./app/send-video", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key }),
          });
          send.replaceChildren(icon("check", 18), "Файл отправлен в чат");
          hint.textContent = "Откройте личный чат с ботом, чтобы сохранить MP4.";
        } catch (err) {
          send.disabled = false;
          send.replaceChildren(icon("plane", 18), "Получить в чате с ботом");
          hint.textContent = err instanceof TypeError ? errorText.DELIVERY_FAILED : err.message;
        }
      },
      "plane",
    );
    actions.append(send);
  }
  const links = el("div", "save-options", browser);
  // The device share sheet can save the already received video even after the URL expires.
  if (navigator.share && navigator.canShare && typeof File === "function") {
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
              hint.textContent = "Не удалось открыть меню. Скачайте видео в браузере.";
          }
        }),
      );
    }
  }
  actions.append(links, hint);
  return actions;
}

export function createVideoPanel({ modal, dismiss, more, getScene, correction, onKeyboard }) {
  const content = $("#content"),
    create = $("#export");
  let jobs = [],
    renderer = "",
    error = "",
    timer,
    revision = 0,
    submitting = false;
  let hiddenJob, watcher, controller, resultUrl;

  // Dismissing a sheet can abort a local download. Only the explicit cancel action stops a render.
  function release() {
    watcher = null;
    controller?.abort();
    controller = null;
    if (resultUrl) URL.revokeObjectURL(resultUrl);
    resultUrl = null;
  }

  function paint() {
    const job = jobs[0],
      running = active(job);
    create.disabled = submitting;
    const label = submitting
      ? "Отправляем…"
      : running
        ? job.status === "rendering"
          ? "Видео · " + percent(job)
          : "К видео"
        : "Создать видео";
    if (create.textContent !== label) create.replaceChildren(icon("video"), label);
    const warning =
      error ||
      (!running &&
        {
          offline: "Рендерер недоступен. Редактор работает.",
          busy: "Сейчас создаётся другое видео.",
          warming: "Рендерер запускается…",
        }[renderer]);
    $("#rendererNotice").hidden = !warning;
    $("#rendererState").textContent = warning || "";
    const show = job && job.id !== hiddenJob && job.status !== "cancelled";
    $("#videoNotice").hidden = !show;
    if (show) {
      const detail =
        job.status === "rendering"
          ? percent(job)
          : job.status === "ready"
            ? duration(job) + " · " + size(job)
            : created(job);
      const view = $("#viewVideo");
      view.replaceChildren(
        icon(job.status === "ready" ? "check" : "video", 18),
        el("span", "truncate", titles[job.status] + " · " + detail),
        icon("right", 17),
      );
      view.onclick = () => open(job);
      $("#hideVideo").hidden = running;
      $("#hideVideo").onclick = () => {
        hiddenJob = job.id;
        paint();
      };
    }
    watcher?.();
  }

  async function refresh() {
    clearTimeout(timer);
    if (document.hidden || submitting) return;
    const current = ++revision;
    const running = active(jobs[0]);
    const probe = new AbortController();
    const timeout = setTimeout(() => probe.abort(), 9000);
    const read = async (path) => (await request("./app/" + path, { signal: probe.signal })).json();
    try {
      const [data, features] = await Promise.all([read("exports"), running ? null : read("features")]);
      if (current !== revision) return;
      if (features) {
        renderer = features.renderer;
        if (["ready", "busy"].includes(renderer)) onKeyboard(features.liveKeyboard === true);
      }
      const previous = jobs[0];
      jobs = data.exports;
      if (active(previous) && previous.id === jobs[0]?.id && jobs[0].status === "ready")
        tg?.HapticFeedback?.notificationOccurred("success");
      error = "";
    } catch (err) {
      if (current !== revision) return;
      error = err.code ? err.message : "Нет связи со студией. Восстанавливаем…";
    } finally {
      clearTimeout(timeout);
    }
    paint();
    if (document.hidden || error === errorText.OPEN_IN_TELEGRAM || error === errorText.ACCESS_DENIED)
      return;
    const delay = error
      ? 5000
      : active(jobs[0])
        ? 750
        : running
          ? 100
          : renderer === "ready"
            ? 30000
            : 5000;
    timer = setTimeout(refresh, delay);
  }

  function retry(message, action, label, fix) {
    const buttons = [];
    if (fix) buttons.push(fix);
    buttons.push(button(label, fix ? "secondary" : "primary", action));
    content.replaceChildren(
      el("p", "error", message),
      ...buttons,
      button("К сценарию", "secondary", dismiss),
    );
  }

  async function result(job) {
    const current = (controller = new AbortController());
    const loading = el("p", "hint", "Загружаем видео · " + size(job));
    content.replaceChildren(loading);
    try {
      const url = new URL(job.downloadUrl, document.baseURI);
      if (url.origin !== location.origin) throw new Error(errorText.INVALID_ORIGIN);
      const file = await fetch(url, { signal: current.signal, referrerPolicy: "no-referrer" });
      if (file.status === 404) throw new Error(errorText.EXPIRED);
      if (!file.ok || file.headers.get("content-type") !== "video/mp4")
        throw new Error(errorText.VIDEO_INTERRUPTED);
      const blob = await file.blob();
      if (current.signal.aborted) return;
      if (blob.size !== job.bytes) throw new Error(errorText.VIDEO_INTERRUPTED);
      resultUrl = URL.createObjectURL(blob);
      const video = el("video", "result");
      video.controls = video.playsInline = true;
      video.onerror = () => {
        if (!current.signal.aborted) {
          video.replaceWith(
            el(
              "p",
              "hint",
              "Этот плеер не поддерживает формат ролика. Скачайте MP4 и откройте его в другом плеере.",
            ),
          );
        }
      };
      video.src = resultUrl;
      video.preload = "auto";
      content.replaceChildren(
        video,
        el("p", "hint", ["MP4", format(job), duration(job), size(job)].join(" · ")),
        videoActions(
          blob,
          resultUrl,
          job.downloadUrl.startsWith("https://") ? url.href : null,
          job.expiresIn,
        ),
      );
    } catch (err) {
      if (!current.signal.aborted) retry(problem(err), history, "Недавние видео");
    }
  }

  function open(job, back) {
    modal("Создание видео", back);
    const status = el("strong"),
      detail = el("span", "hint"),
      progress = el("progress");
    const info = el(
      "p",
      "hint",
      "Можно закрыть студию. Готовый ролик появится в разделе «Недавние видео».",
    );
    progress.setAttribute("aria-label", "Готовые кадры");
    progress.max = job.totalFrames;
    const cancel = button("Отменить рендер", "cancel-export", async () => {
      cancel.disabled = true;
      try {
        await request("./app/exports/" + job.id + "/cancel", post({}));
        refresh();
      } catch (err) {
        info.textContent = problem(err);
        cancel.disabled = false;
      }
    });
    content.append(
      el("div", "rendering", status, progress, detail, info),
      button("Продолжить редактирование", "secondary", dismiss),
      cancel,
    );
    function update() {
      const item = jobs.find((entry) => entry.id === job.id);
      if (!item) {
        watcher = null;
        $("#modalTitle").textContent = "Видео недоступно";
        return retry(errorText.EXPIRED, history, "Недавние видео");
      }
      if (active(item)) {
        status.textContent = error || titles[item.status];
        progress.value = item.frames;
        detail.textContent = item.frames + " из " + item.totalFrames + " кадров · " + size(item);
        cancel.disabled = item.status === "cancelling";
        return;
      }
      watcher = null;
      $("#modalTitle").textContent = titles[item.status];
      if (item.status === "ready") return result(item);
      if (item.status === "cancelled") {
        content.replaceChildren(button("К сценарию", "primary", dismiss));
        return;
      }
      retry(
        errorText[item.code] || "Не удалось создать видео. Проверьте сцену и попробуйте ещё раз.",
        submit,
        "Создать из текущей сцены",
        correction(item),
      );
    }
    watcher = update;
    update();
  }

  function history() {
    modal("Недавние видео", more);
    const list = el("div", "export-list");
    const hint = el(
      "p",
      "hint",
      "Готовые ролики доступны до 10 минут. При нехватке места старые файлы удаляются раньше.",
    );
    content.append(list, hint);
    watcher = () => {
      if (!jobs.length) {
        list.replaceChildren(el("p", "hint", error || "Здесь появятся созданные видео."));
        return;
      }
      const rows = new Map(Array.from(list.children, (node) => [node.dataset.id, node]));
      jobs.forEach((job, i) => {
        let row = rows.get(job.id);
        if (!row) {
          row = button("", "list-action export-item");
          row.dataset.id = job.id;
          row.append(
            icon("video"),
            el("span", "stack", el("span"), el("small", "hint")),
            icon("right", 18),
          );
          list.insertBefore(row, list.children[i] || null);
        }
        row.querySelector(".stack > span").textContent = titles[job.status] + " · " + duration(job);
        const description = active(job) ? percent(job) : job.status === "ready" ? size(job) : "";
        row.querySelector("small").textContent = [created(job), format(job), description]
          .filter(Boolean)
          .join(" · ");
        row.onclick = () => open(job, history);
        rows.delete(job.id);
      });
      for (const row of rows.values()) row.remove();
    };
    watcher();
    refresh();
  }

  async function submit() {
    if (submitting) return;
    if (active(jobs[0])) return open(jobs[0]);
    modal("Создание видео");
    const sending = el("p", "hint", "Отправляем сцену. Дождитесь начала рендера…");
    content.append(sending);
    submitting = true;
    revision++;
    paint();
    try {
      const job = await (await request("./app/exports", post(getScene()))).json();
      jobs.unshift(job);
      if (sending.isConnected) open(job);
    } catch (err) {
      if (sending.isConnected) {
        $("#modalTitle").textContent = "Видео не создано";
        retry(problem(err), submit, "Повторить");
      }
    } finally {
      submitting = false;
      paint();
      refresh();
    }
  }

  function start() {
    create.onclick = submit;
    $("#checkRenderer").onclick = refresh;
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("online", refresh);
    window.addEventListener("pageshow", refresh);
    paint();
    refresh();
  }
  return { start, release, history };
}
