import test from "node:test";
import assert from "node:assert/strict";
import { applyFilters, sortOffers, bandOf, PAGE_SIZE, paginate, applySeenFilter, applyFavFilter } from "../scripts/assets/filter.js";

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
test("PAGE_SIZE is 30", () => {
  assert.equal(PAGE_SIZE, 30);
});
test("paginate returns first N slice plus pagination metadata without mutating input", () => {
  const list = Array.from({ length: 75 }, (_, i) => O("p" + i));
  const before = list.map(o => o.id);
  const p1 = paginate(list, 30);
  assert.equal(p1.items.length, 30);
  assert.equal(p1.total, 75);
  assert.equal(p1.shown, 30);
  assert.equal(p1.hasMore, true);
  assert.equal(p1.items[0].id, "p0");
  assert.equal(p1.items[29].id, "p29");
  const p2 = paginate(list, 60);
  assert.equal(p2.shown, 60);
  assert.equal(p2.items[59].id, "p59");
  assert.equal(p2.hasMore, true);
  const p3 = paginate(list, 90);
  assert.equal(p3.items.length, 75);
  assert.equal(p3.shown, 75);
  assert.equal(p3.hasMore, false);
  const p0 = paginate(list, 0);
  assert.equal(p0.items.length, 0);
  assert.equal(p0.shown, 0);
  assert.equal(p0.hasMore, true);
  const pe = paginate([], 30);
  assert.deepEqual([pe.items.length, pe.total, pe.shown, pe.hasMore], [0, 0, 0, false]);
  assert.deepEqual(list.map(o => o.id), before);
});
test("verified filter matches only 现货已核 tag and combines with other filters", () => {
  const list = [
    O("a", { tags: ["现货已核"], price_cny: 8 }),
    O("b", { tags: ["现货"], price_cny: 8 }),
    O("c", { tags: ["现货已核"], price_cny: 30 }),
    O("d", {}),
  ];
  assert.deepEqual(applyFilters(list, { verified: true }).map(o => o.id), ["a", "c"]);
  assert.deepEqual(applyFilters(list, { verified: true, band: "le10" }).map(o => o.id), ["a"]);
  assert.equal(applyFilters(list, { verified: false }).length, 4);
  assert.equal(applyFilters(list, {}).length, 4);
});
test("sortOffers free_first puts price 0 first then ascending price then newest", () => {
  // free_first 规则：0 元免费排最前（同价按最近复核 last_seen 降序），付费项按价格升序、同价按最近复核降序
  const list = [
    O("a", { price_cny: 10, last_seen: "2026-12-25" }),
    O("b", { price_cny: 0, last_seen: "2026-12-20" }),
    O("c", { price_cny: 0.05, last_seen: "2026-12-25" }),
    O("d", { price_cny: 0, last_seen: "2026-12-24" }),
    O("e", { price_cny: 5, last_seen: "2026-12-23" }),
  ];
  assert.deepEqual(sortOffers(list, "free_first").map(o => o.id), ["d", "b", "c", "e", "a"]);
  assert.deepEqual(list.map(o => o.id), ["a", "b", "c", "d", "e"]);
});
test("applySeenFilter keeps original order when not hiding and filters seen only when hiding", () => {
  const list = [O("a"), O("b"), O("c"), O("d")];
  assert.deepEqual(applySeenFilter(list, new Set(["b", "d"]), false).map(o => o.id), ["a", "b", "c", "d"]);
  assert.deepEqual(applySeenFilter(list, new Set(["b", "d"]), true).map(o => o.id), ["a", "c"]);
  assert.deepEqual(applySeenFilter(list, ["b"], true).map(o => o.id), ["a", "c", "d"]);
  assert.deepEqual(applySeenFilter(list, { b: 123 }, true).map(o => o.id), ["a", "c", "d"]);
  assert.deepEqual(applySeenFilter(list, null, true).map(o => o.id), ["a", "b", "c", "d"]);
});
test("applyFavFilter keeps original order and only filters when favOnly is true", () => {
  const list = [O("a"), O("b"), O("c"), O("d")];
  assert.deepEqual(applyFavFilter(list, { b: 1, d: 1 }, false).map(o => o.id), ["a", "b", "c", "d"]);
  assert.deepEqual(applyFavFilter(list, { b: 1, d: 1 }, true).map(o => o.id), ["b", "d"]);
  assert.deepEqual(applyFavFilter(list, new Set(["c"]), true).map(o => o.id), ["c"]);
  assert.deepEqual(applyFavFilter(list, ["a", "d"], true).map(o => o.id), ["a", "d"]);
  assert.deepEqual(applyFavFilter(list, {}, true), []);
  assert.deepEqual(applyFavFilter(list, null, true), []);
});
test("q search also matches Chinese deal_type words and product line labels without matching notes", () => {
  const list = [
    O("a", { deal_type: "card_key", title: "ABC", line: "chatgpt", notes: "隐藏备注词xyz" }),
    O("b", { deal_type: "recharge", title: "DEF", line: "gemini", tags: [] }),
    O("c", { deal_type: "shared_account", title: "GHI", line: "claude" }),
    O("d", { deal_type: "mirror_relay", title: "JKL", line: "cursor" }),
  ];
  assert.deepEqual(applyFilters(list, { q: "卡密" }).map(o => o.id), ["a"]);
  assert.deepEqual(applyFilters(list, { q: "直充" }).map(o => o.id), ["b"]);
  assert.deepEqual(applyFilters(list, { q: "合租" }).map(o => o.id), ["c"]);
  assert.deepEqual(applyFilters(list, { q: "镜像" }).map(o => o.id), ["d"]);
  assert.deepEqual(applyFilters(list, { q: "gemini" }).map(o => o.id), ["b"]);  // 产品线标签可搜
  assert.equal(applyFilters(list, { q: "隐藏备注词xyz" }).length, 0);  // 仍不匹配 notes（契约不变）
});
