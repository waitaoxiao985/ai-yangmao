// AI 羊毛站前端：纯 vanilla JS（ES module），无框架、无 CDN。
// 页面由 build.py 生成首屏 PAGE_SIZE 条服务端卡片；本模块负责主题、视图、筛选/排序、
// 「查看更多」增量追加（不重绘已有卡片）、已看标记（localStorage）与分类页锁定维度。
import { applyFilters, sortOffers, PAGE_SIZE, applySeenFilter, applyFavFilter } from "./filter.js";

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
void DISCLAIMER;

const K_THEME = "aym_theme";
const K_VIEW = "aym_view";
const K_SEEN = "aym_seen_v1";
const K_HIDE_SEEN = "aym_hide_seen";
const K_FAV = "aym_fav_v1";
const SORT_KEYS = ["updated", "price_asc", "price_desc", "free_first"];
const RISK_VALUES = ["low", "medium", "high"];
const BAND_VALUES = ["free", "le10", "le50", "le100", "gt100"];

const EXT_SVG = '<svg class="ico" viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 13L13 7M8 7h5v5"/></svg>';
const STAR_SVG = '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M10 2.8l2.2 4.5 4.9.7-3.5 3.5.8 4.9L10 14.1l-4.4 2.3.8-4.9-3.5-3.5 4.9-.7L10 2.8z"/></svg>';
const COPY_SVG = '<svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="6.5" y="6.5" width="10" height="10" rx="2"/><path d="M13.5 6.5V4.8a2 2 0 0 0-2-2H4.8a2 2 0 0 0-2 2v6.7a2 2 0 0 0 2 2h1.7"/></svg>';

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#x27;" }[c]));

const lsGet = k => { try { return window.localStorage.getItem(k); } catch { return null; } };
const lsSet = (k, v) => { try { window.localStorage.setItem(k, v); } catch { /* 隐私模式降级内存 */ } };
const lsDel = k => { try { window.localStorage.removeItem(k); } catch { /* ignore */ } };

/* ================= 主题：浅色 / 深色 / 跟随系统 ================= */
const themeMq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

function getThemeMode() {
  const m = lsGet(K_THEME) || "auto";
  return m === "light" || m === "dark" || m === "auto" ? m : "auto";
}

function applyTheme(mode, persist = true) {
  const m = mode === "light" || mode === "dark" || mode === "auto" ? mode : "auto";
  const dark = m === "dark" || (m === "auto" && themeMq ? themeMq.matches : false);
  const root = document.documentElement;
  root.setAttribute("data-theme", dark ? "dark" : "light");
  root.setAttribute("data-theme-mode", m);
  document.querySelectorAll("[data-theme-choice]").forEach(btn => {
    btn.setAttribute("aria-pressed", String(btn.dataset.themeChoice === m));
  });
  if (persist) lsSet(K_THEME, m);
}

if (themeMq && themeMq.addEventListener) {
  themeMq.addEventListener("change", () => { if (getThemeMode() === "auto") applyTheme("auto", false); });
}

/* ================= 卡片模板（与 build.py card_html 逐字符同构） ================= */
const priceText = p => p === 0 ? "免费" : "¥" + Number(p).toFixed(2);
const safeUrl = u => {
  const s = String(u ?? "").trim();
  return /^https?:\/\//i.test(s) ? s : "";
};

function cleanNotes(n) {
  let s = String(n || "").trim();
  s = s.replace(/\s*(?:·\s*)?详情\s*https?:\/\/\S+\s*$/i, "");
  s = s.replace(/\s*https?:\/\/\S+/gi, "").replace(/^[ ·；;]+|[ ·；;]+$/g, "");
  if (s.startsWith("质保最低")) return "质保分档报价详见源站说明";
  return s;
}

function stockCardMeta(o) {
  const kind = o.stock_kind || "";
  const ts = o.stock_checked_at || "";
  const fmtTs = (ts.length >= 16 && ts.includes("-")) ? (ts.slice(5, 10) + " " + ts.slice(11, 16)) : "";
  const titleRaw = [o.stock_source || "", ts].filter(Boolean).join(" · ");
  let cls, main;
  if (kind === "out") {
    cls = "stock-out"; main = o.stock_text || "已下架";
  } else if (!kind) {
    cls = "stock-listed"; main = "库存尚未核验";
  } else if (kind === "exact") {
    const qty = o.stock_qty;
    const low = (typeof qty === "number" && !Number.isNaN(qty)) ? qty <= 10 : false;
    cls = low ? "stock-low" : "stock-exact";
    main = o.stock_text || "源站在售";
  } else if (kind === "level") {
    cls = o.stock_text === "即将售罄" ? "stock-low" : "stock-level";
    main = o.stock_text || "源站在售";
  } else {
    cls = "stock-listed"; main = o.stock_text || "源站在售";
  }
  let sub;
  if (!kind && o.stock_attempt_at) {
    main = "库存暂未核实"; sub = "网络原因下轮重试";
  } else if (!kind && !fmtTs) {
    sub = "每 2 小时巡检";
  } else if (o.stock_unverified) {
    sub = fmtTs ? `上次核验 ${fmtTs}` : "上次核验时间未标";
  } else {
    sub = fmtTs ? `核验 ${fmtTs}` : "每 2 小时巡检";
  }
  return [cls, main, sub, titleRaw];
}

function stockRowHtml(o) {
  const [cls, main, sub, titleRaw] = stockCardMeta(o);
  return `<div class="stock-row ${cls}" title="${esc(titleRaw)}"><span class="stock-main">${esc(main)}</span><span class="stock-sub">${esc(sub)}</span></div>`;
}

function posNum(p) {
  if (p === null || p === undefined || p === "" || typeof p === "boolean") return null;
  const f = Number(p);
  if (!Number.isFinite(f) || f <= 0) return null;
  return Math.round(f * 100) / 100;
}
const money2 = p => "¥" + Number(p).toFixed(2);

function priceFlagHtml(o) {
  const orig = posNum(o.price_cny);
  const lp = posNum(o.live_price);
  const pp = posNum(o.price_prev);
  if (lp !== null && orig !== null && Math.round(Math.abs(lp - orig) * 100) / 100 >= 0.01) {
    const title = `源站当前售价 ${money2(lp)}，列表挂牌 ${money2(orig)}`;
    return `<span class="price-flag price-diff" title="${esc(title)}">现价 ${money2(lp)}</span>`;
  }
  if (lp !== null && pp !== null && lp !== pp) {
    let cls, label, title;
    if (lp < pp) { cls = "price-drop"; label = "源站降价"; title = `源站价 ${money2(pp)} 降至 ${money2(lp)}`; }
    else { cls = "price-rise"; label = "源站涨价"; title = `源站价 ${money2(pp)} 涨至 ${money2(lp)}`; }
    return `<span class="price-flag ${cls}" title="${esc(title)}">${esc(label)}</span>`;
  }
  return "";
}

function card(o, sourceNames = {}) {
  let cls = "card";
  if (o.status === "stale") cls += " stale";
  if (o.status === "archived") cls += " archived";
  const risk = o.risk || "";
  const badges = [
    `<span class="badge line">${esc(LINE_LABELS[o.line] || o.line || "")}</span>`,
    `<span class="badge type">${esc(TYPE_LABELS[o.deal_type] || o.deal_type || "")}</span>`,
    `<span class="badge risk ${esc(risk)}">${esc(RISK_LABELS[risk] || risk)}</span>`,
  ];
  if (o.status === "stale") badges.push('<span class="badge stale">疑似下架</span>');
  if (o.status === "archived") badges.push('<span class="badge archived">已归档</span>');

  const pn = (o.price_note || "") || (o.source === "aiapiprice" ? "最低档价" : "");
  const pnHtml = pn ? ` <span class="price-note">${esc(pn)}</span>` : "";
  const pr = o.price_cny ?? 0;
  const pcls = pr === 0 ? "price free" : "price";
  const rawDur = o.duration || "";
  const dur = (!rawDur || rawDur === "unknown") ? "未注明" : rawDur;
  const metaHtml = [
    ["卖家", o.seller || "—"],
    ["质保", o.warranty || "未注明"],
    ["时长", dur],
    ["交付", o.delivery || "—"],
  ].map(([k, v]) => `<li><span class="mk">${k}</span><span class="mv">${esc(v)}</span></li>`).join("");

  const tagsInner = (o.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join("");
  const tagsHtml = tagsInner ? `<p class="tags">${tagsInner}</p>` : "";
  const delistReason = o.delist_reason || "";
  const delistHtml = delistReason ? `<p class="delist-reason">下架原因：${esc(delistReason)}</p>` : "";
  const notes = cleanNotes(o.notes);
  const notesHtml = notes ? `<p class="notes muted">${esc(notes)}</p>` : "";
  const riskHtml = risk === "high" ? `<p class="risk-note">${esc(HIGH_RISK_NOTE)}</p>` : "";

  const url = safeUrl(o.source_url);
  const src = o.source || "";
  const srcName = Object.prototype.hasOwnProperty.call(sourceNames, src) ? sourceNames[src] : src;
  const titleText = o.title || "";
  const titleHtml = url
    ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(titleText)}</a>`
    : esc(titleText);
  const srcHtml = url
    ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(srcName)}</a>`
    : esc(srcName);
  const cta = url
    ? `<a class="btn-go" href="${esc(url)}" target="_blank" rel="noopener noreferrer">去源站${EXT_SVG}</a>`
    : '<span class="btn-go disabled">暂无链接</span>';
  const bu = safeUrl(o.browse_url);
  const browseHtml = bu ? `<a class="src-browse" href="${esc(bu)}" target="_blank" rel="noopener noreferrer">定位套餐</a>` : "";

  const flagHtml = priceFlagHtml(o);
  const copyBtn = `<button type="button" class="btn-copy" data-copy-btn aria-label="复制商品标题" title="复制商品标题，去源站后粘贴搜索">${COPY_SVG}</button>`;

  return `<article class="${cls}" data-id="${esc(o.id ?? "")}">` +
    `<div class="card-top"><div class="badges">${badges.join("")}</div>` +
    `<div class="top-actions"><span class="badge seen-badge" hidden>已看过</span>` +
    `<button type="button" class="fav-btn" data-fav-btn aria-pressed="false" aria-label="收藏此报价" title="收藏此报价">${STAR_SVG}</button>` +
    `</div></div>` +
    `<h3 class="title">${titleHtml}</h3>` +
    `<div class="price-line"><p class="${pcls}">${esc(priceText(pr))}${pnHtml}</p>${flagHtml}</div>` +
    `${stockRowHtml(o)}${delistHtml}` +
    `<ul class="meta">${metaHtml}</ul>` +
    `${tagsHtml}${notesHtml}${riskHtml}` +
    `<div class="card-foot"><span class="src"><span class="src-name">来源：${srcHtml}</span>${browseHtml}</span>` +
    `<div class="foot-right">${copyBtn}${cta}</div></div></article>`;
}

/* ================= 已看存储 ================= */
function loadSeen() {
  try {
    const raw = lsGet(K_SEEN);
    if (!raw) return {};
    const obj = JSON.parse(raw);
    return (obj && typeof obj === "object" && !Array.isArray(obj)) ? obj : {};
  } catch { return {}; }
}

let seenMap = loadSeen();

function loadFavs() {
  try {
    const raw = lsGet(K_FAV);
    if (!raw) return {};
    const obj = JSON.parse(raw);
    return (obj && typeof obj === "object" && !Array.isArray(obj)) ? obj : {};
  } catch { return {}; }
}

let favMap = loadFavs();
function saveFavs() { lsSet(K_FAV, JSON.stringify(favMap)); }

/* ---------- Toast 与剪贴板 ---------- */
let toastTimer = null;
let toastHideTimer = null;
function showToast(msg) {
  const t = $("toast");
  if (!t) return;
  if (toastTimer) clearTimeout(toastTimer);
  if (toastHideTimer) clearTimeout(toastHideTimer);
  t.textContent = msg;
  t.hidden = false;
  t.classList.add("show");
  toastTimer = setTimeout(() => {
    t.classList.remove("show");
    toastHideTimer = setTimeout(() => { t.hidden = true; }, 200);
  }, 2300);
}

async function copyText(text) {
  if (!text) return false;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* 权限拒绝时走后备方案 */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return Boolean(ok);
  } catch { return false; }
}

function flashCopied(btn) {
  if (!btn) return;
  btn.classList.add("copied");
  setTimeout(() => { btn.classList.remove("copied"); }, 1600);
}

function saveSeen() {
  // 防止无限膨胀：超过 8000 条时按时间戳保留最近 6000 条
  const keys = Object.keys(seenMap);
  if (keys.length > 8000) {
    keys.sort((a, b) => (seenMap[a] || 0) - (seenMap[b] || 0));
    const trimmed = {};
    for (const k of keys.slice(-6000)) trimmed[k] = seenMap[k];
    seenMap = trimmed;
  }
  lsSet(K_SEEN, JSON.stringify(seenMap));
}

function isSeenId(id) {
  return Boolean(id) && Object.prototype.hasOwnProperty.call(seenMap, id);
}

/* ================= 回到顶部（所有页面通用） ================= */
function initBackTop() {
  const btn = $("back-top");
  if (!btn) return;
  const onScroll = () => {
    const show = window.scrollY > 600;
    if (btn.hidden === show) btn.hidden = !show;
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  btn.addEventListener("click", () => {
    const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  });
}

/* ================= 列表交互 ================= */
function initList() {
  const listEl = $("list");
  if (!listEl) return;

  const countEl = $("count");
  const qEl = $("q"), lineEl = $("line"), typeEl = $("type"), riskEl = $("risk"),
    bandEl = $("band"), sortEl = $("sort"), archivedEl = $("archived");
  const hideSeenEl = $("hide-seen"), clearSeenBtn = $("clear-seen"), resetBtn = $("reset-filters");
  const favOnlyEl = $("fav-only"), shareBtn = $("share-view");
  const loadBar = $("load-more-bar"), loadBtn = $("load-more"), loadStatus = $("load-status");

  const lockedLine = document.body.dataset.line || "";
  const lockedType = document.body.dataset.type || "";
  const pagePrefix = document.body.dataset.prefix || "";

  let sourceNames = {};
  try {
    const sn = $("source-names");
    if (sn) sourceNames = JSON.parse(sn.textContent || "{}") || {};
  } catch { sourceNames = {}; }

  let viewMode = lsGet(K_VIEW) === "list" ? "list" : "grid";
  const state = {
    q: "",
    line: lockedLine || (lineEl ? lineEl.value : ""),
    type: lockedType || (typeEl ? typeEl.value : ""),
    risk: riskEl ? riskEl.value : "",
    band: bandEl ? bandEl.value : "",
    verified: false,
    showArchived: archivedEl ? archivedEl.checked : false,
    hideSeen: lsGet(K_HIDE_SEEN) === "1",
    favOnly: false,
  };
  let sortKey = "updated";
  let limit = PAGE_SIZE;
  let offers = [];
  let loaded = false;
  let fetchFailed = false;
  let loading = false;
  let lastLoadAt = Date.now();
  let pendingUrlApply = false;
  let pendingHideSeen = state.hideSeen;

  function applyViewMode() {
    listEl.classList.toggle("view-list", viewMode === "list");
    document.querySelectorAll("[data-view]").forEach(btn => {
      const on = btn.dataset.view === viewMode;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
  }

  function syncCardSeen(el) {
    const on = isSeenId(el.dataset.id);
    el.classList.toggle("is-seen", on);
    const badge = el.querySelector(".seen-badge");
    if (badge) badge.hidden = !on;
  }

  function applySeenToDom(root = listEl) {
    root.querySelectorAll(".card[data-id]").forEach(syncCardSeen);
  }

  function updateStockFreshness() {
    const el = $("stock-freshness");
    if (!el || !offers.length) return;
    let maxTs = "";
    for (const o of offers) {
      const t = o.stock_checked_at || "";
      if (t > maxTs) maxTs = t;
    }
    if (!maxTs) { el.textContent = "库存状态每 2 小时巡检（首轮核验排队中）"; return; }
    const ms = Date.parse(maxTs);
    if (Number.isNaN(ms)) { el.textContent = "库存最近巡检 " + maxTs.slice(5, 16).replace("T", " "); return; }
    const mins = Math.max(0, Math.round((Date.now() - ms) / 60000));
    const rel = mins < 1 ? "刚刚" : mins < 60 ? `${mins} 分钟前` : mins < 48 * 60 ? `${Math.floor(mins / 60)} 小时前` : maxTs.slice(5, 16).replace("T", " ");
    el.textContent = `库存最近巡检 ${rel}`;
  }

  function syncCardFav(el) {
    const btn = el.querySelector(".fav-btn");
    if (!btn) return;
    const on = Object.prototype.hasOwnProperty.call(favMap, el.dataset.id);
    btn.classList.toggle("is-fav", on);
    btn.setAttribute("aria-pressed", String(on));
    btn.title = on ? "取消收藏" : "收藏此报价";
  }

  function applyFavToDom(root = listEl) {
    root.querySelectorAll(".card[data-id]").forEach(syncCardFav);
  }

  function toggleFav(id) {
    if (!id) return;
    const next = Object.assign({}, favMap);
    if (Object.prototype.hasOwnProperty.call(next, id)) delete next[id];
    else next[id] = Date.now();
    favMap = next;
    saveFavs();
    if (state.favOnly) {
      renderSlice();
      return;
    }
    listEl.querySelectorAll(".card[data-id]").forEach(el => {
      if (el.dataset.id === id) syncCardFav(el);
    });
  }

  function updateClearSeenUI() {
    if (!clearSeenBtn) return;
    const n = Object.keys(seenMap).length;
    clearSeenBtn.disabled = n === 0;
    clearSeenBtn.textContent = n > 0 ? `清除已看 (${n})` : "清除已看";
  }

  function getFilteredSorted() {
    const f = {
      q: state.q,
      line: lockedLine || state.line,
      type: lockedType || state.type,
      risk: state.risk,
      band: state.band,
      verified: state.verified,
      showArchived: state.showArchived,
    };
    const filtered = applyFilters(offers, f);
    const sorted = sortOffers(filtered, sortKey);
    return applyFavFilter(applySeenFilter(sorted, seenMap, state.hideSeen), favMap, state.favOnly);
  }

  function isFilterActive() {
    return Boolean(
      state.q || (!lockedLine && state.line) || (!lockedType && state.type) ||
      state.risk || state.band || state.verified || state.showArchived ||
      state.hideSeen || state.favOnly || sortKey !== "updated"
    );
  }

  function syncUrl() {
    try {
      const sp = new URLSearchParams();
      if (state.q.trim()) sp.set("q", state.q.trim());
      if (!lockedLine && state.line) sp.set("line", state.line);
      if (!lockedType && state.type) sp.set("type", state.type);
      if (state.risk) sp.set("risk", state.risk);
      if (state.band) sp.set("band", state.band);
      if (state.verified) sp.set("verified", "1");
      if (sortKey !== "updated") sp.set("sort", sortKey);
      const qs = sp.toString();
      const next = window.location.pathname + (qs ? "?" + qs : "") + window.location.hash;
      window.history.replaceState(null, "", next);
    } catch { /* 某些隐私模式下 replaceState 受限则忽略 */ }
  }

  function readUrlState() {
    const sp = new URLSearchParams(window.location.search);
    const optVals = sel => new Set(sel && sel.options ? Array.from(sel.options).map(o => o.value).filter(Boolean) : []);
    const lineVals = optVals(lineEl), typeVals = optVals(typeEl);
    const qParam = sp.get("q");
    const lineParam = sp.get("line");
    const typeParam = sp.get("type");
    const riskParam = sp.get("risk");
    const bandParam = sp.get("band");
    const sortParam = sp.get("sort");
    // 覆盖式读取：缺省或非法参数重置为默认值，防止脏参数把下拉框变成空白
    state.q = qParam || "";
    state.line = lockedLine || (lineParam && lineVals.has(lineParam) ? lineParam : "");
    state.type = lockedType || (typeParam && typeVals.has(typeParam) ? typeParam : "");
    state.risk = RISK_VALUES.includes(riskParam) ? riskParam : "";
    state.band = BAND_VALUES.includes(bandParam) ? bandParam : "";
    state.verified = sp.get("verified") === "1";
    sortKey = SORT_KEYS.includes(sortParam) ? sortParam : "updated";
    if (qEl) qEl.value = state.q;
    if (lineEl && !lockedLine) lineEl.value = state.line;
    if (typeEl && !lockedType) typeEl.value = state.type;
    if (riskEl) riskEl.value = state.risk;
    if (bandEl) bandEl.value = state.band;
    if (sortEl) sortEl.value = sortKey;
    return Boolean(state.q || (!lockedLine && state.line) || (!lockedType && state.type) ||
                   state.risk || state.band || state.verified || sortKey !== "updated");
  }

  function updateChrome(totalFiltered) {
    const shown = Math.min(limit, totalFiltered);
    if (countEl) {
      if (fetchFailed) {
        const staticCount = listEl.querySelectorAll(".card").length;
        countEl.textContent = `数据加载失败，当前保留静态首屏 ${staticCount} 条（在线筛选暂不可用）`;
      } else if (totalFiltered === 0) {
        countEl.textContent = "共 0 条符合条件的报价";
      } else {
        countEl.textContent = `共 ${totalFiltered} 条，显示 ${shown} 条`;
      }
    }
    if (loadBar) {
      const showBar = !fetchFailed && totalFiltered > 0 && (totalFiltered > PAGE_SIZE || shown > 0);
      loadBar.hidden = !showBar;
    }
    const hasMore = !fetchFailed && totalFiltered > shown;
    if (loadBtn) {
      loadBtn.hidden = !hasMore;
      loadBtn.disabled = !hasMore;
      loadBtn.textContent = `查看更多（每次 ${PAGE_SIZE} 条）`;
    }
    if (loadStatus) {
      loadStatus.textContent = hasMore
        ? `已显示 ${shown} / ${totalFiltered} 条`
        : `已全部加载（共 ${totalFiltered} 条）`;
    }
    if (resetBtn) resetBtn.hidden = !isFilterActive();

    document.querySelectorAll("[data-sort]").forEach(btn => {
      const on = btn.dataset.sort === sortKey;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    if (sortEl) sortEl.value = sortKey;

    document.querySelectorAll("[data-quick-band]").forEach(btn => {
      const on = Boolean(state.band) && btn.dataset.quickBand === state.band;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    document.querySelectorAll("[data-quick-verified]").forEach(btn => {
      btn.classList.toggle("active", state.verified);
      btn.setAttribute("aria-pressed", String(state.verified));
    });
    document.querySelectorAll("[data-line-chip]").forEach(btn => {
      const on = (btn.dataset.lineChip || "") === (state.line || "");
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    if (lineEl && !lockedLine) lineEl.value = state.line || "";
    if (typeEl && !lockedType) typeEl.value = state.type || "";
    if (riskEl) riskEl.value = state.risk || "";
    if (bandEl) bandEl.value = state.band || "";
  }

  function emptyHtml() {
    return '<div class="empty-state"><p class="empty">没有找到符合条件的报价，试试放宽筛选条件。</p>' +
      '<button type="button" class="btn-ghost" data-action="reset-filters">清空筛选条件</button></div>';
  }

  // 筛选/排序变化：整段替换为前 limit 条（默认 30 条）
  function renderFull(updateUrl = true) {
    if (fetchFailed) return;
    limit = PAGE_SIZE;
    renderSlice();
    if (updateUrl) syncUrl();
  }

  // 保持当前 limit 渲染（用于隐藏已看、清除已看、跨标签页同步）
  function renderSlice() {
    if (fetchFailed) return;
    const filtered = getFilteredSorted();
    const slice = filtered.slice(0, limit);
    listEl.innerHTML = slice.length ? slice.map(o => card(o, sourceNames)).join("") : emptyHtml();
    applySeenToDom();
    applyFavToDom();
    updateClearSeenUI();
    updateChrome(filtered.length);
  }

  // 「查看更多」：只 append 增量 DOM，绝不触碰已展示卡片
  function loadMore() {
    if (fetchFailed || !loaded) return;
    const filtered = getFilteredSorted();
    const prevLimit = limit;
    const nextLimit = limit + PAGE_SIZE;
    const fresh = filtered.slice(prevLimit, nextLimit);
    if (!fresh.length) {
      updateChrome(filtered.length);
      return;
    }
    listEl.insertAdjacentHTML("beforeend", fresh.map(o => card(o, sourceNames)).join(""));
    limit = nextLimit;
    applySeenToDom();
    updateChrome(filtered.length);
  }

  function markSeen(id) {
    if (!id) return;
    seenMap = Object.assign({}, seenMap, { [id]: Date.now() });
    saveSeen();
    if (state.hideSeen) {
      renderSlice();
      return;
    }
    listEl.querySelectorAll(".card[data-id]").forEach(el => {
      if (el.dataset.id === id) syncCardSeen(el);
    });
    updateClearSeenUI();
  }

  function resetFilters() {
    state.q = ""; if (qEl) qEl.value = "";
    state.line = lockedLine || ""; if (lineEl) lineEl.value = state.line;
    state.type = lockedType || ""; if (typeEl) typeEl.value = state.type;
    state.risk = ""; if (riskEl) riskEl.value = "";
    state.band = ""; if (bandEl) bandEl.value = "";
    state.verified = false;
    state.showArchived = false; if (archivedEl) archivedEl.checked = false;
    state.hideSeen = false;
    if (hideSeenEl) hideSeenEl.checked = false;
    state.favOnly = false;
    if (favOnlyEl) favOnlyEl.checked = false;
    lsSet(K_HIDE_SEEN, "0");
    sortKey = "updated";
    if (sortEl) sortEl.value = "updated";
    if (fetchFailed) {
      updateChrome(0);
      if (resetBtn) resetBtn.hidden = true;
      return;
    }
    renderFull();
  }

  /* ---------- 事件绑定 ---------- */
  if (qEl) qEl.addEventListener("input", () => { state.q = qEl.value; renderFull(); });
  if (lineEl) lineEl.addEventListener("change", () => { state.line = lineEl.value; renderFull(); });
  if (typeEl) typeEl.addEventListener("change", () => { state.type = typeEl.value; renderFull(); });
  if (riskEl) riskEl.addEventListener("change", () => { state.risk = riskEl.value; renderFull(); });
  if (bandEl) bandEl.addEventListener("change", () => { state.band = bandEl.value; renderFull(); });
  if (sortEl) sortEl.addEventListener("change", () => {
    sortKey = SORT_KEYS.includes(sortEl.value) ? sortEl.value : "updated";
    renderFull();
  });
  if (archivedEl) archivedEl.addEventListener("change", () => { state.showArchived = archivedEl.checked; renderFull(); });
  if (hideSeenEl) {
    hideSeenEl.checked = state.hideSeen;
    hideSeenEl.addEventListener("change", () => {
      state.hideSeen = hideSeenEl.checked;
      lsSet(K_HIDE_SEEN, state.hideSeen ? "1" : "0");
      renderFull();
    });
  }
  if (favOnlyEl) {
    favOnlyEl.checked = false;
    favOnlyEl.addEventListener("change", () => {
      state.favOnly = favOnlyEl.checked;
      renderFull();
    });
  }
  if (shareBtn) {
    shareBtn.addEventListener("click", async () => {
      syncUrl();
      const ok = await copyText(window.location.href);
      flashCopied(shareBtn);
      showToast(ok ? "已复制筛选链接，朋友打开即可看到相同的筛选结果" : "复制失败，请直接复制浏览器地址栏链接");
    });
  }
  document.addEventListener("keydown", ev => {
    const t = ev.target;
    const tag = t && t.tagName ? String(t.tagName).toUpperCase() : "";
    const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(t && t.isContentEditable);
    if (ev.key === "/" && !typing && !ev.ctrlKey && !ev.metaKey && !ev.altKey && qEl) {
      ev.preventDefault();
      qEl.focus();
      if (typeof qEl.select === "function") qEl.select();
    } else if (ev.key === "Escape" && qEl && ev.target === qEl && qEl.value) {
      qEl.value = "";
      state.q = "";
      renderFull();
    }
  });

  if (clearSeenBtn) {
    clearSeenBtn.addEventListener("click", () => {
      seenMap = {};
      lsDel(K_SEEN);
      saveSeen();
      applySeenToDom();
      updateClearSeenUI();
      if (state.hideSeen) renderSlice();
    });
  }
  if (loadBtn) loadBtn.addEventListener("click", loadMore);
  if (resetBtn) resetBtn.addEventListener("click", resetFilters);

  // 卡片内按钮优先处理（收藏星 / 复制标题），其余源站链接点击标记为已看
  listEl.addEventListener("click", ev => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
    const favBtn = target.closest("[data-fav-btn]");
    if (favBtn && listEl.contains(favBtn)) {
      ev.preventDefault();
      const cardEl = favBtn.closest(".card[data-id]");
      if (cardEl) toggleFav(cardEl.dataset.id);
      return;
    }
    const copyBtn = target.closest("[data-copy-btn]");
    if (copyBtn && listEl.contains(copyBtn)) {
      ev.preventDefault();
      const cardEl = copyBtn.closest(".card[data-id]");
      const titleEl = cardEl ? cardEl.querySelector(".title") : null;
      const text = titleEl ? titleEl.textContent.trim() : "";
      copyText(text).then(ok => {
        if (ok) flashCopied(copyBtn);
        showToast(ok ? `已复制「${text.length > 22 ? text.slice(0, 22) + "…" : text}」，去源站粘贴搜索即可` : "复制失败，请手动选中标题复制");
      });
      return;
    }
    const a = target.closest("a");
    if (!a) return;
    const cardEl = a.closest(".card[data-id]");
    if (cardEl && listEl.contains(cardEl)) markSeen(cardEl.dataset.id);
  });

  // 排序胶囊、视图切换、快捷磁贴、产品线胶囊、主题切换的全局点击委托
  document.addEventListener("click", ev => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;

    const themeBtn = target.closest("[data-theme-choice]");
    if (themeBtn) { applyTheme(themeBtn.dataset.themeChoice); return; }

    const sortBtn = target.closest("[data-sort]");
    if (sortBtn) {
      const k = sortBtn.dataset.sort;
      sortKey = SORT_KEYS.includes(k) ? k : "updated";
      renderFull();
      return;
    }
    const viewBtn = target.closest("[data-view]");
    if (viewBtn) {
      viewMode = viewBtn.dataset.view === "list" ? "list" : "grid";
      lsSet(K_VIEW, viewMode);
      applyViewMode();
      return;
    }
    const bandTile = target.closest("[data-quick-band]");
    if (bandTile) {
      const v = bandTile.dataset.quickBand || "";
      state.band = state.band === v ? "" : v;
      if (bandEl) bandEl.value = state.band;
      renderFull();
      return;
    }
    const verTile = target.closest("[data-quick-verified]");
    if (verTile) { state.verified = !state.verified; renderFull(); return; }

    const chipBtn = target.closest("button[data-line-chip]");
    if (chipBtn) {
      const v = chipBtn.dataset.lineChip || "";
      state.line = !v ? "" : (state.line === v ? "" : v);
      if (lineEl) lineEl.value = state.line;
      renderFull();
      return;
    }
    const actBtn = target.closest('[data-action="reset-filters"]');
    if (actBtn) resetFilters();
  });

  // 非列表页的点击（主题按钮）兜底
  if (!listEl) return;

  // 多标签页同步 & 浏览器后退 bfcache 恢复
  window.addEventListener("storage", ev => {
    if (ev.key === K_SEEN) {
      seenMap = loadSeen();
      if (state.hideSeen) renderSlice();
      else { applySeenToDom(); updateClearSeenUI(); }
    } else if (ev.key === K_FAV) {
      favMap = loadFavs();
      if (state.favOnly) renderSlice();
      else applyFavToDom();
    } else if (ev.key === K_HIDE_SEEN) {
      state.hideSeen = lsGet(K_HIDE_SEEN) === "1";
      if (hideSeenEl) hideSeenEl.checked = state.hideSeen;
      if (loaded && !fetchFailed) renderFull(false);
    } else if (ev.key === K_VIEW) {
      viewMode = lsGet(K_VIEW) === "list" ? "list" : "grid";
      applyViewMode();
    }
  });
  window.addEventListener("pageshow", ev => {
    if (ev.persisted) {
      seenMap = loadSeen();
      favMap = loadFavs();
      updateStockFreshness();
      const stalePage = Date.now() - lastLoadAt > 30 * 60 * 1000;
      if (stalePage && loaded && !fetchFailed) {
        load();
      } else if (state.hideSeen && loaded) {
        renderSlice();
      } else {
        applySeenToDom(); applyFavToDom(); updateClearSeenUI();
      }
    }
  });
  window.addEventListener("popstate", () => {
    readUrlState();
    if (loaded && !fetchFailed) renderFull(false);  // 回退历史时不改写 URL
  });

  /* ---------- 初始同步：不重绘服务端首屏（除非 URL 自带筛选参数） ---------- */
  applyViewMode();
  applySeenToDom();
  applyFavToDom();
  updateClearSeenUI();
  pendingUrlApply = readUrlState();

  // 不在 fetch 前删除静态卡片：若网络失败则完整保留静态首屏；加载成功后再按 hideSeen 过滤渲染

  async function load() {
    if (loading) return;
    loading = true;
    // 分类页使用 data-prefix="../"，避免请求 /c/data/offers.json 产生 404
    const url = pagePrefix + "data/offers.json";
    try {
      const r = await fetch(url, { cache: "no-cache" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      if (!Array.isArray(data)) throw new Error("bad payload");
      offers = data;
      loaded = true;
      lastLoadAt = Date.now();
      updateStockFreshness();
      if (pendingUrlApply || pendingHideSeen) {
        pendingUrlApply = false;
        pendingHideSeen = false;
        renderFull(false);
        return;
      }
      const filtered = getFilteredSorted();
      const slice = filtered.slice(0, limit);
      const domCards = Array.from(listEl.querySelectorAll(".card"));
      const domIds = domCards.map(el => el.dataset.id);
      // 不仅 id 顺序一致，卡片内容（库存/现价/收藏星/角标）也完全一致时才跳过重绘，避免数据更新不刷新
      const sameAsServer = !state.hideSeen && domIds.length === slice.length &&
        slice.every((o, i) => String(o.id) === domIds[i] && card(o, sourceNames) === domCards[i].outerHTML);
      if (sameAsServer) {
        // 服务端首屏与当前状态完全一致：只补已看/收藏标记和计数，不重写 DOM（零闪屏）
        applySeenToDom();
        applyFavToDom();
        updateClearSeenUI();
        updateChrome(filtered.length);
      } else {
        renderFull();
      }
    } catch {
      fetchFailed = true;
      updateChrome(0);
    } finally {
      loading = false;
    }
  }

  load();
}

function init() {
  applyTheme(getThemeMode(), false);
  // 全局（含非列表页）同步主题跨标签页与后退 bfcache 恢复
  window.addEventListener("storage", ev => {
    if (ev.key === K_THEME) applyTheme(getThemeMode(), false);
  });
  window.addEventListener("pageshow", ev => {
    if (ev.persisted) applyTheme(getThemeMode(), false);
  });
  // 非列表页主题按钮（列表页已在 document 委托中处理，这里不重复绑定）
  if (!$("list")) {
    document.addEventListener("click", ev => {
      const target = ev.target instanceof Element ? ev.target : null;
      const btn = target ? target.closest("[data-theme-choice]") : null;
      if (btn) applyTheme(btn.dataset.themeChoice);
    });
  }
  initBackTop();
  initList();
}

init();
