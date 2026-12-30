import { button, el, field, input, preciseTime } from "./ui.js";
import { frameAt, keyboardLevel, keyboardWindows } from "./timeline.js";

const modes = [
  ["always", "Всегда на экране", ""],
  ["typing", "Только при наборе", "Клавиатура откроется перед первым нажатием и скроется после отправки."],
  ["manual", "По таймлайну", "Задайте время в секундах или перетащите границы. На открытие нужно 0,2 с."],
  ["hidden", "Скрыта", "Текст набирается в поле ввода без видимых клавиш."],
];

function suggested(scene, slots, selected) {
  const { fps, durationMs } = scene.output;
  const keyboard = { mode: "live", visibility: "typing", replyIds: [...selected] };
  const windows = keyboardWindows({ ...scene, keyboard }, slots);
  if (!windows.length || slots.some(({ e, reason }) => selected.has(e.id) && reason))
    return [{ openMs: 0, closeMs: durationMs }];
  return windows.map(({ open, close }) => ({
    openMs: Math.floor((open * 1000) / fps),
    closeMs: Math.min(durationMs, Math.floor((close * 1000) / fps)),
  }));
}

export function visibilityControl(scene, settings, slots, selected, position, update) {
  const duration = scene.output.durationMs;
  const select = el("select");
  for (const [mode, title] of modes) select.append(new Option(title, mode));
  select.value = settings.visibility || "always";
  const hint = el("p", "hint");
  const rows = el("div", "ime-rows");
  const bands = el("div", "ime-bands");
  const rail = el("div", "ime-rail", bands);
  const positionMarker = el("i", "ime-cursor");
  positionMarker.style.left = (position * 100) / duration + "%";
  const boundaries = ["openMs", "closeMs"];
  let active = 0;
  let intervals = settings.intervals || suggested(scene, slots, selected);
  const sliders = boundaries.map((key, index) => {
    const slider = input("range", 0, { min: 0, max: duration, step: 1 });
    slider.setAttribute("aria-label", index ? "Скрытие на таймлайне" : "Открытие на таймлайне");
    slider.oninput = () => setBoundary(key, Number(slider.value));
    rail.append(slider);
    return slider;
  });
  const marks = el("div", "ime-times", el("span", "", "00:00"), el("span", "", preciseTime(duration)));
  const add = button(
    "Интервал",
    "see-all",
    () => {
      // Prefer a gap at the playhead, then use the longest free part of the timeline.
      const gaps = [];
      for (let i = 0; i <= intervals.length; i++) {
        const openMs = i === 0 ? 0 : intervals[i - 1].closeMs + 250;
        const closeMs = i === intervals.length ? duration : intervals[i].openMs - 250;
        if (closeMs - openMs >= 300) gaps.push({ openMs, closeMs, i });
      }
      const gap =
        gaps.find(({ openMs, closeMs }) => position >= openMs && position <= closeMs) ||
        gaps.sort((a, b) => b.closeMs - b.openMs - (a.closeMs - a.openMs))[0];
      if (!gap) {
        help.textContent = "Сначала сократите один из интервалов, чтобы освободить место для нового.";
        return;
      }
      active = gap.i;
      intervals.splice(active, 0, { openMs: gap.openMs, closeMs: gap.closeMs });
      rebuild();
      rows.children[active].querySelector("input").focus();
      update();
    },
    "plus",
  );
  const help = el("p", "hint");
  help.setAttribute("role", "status");
  const here = el(
    "div",
    "ime-here",
    el("span", "hint", preciseTime(position)),
    button("Открыть здесь", "see-all", () => setBoundary("openMs", position)),
    button("Скрыть здесь", "see-all", () => setBoundary("closeMs", position)),
  );
  here.hidden = position <= 0 || position >= duration;
  const editor = el("div", "ime-editor", rail, marks, here, rows, add, help);
  function setBoundary(key, value) {
    intervals[active][key] = value;
    const field = rows.children[active].querySelectorAll("input")[boundaries.indexOf(key)];
    field.value = value / 1000;
    paint();
    update();
  }
  function paint() {
    help.textContent = "";
    bands.replaceChildren(positionMarker);
    intervals.forEach(({ openMs, closeMs }, i) => {
      const item = el("span", i === active ? "current" : "");
      rows.children[i].querySelector(".ime-index").setAttribute("aria-pressed", String(i === active));
      item.style.left = (Math.max(0, openMs) * 100) / duration + "%";
      item.style.width = (Math.max(0, closeMs - openMs) * 100) / duration + "%";
      bands.append(item);
      rows.children[i].classList.toggle("current", i === active);
    });
    sliders.forEach((slider, i) => {
      const value = intervals[active][boundaries[i]];
      slider.value = Number.isFinite(value) ? value : 0;
      slider.setAttribute("aria-valuetext", preciseTime(Number(slider.value)));
    });
    add.disabled = intervals.length >= 200;
  }
  function rebuild() {
    rows.replaceChildren();
    intervals.forEach((item, index) => {
      const fields = boundaries.map((key, i) => {
        const box = input("number", item[key] / 1000, {
          min: 0,
          max: duration / 1000,
          step: 0.001,
          required: true,
          inputMode: "decimal",
        });
        const label = i ? "Скрыть, с" : "Открыть, с";
        box.setAttribute("aria-label", label + " · интервал " + (index + 1));
        box.onfocus = () => {
          active = index;
          paint();
        };
        box.oninput = () => {
          active = index;
          item[key] = box.validity.valid ? Math.round(box.valueAsNumber * 1000) : NaN;
          paint();
          update();
        };
        return field(label, box);
      });
      const remove = button(
        "Удалить интервал " + (index + 1),
        "ico",
        () => {
          intervals.splice(index, 1);
          active = Math.min(index, intervals.length - 1);
          rebuild();
          update();
        },
        "trash",
        true,
      );
      remove.disabled = intervals.length === 1;
      const use = button(String(index + 1), "ime-index", () => {
        active = index;
        paint();
      });
      use.setAttribute("aria-label", "Выбрать интервал " + (index + 1));
      rows.append(el("div", "ime-row", use, ...fields, remove));
    });
    paint();
  }
  function display() {
    settings.visibility = select.value;
    hint.textContent = modes.find(([mode]) => mode === select.value)[2];
    hint.hidden = !hint.textContent;
    editor.hidden = select.value !== "manual";
    if (editor.hidden) delete settings.intervals;
    else {
      settings.intervals = intervals;
      rebuild();
    }
  }
  select.onchange = () => {
    display();
    update();
  };
  display();
  return el("div", "ime-control", field("Показ клавиатуры", select), hint, editor);
}

// A compact representation for the editor. The exported video uses native FlorisBoard.
const rowsByLayout = {
  ru: ["йцукенгшщзх", "фывапролджэ", "⇧ячсмитьбю⌫"],
  en: ["qwertyuiop", "asdfghjkl", "⇧zxcvbnm⌫"],
  symbols: ["1234567890", "@#₽%&-+()", "!?.,:;/=⌫"],
};
function keyLayout(key) {
  if (/^[а-яё]$/i.test(key)) return "ru";
  if (/^[a-z]$/i.test(key)) return "en";
  if (/^[\x21-\x7e₽]$/.test(key)) return "symbols";
  return key && key !== " " ? "emoji" : "";
}

export function keyboardPreview(host, scene, slots, steps) {
  const windows = keyboardWindows(scene, slots);
  const { fps, durationMs } = scene.output;
  let lastLayout, lastKey;
  const keys = new Map();
  let active;
  const board = el("div", "ime-board");
  host.replaceChildren(board);
  host.hidden = !windows.length;
  function showLayout(layout, key) {
    board.replaceChildren();
    keys.clear();
    const emoji = layout === "emoji";
    const lines = emoji
      ? [
          [...new Set([key, "👍", "❤️", "😂", "🥹", "🙏", "🔥", "👋", "✨"])].slice(0, 8),
          [..."😊🌟🎉💙😁🥰🎁🤗"],
        ]
      : rowsByLayout[layout];
    for (const row of [...lines, ["123", ",", " ", ".", "↵"]]) {
      const strip = el("div", "ime-key-row");
      for (const glyph of row) {
        const title = glyph === " " ? (layout === "en" ? "English" : "Русский") : glyph;
        const item = el("span", glyph === " " ? "space" : "", title);
        keys.set(glyph, item);
        strip.append(item);
      }
      board.append(strip);
    }
    board.classList.toggle("emoji", emoji);
    lastLayout = layout;
    lastKey = key;
    active = null;
  }
  return (ms) => {
    if (!windows.length) return;
    const frame = frameAt(Math.min(durationMs, ms + 1), fps) - 1;
    const progress = keyboardLevel(windows, frame);
    host.style.setProperty("--ime-visible", progress);
    if (!progress) return;
    let layout = "ru",
      current = "",
      held = "";
    for (const step of steps) {
      if (!step.key) continue;
      if (step.down > ms) break;
      const kind = keyLayout(step.key);
      if (kind) {
        layout = kind;
        current = step.key;
      }
      if (step.at > ms) {
        held = step.key.toLowerCase();
        break;
      }
    }
    if (layout !== lastLayout || (layout === "emoji" && current !== lastKey)) showLayout(layout, current);
    const next = keys.get(held);
    if (next !== active) {
      active?.classList.remove("pressed");
      next?.classList.add("pressed");
      active = next;
    }
  };
}
