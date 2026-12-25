export function bandOf(p) {
  if (p === 0) return "free";
  if (p <= 10) return "le10";
  if (p <= 50) return "le50";
  if (p <= 100) return "le100";
  return "gt100";
}
export function applyFilters(offers, f = {}) {
  const q = (f.q || "").trim().toLowerCase();
  return offers.filter(o => {
    if (!f.showArchived && o.status === "archived") return false;
    if (f.line && o.line !== f.line) return false;
    if (f.type && o.deal_type !== f.type) return false;
    if (f.risk && o.risk !== f.risk) return false;
    if (f.band && bandOf(o.price_cny) !== f.band) return false;
    if (q) {
      const hay = (o.title + " " + (o.seller || "") + " " + (o.tags || []).join(" ")).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}
export function sortOffers(list, key = "updated") {
  const l = [...list];
  if (key === "price_asc") l.sort((a, b) => a.price_cny - b.price_cny);
  else if (key === "price_desc") l.sort((a, b) => b.price_cny - a.price_cny);
  else l.sort((a, b) => (b.last_seen || "").localeCompare(a.last_seen || "") || a.price_cny - b.price_cny);
  return l;
}
