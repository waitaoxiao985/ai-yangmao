// AI 羊毛站前端：纯 vanilla JS（ES module），无框架、无 CDN。
// 页面由 build.py 生成首屏 PAGE_SIZE 条服务端卡片；本模块负责主题、视图、筛选/排序、
// 「查看更多」增量追加（不重绘已有卡片）、已看标记（localStorage）与分类页锁定维度。
import { applyFilters, sortOffers, PAGE_SIZE, applySeenFilter } from "./filter.js";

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
const SORT_KEYS = ["updated", "price_asc", "price_desc", "free_first"];

const EXT_SVG = '<svg class="ico" viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 13L13 7M8 7h5v5"/></svg>';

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

  const pn = o.price_note || "";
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

  return `<article class="${cls}" data-id="${esc(o.id ?? "")}">` +
    `<div class="card-top"><div class="badges">${badges.join("")}</div><span class="badge seen-badge" hidden>已看过</span></div>` +
    `<h3 class="title">${titleHtml}</h3>` +
    `<p class="${pcls}">${esc(priceText(pr))}${pnHtml}</p>` +
    `${stockRowHtml(o)}${delistHtml}` +
    `<ul class="meta">${metaHtml}</ul>` +
    `${tagsHtml}${notesHtml}${riskHtml}` +
    `<div class="card-foot"><span class="src">来源：${srcHtml}</span>` +
    `<div class="foot-right"><span class="updated muted">${esc(o.last_seen || "")} 更新</span>${cta}</div></div></article>`;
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
  };
  let sortKey = "updated";
  let limit = PAGE_SIZE;
  let offers = [];
  let loaded = false;
  let fetchFailed = false;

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
    return applySeenFilter(sorted, seenMap, state.hideSeen);
  }

  function isFilterActive() {
    return Boolean(
      state.q || (!lockedLine && state.line) || (!lockedType && state.type) ||
      state.risk || state.band || state.verified || state.showArchived ||
      state.hideSeen || sortKey !== "updated"
    );
  }

  function updateChrome(totalFiltered) {
    const shown = Math.min(limit, totalFiltered);
    if (countEl) {
      if (fetchFailed) {
        countEl.textContent = "数据加载失败，当前显示静态首屏（在线筛选暂不可用）";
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
  function renderFull() {
    if (fetchFailed) return;
    limit = PAGE_SIZE;
    renderSlice();
  }

  // 保持当前 limit 渲染（用于隐藏已看、清除已看、跨标签页同步）
  function renderSlice() {
    if (fetchFailed) return;
    const filtered = getFilteredSorted();
    const slice = filtered.slice(0, limit);
    listEl.innerHTML = slice.length ? slice.map(o => card(o, sourceNames)).join("") : emptyHtml();
    applySeenToDom();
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
    lsSet(K_HIDE_SEEN, "0");
    sortKey = "updated";
    if (sortEl) sortEl.value = "updated";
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

  // 点过的卡片：事件委托拦截卡内任何链接点击，立即在本地标记
  listEl.addEventListener("click", ev => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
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
    } else if (ev.key === K_THEME) {
      applyTheme(getThemeMode(), false);
    } else if (ev.key === K_VIEW) {
      viewMode = lsGet(K_VIEW) === "list" ? "list" : "grid";
      applyViewMode();
    }
  });
  window.addEventListener("pageshow", ev => {
    if (ev.persisted) {
      seenMap = loadSeen();
      if (state.hideSeen && loaded) renderSlice();
      else { applySeenToDom(); updateClearSeenUI(); }
    }
  });

  /* ---------- 初始同步：不重绘服务端首屏 ---------- */
  applyViewMode();
  applySeenToDom();
  updateClearSeenUI();

  // 若之前开启了「隐藏已看」，先把静态卡片中的已看项去掉
  if (state.hideSeen) {
    listEl.querySelectorAll(".card.is-seen").forEach(el => el.remove());
  }

  async function load() {
    // 分类页使用 data-prefix="../"，避免请求 /c/data/offers.json 产生 404
    const url = pagePrefix + "data/offers.json";
    try {
      const r = await fetch(url, { cache: "no-cache" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      if (!Array.isArray(data)) throw new Error("bad payload");
      offers = data;
      loaded = true;
      updateStockFreshness();
      const filtered = getFilteredSorted();
      const slice = filtered.slice(0, limit);
      const domIds = Array.from(listEl.querySelectorAll(".card")).map(el => el.dataset.id);
      const sameAsServer = !state.hideSeen && domIds.length === slice.length &&
        slice.every((o, i) => String(o.id) === domIds[i]);
      if (sameAsServer) {
        // 服务端首屏与当前状态完全一致：只补已看标记和计数，不重写 DOM（零闪屏）
        applySeenToDom();
        updateClearSeenUI();
        updateChrome(filtered.length);
      } else {
        renderFull();
      }
    } catch {
      fetchFailed = true;
      updateChrome(0);
    }
  }

  load();
}

function init() {
  applyTheme(getThemeMode(), false);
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
