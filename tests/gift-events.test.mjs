import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  checkGiftFields,
  giftDisplay,
  giftPrice,
  ruleFor,
  switchGift,
} from "../miniapp/static/gift-events.js";

const rules = JSON.parse(readFileSync(new URL("../studio/resources/gift-actions.json", import.meta.url)));
const names = { sender: "Мира", peer: "Лёша", gift: "Light Sword #83 744" };
const gift = { kind: "gift", asset: "moon-demo@1" };
const check = (fields, kind = "collectible") => checkGiftFields(rules, { ...gift, ...fields }, kind);
const notice = (view) => view.parts.join("").replaceAll("\u00a0", " ");

test("omitted and explicit auto choose a neutral gift notice in either direction", () => {
  for (const [kind, incoming, outgoing] of [
    ["regular", "Мира отправил(а) Вам подарок", "Вы отправили подарок"],
    [
      "collectible",
      "Мира передал(а) Вам уникальный коллекционный подарок",
      "Вы передали уникальный коллекционный подарок",
    ],
  ]) {
    for (const row of [gift, { ...gift, giftAction: "auto" }]) {
      check(row, kind);
      const rule = ruleFor(rules, row, kind);
      assert.equal(notice(giftDisplay(rule, row, false, names)), incoming);
      assert.equal(notice(giftDisplay(rule, row, true, names)), outgoing);
      assert.equal(giftPrice(row), "");
    }
  }
});

test("changing gifts only drops an incompatible action and its details", () => {
  const row = { ...gift, giftAction: "sale", priceTon: "0.25", caption: "Сюрприз" };
  assert.equal(switchGift(rules, row, "diamond-ring-silver@1", "collectible"), true);
  assert.equal(row.priceTon, "0.25");
  assert.equal(switchGift(rules, row, "love-heart@1", "regular"), false);
  assert.deepEqual(row, { kind: "gift", asset: "love-heart@1", caption: "Сюрприз" });
  assert.equal(ruleFor(rules, row, "regular"), rules.send);
  Object.assign(row, { giftAction: "priced", priceStars: 15 });
  assert.equal(switchGift(rules, row, gift.asset, "collectible"), false);
  assert.deepEqual(row, { ...gift, caption: "Сюрприз" });
  assert.equal(ruleFor(rules, row, "collectible"), rules.transfer);
  Object.assign(row, { giftAction: "channel", channel: "@news" });
  assert.equal(switchGift(rules, row, "love-heart@1", "regular"), false);
  assert.equal("channel" in row, false);
});

test("prices use Russian star forms and precise decimal TON amounts", () => {
  for (const [priceStars, value] of [
    [1, "1 звезду"],
    [2, "2 звезды"],
    [5, "5 звёзд"],
    [11, "11 звёзд"],
    [14, "14 звёзд"],
    [21, "21 звезду"],
    [1024, "1 024 звезды"],
    [9112, "9 112 звёзд"],
  ]) {
    assert.equal(giftPrice({ priceStars }), value);
  }
  assert.equal(giftPrice({ priceTon: "0.000000001" }), "0,000000001 TON");
  assert.equal(giftPrice({ priceTon: "999999999.999999999" }), "999 999 999,999999999 TON");
  assert.equal(giftPrice({ priceTon: "1200.300000" }), "1 200,3 TON");
  assert.equal(giftPrice({ priceTon: "15.0" }), "15 TON");
});

test("every compatible action renders all its values and rejects unrelated fields", () => {
  for (const [key, rule] of Object.entries(rules)) {
    const row = { ...gift, giftAction: key };
    if (rule.price) row.priceStars = 15;
    if (rule.channel) row.channel = "@news";
    for (const kind of ["regular", "collectible"]) {
      if (rule.kind && rule.kind !== kind) {
        assert.throws(() => check(row, kind), /тип подарка/);
        continue;
      }
      check(row, kind);
      assert.equal(ruleFor(rules, row, kind), rule);
      for (const outgoing of [false, true]) {
        const view = giftDisplay(rule, row, outgoing, names);
        assert.ok(view.parts.every((p) => typeof p === "string"));
        assert.doesNotMatch(notice(view), /[{}]/);
        assert.equal(notice(view).includes("15 звёзд"), !!rule.price);
        assert.equal(notice(view).includes("@news"), !!rule.channel);
      }
      if (rule.price || rule.channel) assert.throws(() => check({ giftAction: key }, kind));
      if (!rule.price) assert.throws(() => check({ ...row, priceStars: 1 }, kind));
      if (!rule.channel) assert.throws(() => check({ ...row, channel: "@news" }, kind));
      const ton = { giftAction: key, priceTon: "1.25" };
      if (rule.price === "either") check(ton, kind);
      else assert.throws(() => check(ton, kind));
    }
  }
});

test("bad gift events cannot enter a draft via JSON import", () => {
  for (const giftAction of [null, 5, "invalid", "toString", "__proto__"])
    assert.throws(() => check({ giftAction }));
  for (const channel of ["", " ", "test\n", 9, "я".repeat(65)])
    assert.throws(() => check({ giftAction: "channel", channel }));
  for (const priceTon of [0, "0.00", "1.1\n", "3.4e2", "-1", "1,23", "01", "0.0000000001", "1000000000"])
    assert.throws(() => check({ giftAction: "sale", priceTon }));
  for (const priceStars of [1.1, null, "4", 0, -1, 1000000000])
    assert.throws(() => check({ giftAction: "sale", priceStars }));
  assert.throws(() => check({ giftAction: "sale", priceStars: 5, priceTon: "1" }));
  assert.throws(() => check({ giftAction: "sale", kind: "message" }));
});

test("names, amounts and grouped edition numbers stay literal in the notice", () => {
  const custom = { ...names, sender: "{gift} $1" };
  const row = { ...gift, giftAction: "sale", priceStars: 5000 };
  const buyer = giftDisplay(rules.sale, row, false, custom);
  assert.equal(buyer.parts[1], custom.sender);
  assert.ok(buyer.parts.includes("Light Sword\u00a0#83\u00a0744"));
  assert.ok(buyer.parts.includes("5\u00a0000\u00a0звёзд"));
  assert.equal(buyer.ribbon, "подарок");
  assert.equal(buyer.title, "Купленный подарок");
  const seller = giftDisplay(rules.sale, row, true, names);
  assert.equal(seller.ribbon, "продан");
  assert.equal(seller.title, "Проданный подарок");
  const anonymous = giftDisplay(rules.anonymous, gift, false, names);
  assert.doesNotMatch(anonymous.title + notice(anonymous), /Мира/);
  const channel = giftDisplay(rules.channel, { ...gift, channel: "  {price} $1  " }, false, names);
  assert.equal(channel.parts.at(-2), "{price} $1");
});
