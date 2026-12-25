export const bandOf = p => p === 0 ? "free" : p <= 10 ? "le10" : p <= 50 ? "le50" : "gt50";
export function applyFilters(offers, f) {
  const q = (f.q || "").trim().toLowerCase();
  return offers.filter(o => {
    if (o.status === "archived" && !f.showArchived) return false;
    if (f.line && o.line !== f.line) return false;
    if (f.type && o.deal_type !== f.type) return false;
    if (f.risk && o.risk !== f.risk) return false;
    if (f.band && bandOf(o.price_cny) !== f.band) return false;
    if (q) { const hay = (o.title + " " + (o.seller || "") + " " + (o.tags || []).join(" ")).toLowerCase();
      if (!hay.includes(q)) return false; }
    return true; });
}
export const sortOffers = (list, key) => [...list].sort((a, b) =>
  key === "price_asc" ? a.price_cny - b.price_cny :
  key === "price_desc" ? b.price_cny - a.price_cny :
  (b.last_seen || "").localeCompare(a.last_seen || ""));
