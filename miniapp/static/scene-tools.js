import { $, button, el, input, preciseTime } from "./ui.js";
import { maxTypingSpeed, minimumTypingSpeed, planTyping, typingSlots } from "./timeline.js";
import { visibilityControl } from "./keyboard-timeline.js";

const seconds = (ms) => (ms / 1000).toLocaleString("ru-RU", { maximumFractionDigits: 3 }) + " с";
function report(node, message, error = false) {
  node.className = error ? "error" : "hint";
  node.textContent = message;
}
function confirmScene(action, getScene, commit, note) {
  action.onclick = () => {
    try {
      commit(getScene());
    } catch (err) {
      report(note, err.message, true);
      note.scrollIntoView({ block: "nearest" });
    }
  };
}

const rateLabel = (rate) => rate + " " + (rate === 1 ? "нажатие" : rate < 5 ? "нажатия" : "нажатий") + "/с";

function speedControl(settings, update) {
  const title = el("label", "", "Скорость набора");
  const value = el("span", "speed-value");
  const presets = el("div", "choice speed-presets");
  const slider = input("range", settings.keysPerSecond || 5, { min: 1, max: maxTypingSpeed, step: 1 });
  title.htmlFor = slider.id = "typingSpeed";
  const options = [
    ["Авто", undefined],
    ["Медленно", 3],
    ["Обычно", 5],
    ["Быстро", 9],
  ];
  let minimum = 1;
  const limitHint = button("", "rate-limit", () => {
    pick(minimum);
    update();
  });
  function pick(rate) {
    if (rate && rate < minimum) return;
    settings.keysPerSecond = rate;
    paint();
  }
  function paint() {
    const rate = settings.keysPerSecond;
    slider.value = Math.max(Number(slider.min), rate || 5);
    value.textContent = rate ? rateLabel(rate) : "Авто";
    value.classList.toggle("too-slow", !!rate && rate < minimum);
    slider.setAttribute("aria-valuetext", rate ? rateLabel(rate) : "Автоматически");
    for (const [i, button] of Array.from(presets.children).entries()) {
      button.setAttribute("aria-pressed", String(options[i][1] === rate));
      button.disabled = !!options[i][1] && options[i][1] < minimum;
    }
  }
  for (const [label, rate] of options) {
    const b = button(label, "", () => {
      pick(rate);
      update();
    });
    b.title = rate ? rateLabel(rate) : "Подстроить скорость под время до отправки";
    presets.append(b);
  }
  slider.oninput = () => {
    pick(Number(slider.value));
    update();
  };
  return {
    node: el("div", "typing-speed", el("div", "section-title", title, value), presets, slider, limitHint),
    limit(rate) {
      minimum = rate;
      slider.min = Math.min(maxTypingSpeed, rate);
      slider.disabled = rate >= maxTypingSpeed;
      limitHint.hidden = rate <= 1;
      limitHint.disabled = rate > maxTypingSpeed;
      limitHint.textContent =
        rate > maxTypingSpeed ? "Для ручной скорости мало времени" : "Выбрать минимум · " + rateLabel(rate);
      paint();
    },
  };
}

function replySpeed(index, rate, change) {
  const select = el("select", "reply-speed");
  select.setAttribute("aria-label", "Скорость набора сообщения " + (index + 1));
  select.append(new Option("Общая", ""));
  for (let i = 1; i <= maxTypingSpeed; i++) select.append(new Option(i + "/с", i));
  select.value = rate || "";
  select.onchange = () => change(Number(select.value));
  return select;
}

export function typingEditor(scene, modal, commit, { back, initial = scene.keyboard, position = 0 } = {}) {
  modal("Настройки клавиатуры", back);
  const slots = typingSlots(scene);
  const list = el("div", "typing-list");
  const note = el("p", "hint");
  note.setAttribute("role", "status");
  const apply = button("Применить", "primary");
  const selectable = slots.filter((slot) => !slot.issue);
  const selected = new Set(initial.replyIds ?? selectable.map(({ e }) => e.id));
  const settings = {
    keysPerSecond: initial.keysPerSecond,
    replySpeeds: { ...initial.replySpeeds },
    visibility: initial.visibility || "always",
    ...(initial.intervals ? { intervals: initial.intervals.map((item) => ({ ...item })) } : {}),
  };
  const speed = speedControl(settings, update);
  const visibility = visibilityControl(scene, settings, slots, selected, position, update);
  const displayTab = button("Показ", "", () => showSpeed(false));
  const speedTab = button("Скорость и реплики", "", () => showSpeed(true));
  const tabs = el("div", "choice typing-tabs", displayTab, speedTab);
  tabs.hidden = !slots.length;
  function showSpeed(on) {
    displayTab.setAttribute("aria-pressed", String(!on));
    speedTab.setAttribute("aria-pressed", String(on));
    visibility.hidden = on;
    speedPanel.hidden = !on;
    $("#sheet").scrollTop = 0;
  }
  const all = button("Выбрать все", "see-all", () => {
    const checked = selectable.some(({ e }) => !selected.has(e.id));
    selected.clear();
    if (checked) for (const { e } of selectable) selected.add(e.id);
    update();
  });
  const reset = button("Вернуть общую скорость для всех", "see-all reset-speed", () => {
    settings.replySpeeds = {};
    for (const { override } of entries) override.value = "";
    update();
  });
  speed.node.hidden = all.hidden = !selectable.length;
  const entries = slots.map(({ e, reason }, index) => {
    const checkbox = input("checkbox", "", { disabled: reason === "KEY_UNAVAILABLE" });
    const details = el("small", "hint");
    checkbox.onchange = () => {
      if (checkbox.checked) selected.add(e.id);
      else selected.delete(e.id);
      update();
    };
    const override = replySpeed(index, settings.replySpeeds[e.id], (rate) => {
      if (rate) settings.replySpeeds[e.id] = rate;
      else delete settings.replySpeeds[e.id];
      update();
    });
    const label = el(
      "label",
      "check-line",
      checkbox,
      el("span", "stack", el("span", "truncate", e.text), details),
    );
    list.append(el("div", "typing-reply", label, override));
    return { checkbox, details, override };
  });
  const plan = () => planTyping(scene, selected, settings, slots);
  function update() {
    let candidate, limits;
    try {
      limits = typingSlots(scene, settings, slots);
      candidate = plan();
    } catch (error) {
      report(note, error.message, true);
      apply.disabled = true;
      return;
    }
    const { changes, shift, scene: next, slots: planned, blocked } = candidate;
    const manual = settings.visibility === "manual";
    speed.limit(minimumTypingSpeed(limits, selected, settings));
    reset.hidden = !next.keyboard.replySpeeds;
    planned.forEach(({ e, span, earliest, issue, reason, available, minRate }, i) => {
      const { checkbox, details, override } = entries[i];
      checkbox.checked = selected.has(e.id);
      override.hidden = !checkbox.checked;
      for (const option of override.options) {
        const rate = option.value ? Number(option.value) : settings.keysPerSecond;
        option.disabled = !!rate && rate < limits[i].minRate;
      }
      const invalid = checkbox.checked && !!reason;
      details.className = invalid ? "error" : "hint";
      if (invalid) {
        if (!available && manual) details.textContent = "Клавиатура закрыта до отправки";
        else if (minRate <= maxTypingSpeed) details.textContent = "Минимум — " + rateLabel(minRate);
        else if (available >= limits[i].keys.length * 2) details.textContent = "Подходит только «Авто»";
        else details.textContent = "Мало времени на набор";
        return;
      }
      const extra = changes.get(e.id) || Math.max(0, earliest - e.atMs);
      const duration = seconds(Math.round((span * 1000) / next.output.fps));
      details.textContent = checkbox.disabled
        ? "Сразу · " + issue
        : checkbox.checked
          ? "Набор " + duration + (extra ? " · пауза +" + seconds(extra) : " · " + preciseTime(e.atMs))
          : reason && manual
            ? "Не хватает времени в интервале"
            : extra
              ? "Нужна пауза +" + seconds(extra)
              : preciseTime(e.atMs) + " · сразу";
    });
    all.textContent = selected.size === selectable.length ? "Снять выбор" : "Выбрать все";
    const tooLong = next.output.durationMs > 120000;
    const unchanged =
      !shift &&
      next.keyboard.mode === scene.keyboard.mode &&
      (next.keyboard.visibility || "always") === (scene.keyboard.visibility || "always") &&
      JSON.stringify(next.keyboard.intervals) === JSON.stringify(scene.keyboard.intervals) &&
      next.keyboard.keysPerSecond === scene.keyboard.keysPerSecond &&
      selected.size === (scene.keyboard.replyIds?.length || 0) &&
      (scene.keyboard.replyIds || []).every(
        (id) => selected.has(id) && next.keyboard.replySpeeds?.[id] === scene.keyboard.replySpeeds?.[id],
      );
    apply.disabled = tooLong || unchanged || !!blocked.length;
    let hint;
    if (blocked.length) {
      const { e, minRate, available, keys } = blocked[0];
      const number = planned.findIndex((slot) => slot.e.id === e.id) + 1;
      const action = manual ? "Увеличьте интервал" : "Увеличьте паузу";
      hint =
        "Реплика " +
        number +
        ". " +
        (minRate <= maxTypingSpeed
          ? "Минимум — " + rateLabel(minRate) + ". " + action + " или ускорьте набор."
          : available >= keys.length * 2
            ? "Выберите «Авто» " + (manual ? "или увеличьте интервал." : "или увеличьте паузу.")
            : action + " или снимите отметку с реплики.");
      apply.textContent = "Применить";
    } else if (manual && !selected.size) {
      hint = "Клавиатура появится по таймлайну. Сообщения отправятся без набора.";
      apply.textContent = "Применить";
    } else if (!selectable.length) {
      hint = "Для набора добавьте исходящее сообщение. Показать клавиатуру без набора можно по таймлайну.";
      apply.textContent = scene.keyboard.mode === "live" ? "Выключить клавиатуру" : "Применить";
    } else if (shift) {
      hint =
        "Ролик станет длиннее на " +
        seconds(shift) +
        ". Новая длина — " +
        seconds(next.output.durationMs) +
        ".";
      apply.textContent = changes.size === 1 ? "Добавить паузу и применить" : "Добавить паузы и применить";
    } else if (selected.size) {
      hint = "С набором · " + selected.size + " из " + slots.length + ". Время отправки сохранится.";
      apply.textContent = scene.keyboard.mode === "off" ? "Включить клавиатуру" : "Применить";
    } else if (scene.keyboard.mode === "live") {
      hint = "Все реплики появятся сразу. Клавиатура будет выключена.";
      apply.textContent = "Выключить клавиатуру";
    } else {
      hint = "Клавиатура выключена. Отметьте ответы, которые нужно набрать.";
      apply.textContent = "Включить клавиатуру";
    }
    if (tooLong) hint += " Лимит — 120 с. Ускорьте набор или снимите часть отметок.";
    report(note, hint, tooLong || !!blocked.length);
  }
  confirmScene(
    apply,
    () => {
      const result = plan();
      if (result.blocked.length) throw new Error("Ускорьте набор или измените время показа клавиатуры.");
      return result.scene;
    },
    commit,
    note,
  );
  const heading = el("div", "section-title typing-heading", el("span", "", "Мои сообщения"), all);
  heading.hidden = list.hidden = !slots.length;
  const speedPanel = el("div", "stack typing-panel", speed.node, heading, list, reset);
  const footer = el("div", "typing-actions", note, apply);
  $("#content").append(tabs, visibility, speedPanel, footer);
  showSpeed(!!slots.length && !!back && settings.visibility !== "manual");
  update();
}
