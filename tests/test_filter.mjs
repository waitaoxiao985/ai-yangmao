import test from "node:test";
import assert from "node:assert/strict";
import { applyFilters, sortOffers, bandOf } from "../scripts/assets/filter.js";

const O = (id, over = {}) => ({ id, title: "T" + id, line: "gemini", deal_type: "card_key",
  risk: "medium", price_cny: 10, status: "active", last_seen: "2026-12-25",
  seller: "", tags: [], ...over });

test("archived hidden by default, shown with flag", () => {
  const list = [O("a"), O("b", { status: "archived" })];
  assert.equal(applyFilters(list, {}).length, 1);
  assert.equal(applyFilters(list, { showArchived: true }).length, 2);
});
test("filters combine", () => {
  const list = [O("a"), O("b", { line: "chatgpt" }), O("c", { risk: "high" }), O("d", { price_cny: 0 })];
  assert.deepEqual(applyFilters(list, { line: "gemini", risk: "medium", band: "le10" }).map(o => o.id), ["a"]);
  assert.deepEqual(applyFilters(list, { band: "free" }).map(o => o.id), ["d"]);
});
test("search matches title/seller/tags case-insensitive", () => {
  const list = [O("a", { title: "Gemini Pro", seller: "XiaoBei", tags: ["不限地区"] })];
  assert.equal(applyFilters(list, { q: "xiaobei" }).length, 1);
  assert.equal(applyFilters(list, { q: "不限地区" }).length, 1);
  assert.equal(applyFilters(list, { q: "nope" }).length, 0);
});
test("sort keys", () => {
  const list = [O("a", { price_cny: 30, last_seen: "2026-12-24" }),
                O("b", { price_cny: 10, last_seen: "2026-12-25" }),
                O("c", { price_cny: 20, last_seen: "2026-12-25" })];
  assert.deepEqual(sortOffers(list, "price_asc").map(o => o.id), ["b", "c", "a"]);
  assert.deepEqual(sortOffers(list, "price_desc").map(o => o.id), ["a", "c", "b"]);
  assert.deepEqual(sortOffers(list, "updated").map(o => o.id), ["b", "c", "a"]);
});
test("bandOf boundaries", () => {
  assert.equal(bandOf(0), "free"); assert.equal(bandOf(10), "le10");
  assert.equal(bandOf(50), "le50"); assert.equal(bandOf(100), "le100"); assert.equal(bandOf(101), "gt100");
});
test("sortOffers does not mutate input array", () => {
  const list = [O("a", { price_cny: 30 }), O("b", { price_cny: 10 }), O("c", { price_cny: 20 })];
  const before = list.map(o => o.id);
  sortOffers(list, "price_asc");
  sortOffers(list, "price_desc");
  sortOffers(list, "updated");
  assert.deepEqual(list.map(o => o.id), before);
});
test("unknown sort key falls back to updated", () => {
  const list = [O("a", { price_cny: 30, last_seen: "2026-12-24" }),
                O("b", { price_cny: 10, last_seen: "2026-12-25" }),
                O("c", { price_cny: 20, last_seen: "2026-12-25" })];
  assert.deepEqual(sortOffers(list, "bogus").map(o => o.id), ["b", "c", "a"]);
  assert.deepEqual(sortOffers(list, "bogus").map(o => o.id), sortOffers(list, "updated").map(o => o.id));
});
test("bandOf le100 boundary", () => {
  assert.equal(bandOf(100), "le100");
  assert.equal(bandOf(100.01), "gt100");
  assert.equal(bandOf(99.99), "le100");
});
test("q matches tags but NOT notes", () => {
  const list = [O("a", { tags: ["缺货"], notes: "超过有效期未核验" })];
  assert.equal(applyFilters(list, { q: "缺货" }).length, 1);
  assert.equal(applyFilters(list, { q: "超过有效期未核验" }).length, 0);
});
test("free band only price 0", () => {
  const list = [O("a", { price_cny: 0 }), O("b", { price_cny: 0.01 }), O("c", { price_cny: 10 })];
  assert.deepEqual(applyFilters(list, { band: "free" }).map(o => o.id), ["a"]);
});
