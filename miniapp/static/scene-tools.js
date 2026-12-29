import { $, button, el, input, preciseTime } from "./ui.js";
import { maxTypingSpeed, planTyping, typingSlots } from "./timeline.js";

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
  function pick(rate) {
    settings.keysPerSecond = rate;
    slider.value = rate || 5;
    value.textContent = rate ? rateLabel(rate) : "Авто";
    slider.setAttribute("aria-valuetext", rate ? rateLabel(rate) : "Автоматически");
    for (const [i, button] of Array.from(presets.children).entries())
      button.setAttribute("aria-pressed", String(options[i][1] === rate));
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
  pick(settings.keysPerSecond);
  return el("div", "typing-speed", el("div", "section-title", title, value), presets, slider);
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

export function typingEditor(scene, modal, commit, { back, initial = scene.keyboard } = {}) {
  modal("Набор сообщений", back);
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
  };
  const speed = speedControl(settings, update);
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
  speed.hidden = all.hidden = apply.hidden = !selectable.length;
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
    const { changes, shift, scene: next, slots: planned } = plan();
    reset.hidden = !next.keyboard.replySpeeds;
    planned.forEach(({ e, span, earliest, issue }, i) => {
      const { checkbox, details, override } = entries[i];
      checkbox.checked = selected.has(e.id);
      override.hidden = !checkbox.checked;
      const extra = changes.get(e.id) || Math.max(0, earliest - e.atMs);
      const duration = seconds(Math.round((span * 1000) / next.output.fps));
      details.textContent = checkbox.disabled
        ? "Сразу · " + issue
        : checkbox.checked
          ? "Набор " + duration + (extra ? " · пауза +" + seconds(extra) : " · " + preciseTime(e.atMs))
          : extra
            ? "Нужна пауза +" + seconds(extra)
            : preciseTime(e.atMs) + " · сразу";
    });
    all.textContent = selected.size === selectable.length ? "Снять выбор" : "Выбрать все";
    const tooLong = next.output.durationMs > 120000;
    const unchanged =
      !shift &&
      next.keyboard.keysPerSecond === scene.keyboard.keysPerSecond &&
      selected.size === (scene.keyboard.replyIds?.length || 0) &&
      (scene.keyboard.replyIds || []).every(
        (id) => selected.has(id) && next.keyboard.replySpeeds?.[id] === scene.keyboard.replySpeeds?.[id],
      );
    apply.disabled = tooLong || unchanged;
    let hint;
    if (!selectable.length) {
      hint = "Измените текст хотя бы одного сообщения, чтобы включить набор.";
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
    report(note, hint, tooLong);
  }
  if (!slots.length) {
    $("#content").append(el("p", "hint", "Добавьте исходящее сообщение, чтобы выбрать его для набора."));
    return;
  }
  confirmScene(apply, () => plan().scene, commit, note);
  $("#content").append(
    speed,
    el("div", "section-title typing-heading", el("span", "", "Мои сообщения"), all),
    list,
    reset,
    note,
    apply,
  );
  update();
}
