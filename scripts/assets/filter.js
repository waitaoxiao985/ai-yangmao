export const PAGE_SIZE = 30;

export function bandOf(p) {
  if (p === 0) return "free";
  if (p <= 10) return "le10";
  if (p <= 50) return "le50";
  if (p <= 100) return "le100";
  return "gt100";
}

const DEAL_SEARCH_WORDS = {
  official_trial: "官方免费试用 试用 免费",
  official_discount: "官方优惠 折扣 教育优惠 地区价",
  recharge: "直充 官方充值",
  card_key: "卡密 兑换码 激活码",
  finished_account: "成品号 成品账号 独享",
  shared_account: "合租 拼车 车位",
  mirror_relay: "镜像 relay 中转",
  promo_code: "促销码 优惠码",
};

const LINE_SEARCH_WORDS = {
  gemini: "gemini",
  chatgpt: "chatgpt",
  claude: "claude",
  antigravity: "antigravity 反重力",
  cursor: "cursor",
  grok: "grok",
  midjourney: "midjourney 绘画",
  api_relay: "api relay 中转",
  other: "其他",
};

export function applyFilters(offers, f = {}) {
  const q = (f.q || "").trim().toLowerCase();
  return offers.filter(o => {
    if (!f.showArchived && o.status === "archived") return false;
    if (f.verified && !(Array.isArray(o.tags) && o.tags.includes("现货已核"))) return false;
    if (f.line && o.line !== f.line) return false;
    if (f.type && o.deal_type !== f.type) return false;
    if (f.risk && o.risk !== f.risk) return false;
    if (f.band && bandOf(o.price_cny) !== f.band) return false;
    if (q) {
      const hay = (o.title + " " + (o.seller || "") + " " + (o.tags || []).join(" ") +
        " " + (DEAL_SEARCH_WORDS[o.deal_type] || "") + " " + (LINE_SEARCH_WORDS[o.line] || "")).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

export function sortOffers(list, key = "updated") {
  const l = [...list];
  if (key === "price_asc") l.sort((a, b) => a.price_cny - b.price_cny);
  else if (key === "price_desc") l.sort((a, b) => b.price_cny - a.price_cny);
  else if (key === "free_first") {
    l.sort((a, b) => {
      const fa = a.price_cny === 0 ? 0 : 1, fb = b.price_cny === 0 ? 0 : 1;
      return fa - fb || a.price_cny - b.price_cny || (b.last_seen || "").localeCompare(a.last_seen || "");
    });
  } else l.sort((a, b) => (b.last_seen || "").localeCompare(a.last_seen || "") || a.price_cny - b.price_cny);
  return l;
}

export function paginate(list, limit = PAGE_SIZE) {
  const n = Number.isFinite(limit) ? Math.max(0, Math.floor(limit)) : 0;
  const items = list.slice(0, n);
  return { items, total: list.length, shown: items.length, hasMore: list.length > items.length };
}

function hasKey(setLike, id) {
  if (!setLike) return false;
  if (typeof setLike.has === "function") return setLike.has(id);
  if (Array.isArray(setLike)) return setLike.includes(id);
  return Object.prototype.hasOwnProperty.call(setLike, id);
}

export function applySeenFilter(list, seen, hideSeen) {
  if (!hideSeen) return list;
  return list.filter(o => !hasKey(seen, o.id));
}

export function applyFavFilter(list, favs, favOnly) {
  if (!favOnly) return list;
  return list.filter(o => hasKey(favs, o.id));
}
