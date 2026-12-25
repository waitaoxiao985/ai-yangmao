// AI 羊毛站前端：纯 vanilla JS（ES module），无框架、无 CDN。
// 页面由 build.py 生成（含服务端卡片）；本模块负责客户端筛选/排序/归档开关。
import { applyFilters, sortOffers } from "./filter.js";

// 徽章标签与 scripts/store.py 逐字一致
const LINE_LABELS = { gemini: "Gemini", chatgpt: "ChatGPT", claude: "Claude",
  antigravity: "Antigravity", cursor: "Cursor", grok: "Grok",
  midjourney: "Midjourney", api_relay: "API relay", other: "其他" };
const TYPE_LABELS = { official_trial: "官方免费试用", official_discount: "官方优惠/教育/地区价",
  recharge: "直充", card_key: "卡密", finished_account: "成品号",
  shared_account: "合租", mirror_relay: "镜像 relay", promo_code: "促销码" };
const RISK_LABELS = { low: "低风险·官方渠道", medium: "中风险·依赖商家质保", high: "高风险·封号/售后/ToS" };
const HIGH_RISK_NOTE = "成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。";
// 逐字镜像 store.DISCLAIMER（服务端页脚为渲染权威；此处为跨文件逐字漂移守卫，由测试断言，勿重复渲染页脚）
const DISCLAIMER = "本站仅聚合公开报价信息并跳转源站交易；不销售、不收款、不代发账号；与 Google/OpenAI/Anthropic 等官方无关联；价格以源站实时为准；请自行判断风险。";

// 与 build.py 的 html.escape 同口径（& < > " '）
const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#x27;" }[c]));

const $ = id => document.getElementById(id);
const state = { q: "", line: "", type: "", risk: "", band: "", showArchived: false };
let sortKey = "updated";
let offers = [];
let countEl = null;
let fetchFailed = false;

const priceText = p => p === 0 ? "免费" : "¥" + Number(p).toFixed(2);

// 仅允许 http/https 源站链接，拒绝 javascript: 等危险 scheme
const safeUrl = u => {
  const s = String(u ?? "").trim();
  return /^https?:\/\//i.test(s) ? s : "";
};

function card(o) {
  const badges = [
    `<span class="badge line">${esc(LINE_LABELS[o.line] || o.line)}</span>`,
    `<span class="badge type">${esc(TYPE_LABELS[o.deal_type] || o.deal_type)}</span>`,
    `<span class="badge risk ${esc(o.risk)}">${esc(RISK_LABELS[o.risk] || o.risk)}</span>`,
  ];
  if (o.status === "stale") badges.push('<span class="badge stale">疑似下架</span>');
  if (o.status === "archived") badges.push('<span class="badge archived">已归档</span>');
  const meta = [["时长", o.duration], ["交付", o.delivery], ["卖家", o.seller], ["质保", o.warranty]]
    .filter(([, v]) => v).map(([k, v]) => `<li>${k}：${esc(v)}</li>`).join("");
  const tags = (o.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join("");
  const notesHtml = o.notes ? `<p class="notes muted">${esc(o.notes)}</p>` : "";
  const url = esc(safeUrl(o.source_url));
  const titleHtml = url
    ? `<a href="${url}" target="_blank" rel="noopener noreferrer">${esc(o.title)}</a>`
    : esc(o.title);
  const sourceHtml = url
    ? `<a href="${url}" target="_blank" rel="noopener noreferrer">源站：${esc(o.source)} ↗</a>`
    : `<span class="source-plain">源站：${esc(o.source)}</span>`;
  return `<article class="card ${esc(o.status)}">
  <div class="badges">${badges.join("")}</div>
  <h3 class="card-title">${titleHtml}</h3>
  <p class="price${o.price_cny === 0 ? " free" : ""}">${priceText(o.price_cny)}${o.price_note ? ` <span class="price-note">${esc(o.price_note)}</span>` : ""}</p>
  ${meta ? `<ul class="meta">${meta}</ul>` : ""}
  ${tags ? `<p class="tags">${tags}</p>` : ""}
  ${o.risk === "high" ? `<p class="risk-note">${esc(HIGH_RISK_NOTE)}</p>` : ""}${notesHtml}
  <p class="card-foot">${sourceHtml}<span class="updated">更新：${esc(o.last_seen || "")}</span></p>
</article>`;
}

function render() {
  // 数据加载失败时不重绘：保留服务端静态卡片，仅提示计数
  if (fetchFailed) return;
  const listEl = $("list");
  if (!listEl) return;
  const shown = sortOffers(applyFilters(offers, state), sortKey);
  if (countEl) countEl.textContent = `共 ${shown.length} 条`;
  listEl.innerHTML = shown.length
    ? shown.map(card).join("")
    : '<p class="empty">暂无符合条件的报价</p>';
}

async function load() {
  // 首选相对页面 URL（接口口径）；分类页 c/*.html 回退到相对 assets/ 的站点根数据。
  const urls = ["data/offers.json", new URL("../data/offers.json", import.meta.url).href];
  for (const u of urls) {
    try {
      const r = await fetch(u);
      if (!r.ok) continue;
      offers = await r.json();
      render();
      return;
    } catch { /* 尝试下一候选 */ }
  }
  // 加载失败时保留服务端渲染的静态卡片
  fetchFailed = true;
  if (countEl) countEl.textContent = "数据加载失败，当前显示静态内容（筛选暂不可用）";
}

function init() {
  state.line = document.body.dataset.line || "";
  state.type = document.body.dataset.type || "";
  const q = $("q"), line = $("line"), type = $("type"), risk = $("risk"),
    band = $("band"), sort = $("sort"), archived = $("archived");
  if (line) line.value = state.line;
  if (type) type.value = state.type;
  if (sort) sortKey = sort.value || "updated";
  // 筛选条容器加 .filters（sticky 样式挂在该类上）
  if (q && q.parentElement) q.parentElement.classList.add("filters");
  countEl = $("count");
  if (!countEl) {
    const listEl = $("list");
    if (listEl && listEl.parentNode) {
      countEl = document.createElement("p");
      countEl.id = "count";
      countEl.className = "count";
      listEl.parentNode.insertBefore(countEl, listEl);
    }
  }
  if (q) q.addEventListener("input", () => { state.q = q.value; render(); });
  if (line) line.addEventListener("change", () => { state.line = line.value; render(); });
  if (type) type.addEventListener("change", () => { state.type = type.value; render(); });
  if (risk) risk.addEventListener("change", () => { state.risk = risk.value; render(); });
  if (band) band.addEventListener("change", () => { state.band = band.value; render(); });
  if (sort) sort.addEventListener("change", () => { sortKey = sort.value; render(); });
  if (archived) archived.addEventListener("change", () => { state.showArchived = archived.checked; render(); });
  load();
}

init();
