import { $, button, el, field, input, preciseTime } from "./ui.js";
import { insertDialogue, planTyping, typingSlots } from "./timeline.js";

const seconds = (ms) => (ms / 1000).toLocaleString("ru-RU", { maximumFractionDigits: 3 }) + " с";
function options(items, selected) {
  const select = el("select");
  for (const [value, label] of items) select.append(new Option(label, value));
  select.value = selected;
  return select;
}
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

export function dialogueEditor(scene, available, modal, commit) {
  modal("Вставить диалог");
  const peer = scene.participants.find((p) => p.id !== scene.selfId);
  const self = scene.participants.find((p) => p.id === scene.selfId);
  const last = scene.events.at(-1);
  const first = options(
    [
      [peer.id, peer.name],
      [self.id, self.name],
    ],
    last.senderId === self.id ? peer.id : self.id,
  );
  const mode = options(
    [
      ["append", "В конец"],
      ["replace", "Заменить"],
    ],
    "append",
  );
  const tempo = options(
    [
      ["fast", "Быстрый"],
      ["normal", "Обычный"],
      ["slow", "Спокойный"],
    ],
    "normal",
  );
  const time = input("time", last.chatTime, { required: true });
  const type = input("checkbox", "", { checked: scene.keyboard.mode === "live" });
  const keyboardLabel = el("label", "check-line", type, "Набирать новые ответы на клавиатуре");
  keyboardLabel.hidden = !available && !type.checked;
  const text = input("textarea", "", {
    rows: 5,
    maxLength: 100000,
    placeholder: "[19:00] " + peer.name + ": Ты где?\nЯ: Уже у входа.\n[19:01] " + peer.name + ": Жду!",
  });
  const summary = el("p", "hint");
  summary.setAttribute("role", "status");
  const preview = el("div", "dialogue-sample");
  const apply = button("Добавить", "primary");
  const warning = el("p", "hint", "Сообщения и подарки в сцене будут заменены. Действие можно отменить.");
  const build = () => {
    if (!time.value) throw new Error("Укажите начальное время в чате.");
    return insertDialogue(scene, text.value, {
      append: mode.value === "append",
      first: first.value,
      tempo: tempo.value,
      time: time.value,
      type: type.checked,
    });
  };
  function update() {
    preview.replaceChildren();
    apply.disabled = true;
    warning.hidden = mode.value === "append";
    apply.textContent = warning.hidden ? "Добавить" : "Заменить события";
    if (!text.value.trim()) return report(summary, "");
    try {
      const proposed = build();
      for (const row of proposed.rows) {
        const mine = row.senderId === scene.selfId;
        preview.append(
          el(
            "div",
            mine ? "sample-row me" : "sample-row",
            el("small", "", preciseTime(row.atMs)),
            el("b", "truncate", mine ? self.name : peer.name),
            el("span", "truncate", row.text),
          ),
        );
      }
      const outgoing = proposed.rows.filter((e) => e.senderId === scene.selfId).length;
      const stats = [
        "Реплик: " + proposed.rows.length,
        "Ролик: " + seconds(proposed.scene.output.durationMs),
      ];
      if (type.checked && outgoing) stats.push("С набором: " + proposed.typed + " из " + outgoing);
      report(summary, stats.join(" · "));
      apply.disabled = false;
    } catch (err) {
      report(summary, err.message, true);
    }
  }
  mode.onchange = () => {
    time.value = mode.value === "append" ? last.chatTime : scene.events[0].chatTime;
    first.value = mode.value === "append" && last.senderId !== self.id ? self.id : peer.id;
    update();
  };
  for (const node of [first, tempo, time, type, text]) node.addEventListener("input", update);
  confirmScene(apply, () => build().scene, commit, summary);
  $("#content").append(
    el(
      "p",
      "hint",
      "По одной реплике на строку. Перед текстом можно указать время в скобках и имя с двоеточием. Без имён участники говорят по очереди.",
    ),
    field("Текст диалога", text),
    el("div", "inline", field("Действие", mode), field("Темп", tempo)),
    el("div", "inline", field("Кто начинает", first), field("Время в чате", time)),
    keyboardLabel,
    warning,
    preview,
    summary,
    apply,
  );
  update();
  text.focus();
}

export function typingEditor(scene, modal, commit) {
  modal("Набор сообщений");
  const slots = typingSlots(scene);
  const list = el("div", "typing-list");
  const note = el("p", "hint");
  note.setAttribute("role", "status");
  const apply = button("Применить", "primary");
  const selected = new Set(scene.keyboard.replyIds);
  const all = button("Выбрать все", "see-all", () => {
    const checked = selectable.some(({ e }) => !selected.has(e.id));
    selected.clear();
    if (checked) for (const { e } of selectable) selected.add(e.id);
    update();
  });
  const selectable = slots.filter((slot) => slot.reason !== "KEY_UNAVAILABLE");
  all.hidden = !selectable.length;
  const entries = slots.map(({ e, reason }) => {
    const checkbox = input("checkbox", "", { disabled: reason === "KEY_UNAVAILABLE" });
    const details = el("small", "hint");
    checkbox.onchange = () => {
      if (checkbox.checked) selected.add(e.id);
      else selected.delete(e.id);
      update();
    };
    list.append(
      el("label", "check-line", checkbox, el("span", "stack", el("span", "truncate", e.text), details)),
    );
    return { checkbox, details };
  });
  const plan = () => planTyping(scene, selected);
  function update() {
    const { changes, shift, scene: next } = plan();
    typingSlots(next).forEach(({ e, earliest }, i) => {
      const { checkbox, details } = entries[i];
      checkbox.checked = selected.has(e.id);
      const extra = changes.get(e.id) || Math.max(0, earliest - e.atMs);
      details.textContent = checkbox.disabled
        ? "Сразу · неподдерживаемые символы или двойной пробел"
        : extra
          ? (checkbox.checked ? "Добавим паузу " : "Нужна пауза +") + seconds(extra)
          : preciseTime(e.atMs) + (checkbox.checked ? " · с набором" : " · сразу");
    });
    all.textContent = selected.size === selectable.length ? "Снять выбор" : "Выбрать все";
    const tooLong = next.output.durationMs > 120000;
    const unchanged =
      selected.size === (scene.keyboard.replyIds?.length || 0) &&
      (scene.keyboard.replyIds || []).every((id) => selected.has(id));
    apply.disabled = tooLong || unchanged;
    const hint = shift
      ? "Последующие события сдвинутся на " +
        seconds(shift) +
        ". Длина ролика — " +
        seconds(next.output.durationMs) +
        "."
      : selected.size
        ? "С набором · " + selected.size + " из " + slots.length + ". Время отправки сохранится."
        : scene.keyboard.mode === "live"
          ? "Все реплики появятся сразу. Клавиатура будет выключена."
          : "Клавиатура выключена. Отметьте ответы, которые нужно набрать.";
    report(note, hint + (tooLong ? " Лимит — 120 с. Снимите часть отметок." : ""), tooLong);
    apply.textContent = shift
      ? changes.size === 1
        ? "Добавить паузу и применить"
        : "Добавить паузы и применить"
      : selected.size || unchanged
        ? "Применить"
        : "Выключить клавиатуру";
  }
  if (!slots.length) {
    $("#content").append(el("p", "hint", "Добавьте исходящее сообщение, чтобы выбрать его для набора."));
    return;
  }
  confirmScene(apply, () => plan().scene, commit, note);
  $("#content").append(
    el(
      "p",
      "hint",
      "Отметьте свои ответы для набора. Если времени мало, можно добавить паузу перед отправкой.",
    ),
    all,
    list,
    note,
    apply,
  );
  update();
}
