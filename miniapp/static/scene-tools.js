import { $, button, el, input, preciseTime } from "./ui.js";
import { planTyping, typingSlots } from "./timeline.js";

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
