import { el, field, input } from "./ui.js";

const tonPattern = /^(?!0(?:[.]0+)?$)(?:0|[1-9][0-9]{0,8})(?:[.][0-9]{1,9})?$/;
const group = (value) => String(value).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
export const defaultAction = (kind) => (kind === "collectible" ? "transfer" : "send");

export function ruleFor(rules, row, kind) {
  const action = row.giftAction ?? "auto";
  const key = action === "auto" ? defaultAction(kind) : action;
  if (typeof key !== "string" || !Object.hasOwn(rules, key)) return null;
  const rule = rules[key];
  return kind && rule.kind && rule.kind !== kind ? null : rule;
}

// Match the scene schema even when an imported Telegram asset is currently unavailable.
export function checkGiftFields(rules, row, kind) {
  if (row.kind !== "gift") {
    if (["giftAction", "priceStars", "priceTon", "channel"].some((key) => key in row))
      throw new Error("Событие подарка можно выбрать только у подарка.");
    return;
  }
  const rule = ruleFor(rules, row, kind);
  if (!rule || ("giftAction" in row && typeof row.giftAction !== "string"))
    throw new Error("Проверьте событие и тип подарка.");
  const stars = "priceStars" in row,
    ton = "priceTon" in row;
  if (Number(stars) + Number(ton) !== Number(Boolean(rule.price)))
    throw new Error(
      rule.price ? "Укажите одну сумму для события подарка." : "Для этого события цена не нужна.",
    );
  if (stars && (!Number.isInteger(row.priceStars) || row.priceStars < 1 || row.priceStars > 999999999))
    throw new Error("Укажите целое число звёзд от 1 до 999 999 999.");
  if (
    ton &&
    (rule.price !== "either" || typeof row.priceTon !== "string" || !tonPattern.test(row.priceTon))
  )
    throw new Error("Укажите положительную сумму TON до 9 знаков до и после запятой.");
  const hasChannel = "channel" in row;
  if (
    !!rule.channel !== hasChannel ||
    (hasChannel &&
      (typeof row.channel !== "string" ||
        !row.channel.trim() ||
        Array.from(row.channel).length > 64 ||
        /[\r\n]/.test(row.channel)))
  )
    throw new Error(
      rule.channel
        ? "Введите название канала до 64 символов."
        : "Канал укажите только при передаче каналу.",
    );
}

export function giftPrice(row) {
  if (row.priceTon) {
    const [whole, fraction = ""] = row.priceTon.split(".");
    const digits = fraction.replace(/0+$/, "");
    return group(whole) + (digits ? "," + digits : "") + " TON";
  }
  const n = row.priceStars;
  if (!n) return "";
  const form = n % 100 >= 11 && n % 100 <= 14 ? 0 : n % 10;
  return group(n) + (form === 1 ? " звезду" : form >= 2 && form <= 4 ? " звезды" : " звёзд");
}

export function giftDisplay(rule, row, outgoing, names) {
  const values = {
    ...names,
    gift: names.gift.replace(/ #[\d ]+$/, (suffix) => suffix.replaceAll(" ", "\u00a0")),
    price: giftPrice(row).replaceAll(" ", "\u00a0"),
    channel: row.channel?.trim(),
  };
  // Odd parts are values. Never run interpolation on the inserted name or caption.
  const parts = (outgoing ? rule.out : rule.in)
    .split(/\{(sender|peer|gift|price|channel)\}/)
    .map((part, i) => (i % 2 ? values[part] : part));
  return {
    parts,
    title: (outgoing ? rule.outTitle : rule.inTitle) ?? rule.title ?? "Подарок от " + names.sender,
    ribbon: (outgoing ? rule.outRibbon : rule.inRibbon) ?? rule.ribbon ?? "подарок",
  };
}

export function noticeNodes(parts) {
  return parts.map((text, i) => (i % 2 ? el("b", "", text) : text));
}

export function switchGift(rules, row, asset, kind) {
  row.asset = asset;
  if (!ruleFor(rules, row, kind)) {
    delete row.giftAction;
    delete row.priceStars;
    delete row.priceTon;
    delete row.channel;
    return false;
  }
  return true;
}

export function giftControls(rules, row, gift, describe) {
  const mode = el("select");
  const auto = defaultAction(gift.kind);
  mode.append(new Option("Авто · " + rules[auto].label.toLowerCase(), "auto"));
  for (const [key, rule] of Object.entries(rules)) {
    if (key !== auto && (!rule.kind || rule.kind === gift.kind)) mode.append(new Option(rule.label, key));
  }
  mode.value = row.giftAction === auto ? "auto" : (row.giftAction ?? "auto");

  const amounts = {
    stars: row.priceStars ?? (gift.kind === "regular" && row.giftAction === "priced" ? gift.stars : ""),
    ton: row.priceTon?.replace(".", ",") ?? "",
  };
  const currency = el("select");
  currency.append(new Option("Звёзды", "stars"), new Option("TON", "ton"));
  let unit = row.priceTon ? "ton" : "stars";
  const price = input("text", amounts[unit], { maxLength: 24, autocomplete: "off" });
  const channel = input("text", row.channel ?? "", { placeholder: "Название или @имя", maxLength: 128 });
  const amountFields = el("div", "inline", field("Сумма", price), field("Валюта", currency));
  const destination = field("Канал", channel);
  const preview = el("p", "gift-notice-preview");
  preview.setAttribute("role", "status");
  const box = el(
    "div",
    "gift-settings stack",
    field("Событие подарка", mode),
    amountFields,
    destination,
    preview,
  );
  function value() {
    const next = { ...row };
    delete next.giftAction;
    delete next.priceStars;
    delete next.priceTon;
    delete next.channel;
    if (mode.value !== "auto") next.giftAction = mode.value;
    if (!price.disabled) {
      const raw = price.value.replace(/[\s\u00a0\u202f]/g, "").replace(",", ".");
      if (unit === "ton") next.priceTon = raw;
      else next.priceStars = /^\d{1,9}$/.test(raw) ? Number(raw) : 0;
    }
    if (!channel.disabled) next.channel = channel.value.trim();
    return next;
  }
  function refresh() {
    const next = value();
    price.setCustomValidity("");
    channel.setCustomValidity("");
    preview.classList.remove("invalid");
    try {
      checkGiftFields(rules, next, gift.kind);
      preview.replaceChildren(...noticeNodes(describe(next).parts));
    } catch (error) {
      const invalid = channel.disabled ? price : channel;
      invalid.setCustomValidity(error.message);
      preview.classList.toggle("invalid", !!invalid.value);
      preview.textContent = invalid.value
        ? error.message
        : channel.disabled
          ? "Укажите сумму, чтобы увидеть уведомление."
          : "Укажите канал, чтобы увидеть уведомление.";
    }
  }
  function update() {
    const rule = rules[mode.value === "auto" ? auto : mode.value];
    amounts[unit] = price.value;
    price.disabled = amountFields.hidden = !rule.price;
    price.required = !!rule.price;
    channel.disabled = destination.hidden = !rule.channel;
    channel.required = !!rule.channel;
    currency.disabled = rule.price !== "either";
    if (currency.disabled) unit = "stars";
    else if (this === currency) unit = currency.value;
    currency.value = unit;
    if (mode.value === "priced" && !amounts.stars && gift.stars) amounts.stars = gift.stars;
    price.value = amounts[unit];
    price.placeholder = unit === "stars" ? "5 000" : "2,5";
    price.inputMode = unit === "stars" ? "numeric" : "decimal";
    refresh();
  }
  mode.onchange = currency.onchange = update;
  channel.oninput = price.oninput = refresh;
  update();
  function read() {
    const next = value();
    for (const key of ["giftAction", "priceStars", "priceTon", "channel"]) {
      if (key in next) row[key] = next[key];
      else delete row[key];
    }
  }
  return { box, refresh, read };
}
