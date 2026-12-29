import { button, el, field } from "./ui.js";

const labels = {
  popular: "Популярные",
  smileys_emotion: "Смайлы и эмоции",
  people_body: "Люди и жесты",
  animals_nature: "Животные и природа",
  food_drink: "Еда и напитки",
  travel_places: "Места и транспорт",
  activities: "Спорт и увлечения",
  objects: "Предметы",
  symbols: "Символы",
  flags: "Флаги",
};
const popular =
  "😊 😂 ❤️ 😍 🔥 🥰 👍 😁 🥹 🤗 🤣 🥳 😘 🎉 😅 🤔 😎 🙏 😭 🙂 🙃 🤝 🫶 💔 ✨ 👋 😢 💯 😇 🙌 🤭 👌".split(
    " ",
  );

export function emojiField(label, text, groups, maxChars) {
  const panel = el("div", "emoji-panel");
  const grid = el("div", "emoji-grid");
  const category = el("select");
  const tone = el("select");
  const note = el("small", "hint");
  note.setAttribute("role", "status");
  category.setAttribute("aria-label", "Категория эмодзи");
  tone.setAttribute("aria-label", "Оттенок кожи");
  for (const [id, name] of Object.entries(labels)) category.append(new Option(name, id));
  for (const [i, value] of ["", "🏻", "🏼", "🏽", "🏾", "🏿"].entries()) {
    tone.append(new Option(["✋", "✋🏻", "✋🏼", "✋🏽", "✋🏾", "✋🏿"][i], value));
  }
  function insert(key) {
    const { selectionStart: start, selectionEnd: end } = text;
    const value = text.value.slice(0, start) + key + text.value.slice(end);
    if (Array.from(value).length > maxChars) {
      note.textContent = "Для этого эмодзи не хватает места. Сократите текст.";
      return;
    }
    text.setRangeText(key, start, end, "end");
    text.dispatchEvent(new Event("input", { bubbles: true }));
    note.textContent = "";
  }
  text.addEventListener("input", () => (note.textContent = ""));
  function populate() {
    const id = category.value;
    const keys = id === "popular" ? popular : groups[id].join(" ").split(" ");
    tone.hidden = id !== "people_body";
    grid.replaceChildren();
    for (const key of keys) {
      if (!tone.hidden && (key.match(/\p{Emoji_Modifier}/u)?.[0] || "") !== tone.value) continue;
      const option = button(key, "", () => insert(key));
      option.tabIndex = grid.childElementCount ? -1 : 0;
      grid.append(option);
    }
    grid.scrollTop = 0;
  }
  category.onchange = tone.onchange = populate;
  grid.onkeydown = (event) => {
    const step = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
    const offset = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: step, ArrowUp: -step }[event.key];
    if (!offset) return;
    event.preventDefault();
    const next = grid.children[Array.prototype.indexOf.call(grid.children, event.target) + offset];
    if (next) next.focus();
  };
  grid.onfocusin = (event) => {
    grid.querySelector('[tabindex="0"]').tabIndex = -1;
    event.target.tabIndex = 0;
  };
  panel.hidden = true;
  panel.id = "emoji-panel";
  panel.append(el("div", "emoji-controls", category, tone), grid, note);
  const toggle = button(
    "Эмодзи",
    "ico emoji-toggle",
    () => {
      panel.hidden = !panel.hidden;
      toggle.setAttribute("aria-expanded", String(!panel.hidden));
      if (!panel.hidden) {
        if (!grid.childElementCount) populate();
        panel.scrollIntoView({ block: "nearest" });
      }
    },
    "smile",
    true,
  );
  toggle.setAttribute("aria-expanded", "false");
  toggle.setAttribute("aria-controls", panel.id);
  const wrap = el("div", "emoji-field", field(label, text), toggle, panel);
  wrap.onkeydown = (event) => {
    if (event.key === "Escape" && !panel.hidden) {
      event.preventDefault();
      toggle.click();
      toggle.focus();
    }
  };
  return wrap;
}
