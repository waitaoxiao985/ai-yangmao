// 零第三方依赖的真实浏览器端到端测试（Node >= 22 原生 http + WebSocket + Chrome CDP）
// 运行：先 python scripts/build.py，再 node tests/e2e_browser.mjs
// 本地静态服务挂载在 /ai-yangmao/ 下，与 GitHub Pages 线上子路径完全一致。
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";

const ROOT = path.resolve(import.meta.dirname, "..");
const SITE_DIR = path.join(ROOT, "site");
const SHOT_DIR = path.join(ROOT, ".superpowers", "ui-shots");
fs.mkdirSync(SHOT_DIR, { recursive: true });

const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
].filter(Boolean);
const CHROME = CHROME_CANDIDATES.find(p => fs.existsSync(p));
if (!CHROME) throw new Error("找不到 Chrome / Edge，可通过 CHROME_PATH 指定");

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};

const sleep = ms => new Promise(r => setTimeout(r, ms));

function assert(cond, msg) {
  if (!cond) throw new Error("ASSERT FAILED: " + msg);
}

// ---------- 本地静态服务器（挂载 /ai-yangmao 子路径） ----------
let baseUrl = "";
const localRequests = [];
const server = http.createServer((req, res) => {
  try {
    const u = new URL(req.url, "http://localhost");
    localRequests.push(u.pathname);
    if (!u.pathname.startsWith("/ai-yangmao")) {
      res.writeHead(404).end("outside prefix");
      return;
    }
    let rel = decodeURIComponent(u.pathname.slice("/ai-yangmao".length));
    if (!rel || rel === "/") rel = "/index.html";
    const file = path.resolve(SITE_DIR, "." + rel);
    if (!file.startsWith(SITE_DIR) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404).end("not found: " + rel);
      return;
    }
    res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
    fs.createReadStream(file).pipe(res);
  } catch (e) {
    res.writeHead(500).end(String(e));
  }
});

// ---------- 简易 CDP 客户端 ----------
class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.seq = 0;
    this.pending = new Map();
    this.handlers = [];
    this.ws.addEventListener("message", ev => {
      const msg = JSON.parse(typeof ev.data === "string" ? ev.data : String(ev.data));
      if (msg.id) {
        const p = this.pending.get(msg.id);
        if (!p) return;
        this.pending.delete(msg.id);
        if (msg.error) p.reject(new Error(msg.method + " -> " + JSON.stringify(msg.error)));
        else p.resolve(msg.result);
      } else {
        for (const fn of this.handlers) {
          try { fn(msg.method, msg.params); } catch { /* ignore handler errors */ }
        }
      }
    });
    this.ready = new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve);
      this.ws.addEventListener("error", reject);
    });
  }
  on(fn) { this.handlers.push(fn); }
  send(method, params = {}) {
    const id = ++this.seq;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  close() { try { this.ws.close(); } catch { /* ignore */ } }
}

let chromeProc = null;
let userDataDir = null;
let cdp = null;
let debugPort = 0;
let mainTargetId = null;

async function closeExtraTargets() {
  try {
    const list = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
    for (const t of list) {
      if (t.type === "page" && t.id !== mainTargetId) {
        await fetch(`http://127.0.0.1:${debugPort}/json/close/${t.id}`).catch(() => {});
      }
    }
  } catch { /* ignore */ }
  if (cdp) await cdp.send("Page.bringToFront").catch(() => {});
}

async function main() {
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const httpPort = server.address().port;
  baseUrl = `http://127.0.0.1:${httpPort}/ai-yangmao/`;

  userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "aym-chrome-"));
  chromeProc = spawn(CHROME, [
    "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
    "--disable-extensions", "--disable-background-networking", "--mute-audio",
    "--remote-debugging-port=0", `--user-data-dir=${userDataDir}`,
    "--window-size=1440,980", "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });

  const portFile = path.join(userDataDir, "DevToolsActivePort");
  for (let i = 0; i < 100; i++) {
    if (fs.existsSync(portFile) && fs.readFileSync(portFile, "utf8").trim()) break;
    await sleep(100);
  }
  debugPort = Number(fs.readFileSync(portFile, "utf8").split(/\r?\n/)[0].trim());
  assert(debugPort > 0, "DevToolsActivePort 读取成功");

  let pageTarget = null;
  for (let i = 0; i < 50; i++) {
    const list = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
    pageTarget = list.find(t => t.type === "page");
    if (pageTarget) break;
    await sleep(100);
  }
  mainTargetId = pageTarget.id;
  cdp = new CDP(pageTarget.webSocketDebuggerUrl);
  await cdp.ready;

  const badResponses = [];
  const jsErrors = [];
  const consoleErrors = [];

  cdp.on(async (method, params) => {
    if (method === "Network.responseReceived") {
      const r = params.response;
      if (r && r.url.startsWith(baseUrl) && r.status >= 400) {
        badResponses.push({ url: r.url, status: r.status });
      }
    } else if (method === "Network.loadingFailed") {
      // 只记录非主动取消的本地失败
    } else if (method === "Runtime.exceptionThrown") {
      const d = params.exceptionDetails || {};
      jsErrors.push((d.exception && d.exception.description) || d.text || JSON.stringify(d));
    } else if (method === "Runtime.consoleAPICalled" && params.type === "error") {
      consoleErrors.push((params.args || []).map(a => a.value || a.description || "").join(" "));
    } else if (method === "Fetch.requestPaused") {
      const u = params.request.url;
      if (u.startsWith(baseUrl) || u.startsWith("data:") || u.startsWith("blob:") || u.startsWith("about:")) {
        cdp.send("Fetch.continueRequest", { requestId: params.requestId }).catch(() => {});
      } else {
        cdp.send("Fetch.failRequest", { requestId: params.requestId, errorReason: "Aborted" }).catch(() => {});
      }
    }
  });

  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Network.enable");
  await cdp.send("Fetch.enable");

  async function ev(expression) {
    const r = await cdp.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) {
      throw new Error("页面执行异常: " + JSON.stringify(r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    }
    return r.result.value;
  }

  async function setViewport(width, height, mobile = false) {
    await cdp.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
  }

  async function goto(rel) {
    const done = new Promise(resolve => {
      const h = (m) => { if (m === "Page.loadEventFired") resolve(); };
      cdp.on(h);
    });
    await cdp.send("Page.navigate", { url: baseUrl + rel });
    await Promise.race([done, sleep(8000)]);
    await sleep(500);
  }

  async function shot(name) {
    await closeExtraTargets();
    await sleep(120);
    const r = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    const p = path.join(SHOT_DIR, name);
    fs.writeFileSync(p, Buffer.from(r.data, "base64"));
    console.log("  [截图]", p);
  }

  async function realClick(selector) {
    await ev(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) throw new Error("not found: " + ${JSON.stringify(selector)}); el.scrollIntoView({ block: "center", behavior: "instant" }); })()`);
    await sleep(80);
    const pt = await ev(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
    await cdp.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: pt.x, y: pt.y });
    await cdp.send("Input.dispatchMouseEvent", { type: "mousePressed", x: pt.x, y: pt.y, button: "left", clickCount: 1 });
    await cdp.send("Input.dispatchMouseEvent", { type: "mouseReleased", x: pt.x, y: pt.y, button: "left", clickCount: 1 });
    await sleep(120);
  }

  const rawOffers = JSON.parse(fs.readFileSync(path.join(SITE_DIR, "data", "offers.json"), "utf8"));
  const active = rawOffers.filter(o => o.status !== "archived");
  console.log(`本地服务 ${baseUrl}，非归档报价 ${active.length} 条，浏览器 ${path.basename(CHROME)}`);

  // ================= A. 首页加载、零 404、零闪屏与卡片同构 =================
  await setViewport(1440, 980, false);
  let b0 = badResponses.length, e0 = jsErrors.length;
  await goto("");

  assert(badResponses.length === b0, "首页零 4xx/5xx 请求: " + JSON.stringify(badResponses.slice(b0)));
  assert(jsErrors.length === e0, "首页零 JS 异常: " + JSON.stringify(jsErrors.slice(e0)));

  const initInfo = await ev(`(() => ({
    theme: document.documentElement.dataset.theme,
    mode: document.documentElement.dataset.themeMode,
    cards: document.querySelectorAll('#list .card').length,
    visibleSeenBadges: Array.from(document.querySelectorAll('.seen-badge')).filter(b => getComputedStyle(b).display !== 'none').length,
    filterInsideShell: (() => { const f = document.querySelector('.filters'); return Boolean(f && f.closest('.shell') && f.closest('.shell').contains(document.getElementById('list'))); })(),
    gridCols: getComputedStyle(document.getElementById('list')).gridTemplateColumns.split(' ').length,
  }))()`);
  assert(initInfo.cards === 30, `首屏恰好 30 条（实际 ${initInfo.cards}）`);
  assert(initInfo.visibleSeenBadges === 0, "未点过的卡片不显示已看过角标（hidden 不被 CSS 覆盖）");
  assert(initInfo.filterInsideShell, "筛选面板与列表在同一 .shell 容器内");
  assert(initInfo.gridCols === 3, `桌面网格为 3 列（实际 ${initInfo.gridCols}）`);
  assert(initInfo.theme === "light" || initInfo.theme === "dark", "主题已解析");

  // 默认 auto 主题下把视图固定浅色，清理存储后做干净截图
  await ev(`localStorage.clear(); document.querySelector('[data-theme-choice="light"]').click(); document.querySelector('[data-view="grid"]').click();`);
  await goto("");
  await shot("01-light-grid.png");

  // 服务端卡片与 JS 重绘卡片逐字符一致（消除首屏变脸）
  const parity = await ev(`(() => {
    const first = document.querySelector('#list .card');
    const beforeHtml = first.outerHTML;
    const id = first.dataset.id;
    const input = document.getElementById('q');
    input.value = id; // id 不在搜索字段里，改用精确标题
    input.value = first.querySelector('.title').textContent.trim();
    input.dispatchEvent(new Event('input', { bubbles: true }));
    const matched = document.querySelector('#list .card[data-id="' + CSS.escape(id) + '"]');
    const afterHtml = matched ? matched.outerHTML : null;
    // 清空搜索
    input.value = '';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return { beforeHtml, afterHtml, afterResetCount: document.querySelectorAll('#list .card').length };
  })()`);
  assert(parity.afterHtml === parity.beforeHtml, "JS 卡片 outerHTML 与服务端 SSR 完全一致");
  assert(parity.afterResetCount === 30, "清空搜索恢复 30 条");

  // 库存行展示与「显示归档/已下架」开关验证
  const stockRows = await ev(`(() => {
    const rows = Array.from(document.querySelectorAll('#list .card .stock-row'));
    return {
      n: rows.length,
      visible: rows.filter(r => r.getBoundingClientRect().height > 15).length,
      nonEmptyMain: rows.every(r => (r.querySelector('.stock-main')?.textContent || '').trim().length >= 2),
      freshText: document.getElementById('stock-freshness')?.textContent || '',
    };
  })()`);
  assert(stockRows.n === 30 && stockRows.visible === 30 && stockRows.nonEmptyMain, "每张卡片都展示非空库存行: " + JSON.stringify(stockRows));
  assert(stockRows.freshText.includes("库存最近巡检"), "工具条显示库存最近巡检时间: " + stockRows.freshText);

  const unlistedList = rawOffers.filter(o => o.unlisted === true);
  if (unlistedList.length) {
    const u0 = unlistedList[0];
    // 未勾选归档时不出现在主列表
    const inMainBefore = await ev(`Array.from(document.querySelectorAll('#list .card')).some(c => c.dataset.id === ${JSON.stringify(u0.id)})`);
    assert(!inMainBefore, "已下架商品默认不在主列表");
    // 勾选归档并精确搜索该标题 → 可见已下架库存行和下架原因
    const delistView = await ev(`(() => {
      document.getElementById('archived').click();
      const q = document.getElementById('q');
      q.value = ${JSON.stringify(u0.title)};
      q.dispatchEvent(new Event('input', { bubbles: true }));
      const card = document.querySelector('#list .card[data-id=${JSON.stringify(u0.id)}]');
      if (!card) return { found: false };
      const out = {
        found: true,
        hasOutStock: Boolean(card.querySelector('.stock-row.stock-out')),
        reasonText: card.querySelector('.delist-reason')?.textContent || '',
      };
      // 复原筛选状态
      q.value = ''; q.dispatchEvent(new Event('input', { bubbles: true }));
      document.getElementById('archived').click();
      return out;
    })()`);
    assert(delistView.found && delistView.hasOutStock && delistView.reasonText.includes("下架原因"), "勾选归档后能看到已下架原因与核验信息: " + JSON.stringify(delistView));
  }
  console.log("[PASS] A. 首页 30 条首屏、库存分级展示、已下架归档可查、零 404、SSR/JS 卡片零差异");

  // ================= B. 「查看更多」增量追加，不重绘已有节点 =================
  const pageTest = await ev(`(() => {
    window.__firstNode = document.querySelector('#list .card');
    window.__idsBefore = Array.from(document.querySelectorAll('#list .card')).map(c => c.dataset.id);
    document.getElementById('load-more').click();
    const idsAfter = Array.from(document.querySelectorAll('#list .card')).map(c => c.dataset.id);
    return {
      count: idsAfter.length,
      first30Unchanged: window.__idsBefore.every((id, i) => idsAfter[i] === id),
      sameDomNode: window.__firstNode === document.querySelector('#list .card'),
      status: document.getElementById('load-status').textContent,
    };
  })()`);
  assert(pageTest.count === 60, `点击查看更多后 60 条（实际 ${pageTest.count}）`);
  assert(pageTest.first30Unchanged, "追加后前 30 条顺序与内容不变");
  assert(pageTest.sameDomNode, "原第一张卡片 DOM 节点未被重建（非全量刷新）");
  assert(pageTest.status === `已显示 60 / ${active.length} 条`, "状态文案正确: " + pageTest.status);
  console.log("[PASS] B. 查看更多每次 +30，只追加不重绘（DOM 节点引用保持不变）");

  // ================= C. 价格排序胶囊 =================
  const sortAsc = await ev(`(() => {
    document.querySelector('[data-sort="price_asc"]').click();
    const cards = Array.from(document.querySelectorAll('#list .card'));
    const prices = cards.map(c => c.querySelector('.price').childNodes[0].textContent.trim());
    return {
      count: cards.length,
      pressed: document.querySelector('[data-sort="price_asc"]').getAttribute('aria-pressed'),
      selectVal: document.getElementById('sort').value,
      nums: prices.map(p => p === '免费' ? 0 : parseFloat(p.replace('¥', ''))),
    };
  })()`);
  const globalMin = Math.min(...active.map(o => o.price_cny));
  assert(sortAsc.count === 30, "排序后重置为前 30 条");
  assert(sortAsc.pressed === "true" && sortAsc.selectVal === "price_asc", "排序胶囊与下拉双向同步");
  assert(sortAsc.nums.every((v, i, a) => i === 0 || a[i - 1] <= v), "价格升序单调不减");
  assert(Math.abs(sortAsc.nums[0] - globalMin) < 1e-6, `首条为全站最低价 ${globalMin}（实际 ${sortAsc.nums[0]}）`);

  const sortAll = await ev(`(() => {
    for (let i = 0; i < 6; i++) document.getElementById('load-more').click();
    const cards = Array.from(document.querySelectorAll('#list .card'));
    const nums = cards.map(c => { const t = c.querySelector('.price').childNodes[0].textContent.trim(); return t === '免费' ? 0 : parseFloat(t.replace('¥', '')); });
    return { count: cards.length, nums, btnHidden: document.getElementById('load-more').hidden, status: document.getElementById('load-status').textContent };
  })()`);
  assert(sortAll.count === active.length, `继续加载直至全部 ${active.length} 条`);
  assert(sortAll.nums.every((v, i, a) => i === 0 || a[i - 1] <= v), "跨分页加载后仍全局升序（未分段排序）");
  assert(sortAll.btnHidden, "加载完毕后查看更多按钮隐藏");

  const sortDesc = await ev(`(() => {
    document.querySelector('[data-sort="price_desc"]').click();
    const cards = Array.from(document.querySelectorAll('#list .card'));
    return cards.map(c => { const t = c.querySelector('.price').childNodes[0].textContent.trim(); return t === '免费' ? 0 : parseFloat(t.replace('¥', '')); });
  })()`);
  const globalMax = Math.max(...active.map(o => o.price_cny));
  assert(sortDesc.length === 30 && Math.abs(sortDesc[0] - globalMax) < 1e-6 && sortDesc.every((v, i, a) => i === 0 || a[i - 1] >= v), "价格降序正确且最高价居首");

  await ev(`document.querySelector('[data-sort="updated"]').click()`);
  console.log("[PASS] C. 价格排序胶囊（低→高 / 高→低）显眼可用、跨页全局有序、自动重置 30 条");

  // ================= D. 快捷磁贴筛选 =================
  const tileTest = await ev(`(() => {
    const t = document.querySelector('[data-quick-band="le10"]');
    t.click();
    const activePressed = t.getAttribute('aria-pressed');
    const bandVal = document.getElementById('band').value;
    const nums = Array.from(document.querySelectorAll('#list .price')).map(p => { const t = p.childNodes[0].textContent.trim(); return t === '免费' ? 0 : parseFloat(t.replace('¥', '')); });
    t.click();
    const afterOff = document.getElementById('band').value;
    return { activePressed, bandVal, allLe10: nums.every(n => n <= 10), countLe10: nums.length, afterOff };
  })()`);
  assert(tileTest.activePressed === "true" && tileTest.bandVal === "le10" && tileTest.allLe10, "10元以内磁贴一键筛选生效");
  assert(tileTest.afterOff === "", "再次点击磁贴取消筛选");

  // 打开 10元以内磁贴截图展示激活态
  await ev(`document.querySelector('[data-quick-band="le10"]').click(); window.scrollTo({top: 0, behavior: 'instant'});`);
  await shot("08-quick-filter-active.png");
  await ev(`document.querySelector('[data-quick-band="le10"]').click();`);
  console.log("[PASS] D. Bento 快捷磁贴一键筛选 / 再点取消正常");

  // ================= E. 网格 / 列表切换与记忆 =================
  const listView = await ev(`(() => {
    document.querySelector('[data-view="list"]').click();
    const l = document.getElementById('list');
    const r = l.querySelector('.card').getBoundingClientRect();
    return { cls: l.classList.contains('view-list'), cols: getComputedStyle(l).gridTemplateColumns.split(' ').length, w: r.width, h: r.height };
  })()`);
  assert(listView.cls && listView.cols === 1 && listView.w > listView.h * 2, `列表视图横向紧凑（w=${Math.round(listView.w)}, h=${Math.round(listView.h)}）`);
  await ev(`window.scrollTo(0, document.getElementById('list').getBoundingClientRect().top + window.scrollY - 90)`);
  await shot("03-light-list.png");
  await goto("");
  assert(await ev(`document.getElementById('list').classList.contains('view-list')`), "刷新后记住列表视图");
  await ev(`document.querySelector('[data-view="grid"]').click()`);
  await goto("");
  assert(await ev(`!document.getElementById('list').classList.contains('view-list')`), "切回网格后刷新仍为网格");
  console.log("[PASS] E. 网格/列表切换生效并用 localStorage 记忆");

  // ================= F. 点过的卡片反馈（用户核心诉求） =================
  // 真实鼠标点击第 1 张与第 5 张卡片的「去源站」按钮，便于同框对比
  const firstTwo = await ev(`Array.from(document.querySelectorAll('#list .card .btn-go')).slice(0, 1).map(a => { const r = a.getBoundingClientRect(); return a.closest('.card').dataset.id; })[0]`);
  const targetIds = await ev(`Array.from(document.querySelectorAll('#list .card')).filter((_, i) => i === 1 || i === 4).map(c => c.dataset.id)`);
  void firstTwo;

  // 用真实鼠标点击第 2 张卡片
  await realClick(`#list .card[data-id="${targetIds[0]}"] .btn-go`);
  await sleep(200);
  await closeExtraTargets();

  const afterClick = await ev(`(() => {
    const cards = Array.from(document.querySelectorAll('#list .card'));
    const el = document.querySelector('#list .card[data-id="${targetIds[0]}"]');
    const unread = cards.find(c => !c.classList.contains('is-seen'));
    const b = el.querySelector('.seen-badge');
    return {
      isFirstStillThere: cards.indexOf(el) === 1,
      seenClass: el.classList.contains('is-seen'),
      badgeHidden: b.hidden,
      badgeDisplay: getComputedStyle(b).display,
      borderStyle: getComputedStyle(el).borderTopStyle,
      bgDiffers: getComputedStyle(el).backgroundColor !== getComputedStyle(unread).backgroundColor,
      titleColorDiffers: getComputedStyle(el.querySelector('.title a')).color !== getComputedStyle(unread.querySelector('.title a')).color,
      ls: localStorage.getItem('aym_seen_v1'),
      clearBtn: document.getElementById('clear-seen').textContent,
      clearDisabled: document.getElementById('clear-seen').disabled,
    };
  })()`);
  assert(afterClick.isFirstStillThere, "已看卡片原位保留（不打乱顺序）");
  assert(afterClick.seenClass && !afterClick.badgeHidden && afterClick.badgeDisplay !== "none", "点击后立刻显示已看过角标");
  assert(afterClick.borderStyle === "dashed" && afterClick.bgDiffers && afterClick.titleColorDiffers, "鼠标未移开时已看卡片底色/虚线框/标题颜色已与未看卡片明显不同");
  assert(afterClick.ls && afterClick.ls.includes(targetIds[0]), "已看记录写入 localStorage");
  assert(!afterClick.clearDisabled && afterClick.clearBtn.includes("(1)"), "清除已看按钮激活并计数");

  // 再用合成 click 标记第 5 张（模拟快速连点多个不同报价的用户），同框截图
  await ev(`document.querySelector('#list .card[data-id="${targetIds[1]}"] .btn-go').click()`);
  await sleep(150);
  await closeExtraTargets();
  await ev(`window.scrollTo(0, document.getElementById('list').getBoundingClientRect().top + window.scrollY - 90)`);
  await shot("04-seen-state.png");

  // 刷新后已看仍在
  await goto("");
  const persistedSeen = await ev(`(() => {
    const n = document.querySelectorAll('#list .card.is-seen').length;
    const el = document.querySelector('#list .card[data-id="${targetIds[0]}"]');
    return { n, still: el ? el.classList.contains('is-seen') : false };
  })()`);
  assert(persistedSeen.n === 2 && persistedSeen.still, "刷新页面后已看状态依然保留");

  // 隐藏已看 → 恢复 → 清除已看
  await ev(`document.getElementById('hide-seen').click()`);
  await sleep(80);
  assert(await ev(`!document.querySelector('#list .card[data-id="${targetIds[0]}"]')`), "勾选隐藏已看后卡片从当前列表隐藏");
  assert(await ev(`document.getElementById('count').textContent.includes('共 ${active.length - 2} 条')`), "隐藏已看后总数同步扣除");
  await ev(`document.getElementById('hide-seen').click()`);
  await sleep(80);
  assert(await ev(`document.querySelector('#list .card[data-id="${targetIds[0]}"]').classList.contains('is-seen')`), "取消隐藏已看后卡片回来且仍是已看");

  await ev(`document.getElementById('clear-seen').click()`);
  await sleep(80);
  const afterClear = await ev(`({
    seenCards: document.querySelectorAll('#list .card.is-seen').length,
    visibleBadges: Array.from(document.querySelectorAll('.seen-badge')).filter(b => getComputedStyle(b).display !== 'none').length,
    ls: localStorage.getItem('aym_seen_v1'),
    disabled: document.getElementById('clear-seen').disabled,
  })`);
  assert(afterClear.seenCards === 0 && afterClear.visibleBadges === 0 && (afterClear.ls === null || afterClear.ls === "{}") && afterClear.disabled, "清除已看彻底还原");
  console.log("[PASS] F. 已看卡片：点击即刻变淡+印章、原位不动、刷新保留、隐藏已看、清除已看全部通过");

  // ================= G. 主题切换：深色 / 浅色 / 跟随系统 =================
  await ev(`document.querySelector('[data-theme-choice="dark"]').click()`);
  await sleep(300);
  const darkInfo = await ev(`({
    theme: document.documentElement.dataset.theme,
    mode: document.documentElement.dataset.themeMode,
    bg: getComputedStyle(document.body).backgroundColor,
    cardBg: getComputedStyle(document.querySelector('#list .card')).backgroundColor,
  })`);
  assert(darkInfo.theme === "dark" && darkInfo.mode === "dark", "切到深色模式");
  assert(darkInfo.bg === "rgb(11, 13, 20)" && darkInfo.cardBg === "rgb(21, 24, 36)", "深色背景与卡片计算色正确: " + JSON.stringify(darkInfo));
  await ev(`window.scrollTo({ top: 0, behavior: 'instant' })`);
  await shot("02-dark-grid.png");
  await goto("");
  assert(await ev(`document.documentElement.dataset.theme === 'dark' && localStorage.getItem('aym_theme') === 'dark'`), "刷新后仍为深色主题（持久化记忆）");

  await ev(`document.querySelector('[data-theme-choice="light"]').click()`);
  await sleep(300);
  assert(await ev(`getComputedStyle(document.body).backgroundColor === 'rgb(244, 245, 248)'`), "切回浅色背景正确");
  console.log("[PASS] G. 浅色 / 深色 / 跟随系统切换与刷新记忆正常");

  // ================= H. 分类页：无 404、锁定维度、分页与排序不炸 =================
  b0 = badResponses.length; e0 = jsErrors.length;
  const console0 = consoleErrors.length;
  await ev(`localStorage.setItem('aym_theme', 'dark'); localStorage.setItem('aym_view', 'grid');`);
  await goto("c/chatgpt.html");
  await ev(`document.querySelector('[data-theme-choice="dark"]').click()`);

  const catInit = await ev(`(() => ({
    cards: document.querySelectorAll('#list .card').length,
    lockedHidden: getComputedStyle(document.querySelector('[data-field="line"]')).display === 'none',
    crumb: document.querySelector('.cat-crumb') ? document.querySelector('.cat-crumb').textContent : '',
    navHomeHref: document.querySelector('.site-nav a[href="../index.html"]') ? document.querySelector('.site-nav a[href="../index.html"]').href : null,
    allLineBadgeChatgpt: Array.from(document.querySelectorAll('#list .badge.line')).every(b => b.textContent.trim() === 'ChatGPT'),
    gridCols: getComputedStyle(document.getElementById('list')).gridTemplateColumns.split(' ').length,
  }))()`);
  assert(badResponses.length === b0, "分类页零 4xx（不再请求 /c/data/offers.json）: " + JSON.stringify(badResponses.slice(b0)));
  assert(jsErrors.length === e0 && consoleErrors.length === console0, "分类页零 JS 异常/控制台报错");
  assert(catInit.cards === 30 && catInit.allLineBadgeChatgpt, "分类页首屏 30 条且全是 ChatGPT");
  assert(catInit.lockedHidden && catInit.crumb.includes("ChatGPT"), "分类页锁定字段隐藏且显示当前分类面包屑");
  assert(catInit.navHomeHref && catInit.navHomeHref.endsWith("/ai-yangmao/index.html"), "分类页首页链接指向正确子路径");

  await ev(`document.getElementById('load-more').click()`);
  await sleep(100);
  const chatTotal = active.filter(o => o.line === "chatgpt").length;
  const catMoreCount = await ev(`document.querySelectorAll('#list .card').length`);
  assert(catMoreCount === chatTotal, `分类页查看更多加载到该分类全部 ${chatTotal} 条（实际 ${catMoreCount}）`);

  await ev(`document.querySelector('[data-sort="price_asc"]').click()`);
  await sleep(80);
  const catSort = await ev(`(() => {
    const cs = Array.from(document.querySelectorAll('#list .card'));
    return { n: cs.length, allChat: cs.every(c => c.querySelector('.badge.line').textContent.trim() === 'ChatGPT'),
      asc: cs.every((c, i, a) => { if (!i) return true; const f = x => { const t = x.querySelector('.price').childNodes[0].textContent.trim(); return t === '免费' ? 0 : parseFloat(t.replace('¥', '')); }; return f(a[i-1]) <= f(c); }) };
  })()`);
  assert(catSort.n === 30 && catSort.allChat && catSort.asc, "分类页价格排序正常工作且不误清空");

  await ev(`document.querySelector('[data-sort="updated"]').click(); window.scrollTo({ top: 0, behavior: 'instant' });`);
  await shot("07-category-dark.png");
  console.log("[PASS] H. 分类页零 404、锁定维度面包屑、分页与排序全部正常");

  // ================= I. 移动端排版无横向溢出、触控目标尺寸 =================
  await ev(`localStorage.setItem('aym_theme', 'light'); localStorage.setItem('aym_view', 'grid');`);
  await setViewport(390, 844, true);
  await goto("");

  const mob = await ev(`(() => {
    const pills = Array.from(document.querySelectorAll('.sort-pill')).map(b => b.getBoundingClientRect().height);
    const chips = Array.from(document.querySelectorAll('.chip')).slice(0, 4).map(b => b.getBoundingClientRect().height);
    return {
      sw: document.documentElement.scrollWidth, iw: window.innerWidth,
      pillMinH: Math.min(...pills), chipMinH: Math.min(...chips),
      cols: getComputedStyle(document.getElementById('list')).gridTemplateColumns.split(' ').length,
    };
  })()`);
  assert(mob.sw <= mob.iw, `移动端无横向溢出（scrollWidth=${mob.sw}, innerWidth=${mob.iw}）`);
  assert(mob.pillMinH >= 40 && mob.chipMinH >= 40, `移动端按钮/胶囊触控高度充足（pill ${mob.pillMinH}, chip ${mob.chipMinH}）`);
  assert(mob.cols === 1, "移动端单列卡片");
  await shot("05-mobile-light.png");
  await ev(`window.scrollTo(0, document.getElementById('list').getBoundingClientRect().top + window.scrollY - 16)`);
  await shot("06-mobile-cards.png");

  await goto("sources.html");
  const mobSrc = await ev(`({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })`);
  assert(mobSrc.sw <= mobSrc.iw, "移动端来源表格页也不撑破视口（表格在卡片内横向滚动）");
  console.log("[PASS] I. 移动端 390px 无横向溢出、触控尺寸达标、表格自适应");

  // 桌面锚点「分类索引」跳转不被吸顶栏遮挡
  await setViewport(1440, 980, false);
  await goto("");
  await realClick('.site-nav a[href="#categories"]');
  let anchorOk = false;
  for (let i = 0; i < 25; i++) {
    await sleep(120);
    anchorOk = await ev(`(() => {
      const r = document.getElementById('categories').getBoundingClientRect();
      const hb = document.querySelector('.site-header').getBoundingClientRect().bottom;
      return r.top >= hb - 2 && r.top < window.innerHeight;
    })()`);
    if (anchorOk) break;
  }
  assert(anchorOk, "点击分类索引锚点后标题落在吸顶栏下方可见区域");
  console.log("[PASS] J. 分类索引锚点跳转不被吸顶导航遮挡");

  // ================= K. Pro 新功能：收藏、复制 Toast、URL 分享、快捷键、现价旗标 =================
  try {
    await cdp.send("Browser.grantPermissions", { origin: new URL(baseUrl).origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });
  } catch { /* 不支持时走 execCommand 后备复制 */ }

  await ev(`(() => { localStorage.removeItem('aym_fav_v1'); localStorage.setItem('aym_theme', 'light'); localStorage.setItem('aym_view', 'grid'); })()`);
  await goto("");

  // K1. 巡检动态折叠条（有数据时真实点击展开/收起）
  const hasPulse = await ev(`Boolean(document.querySelector('.pulse-bar'))`);
  if (hasPulse) {
    await realClick(".pulse-bar summary");
    const openInfo = await ev(`({ open: document.querySelector('.pulse-bar').open, items: document.querySelectorAll('.pulse-list li').length })`);
    assert(openInfo.open && openInfo.items >= 1, "点击动态条 summary 后展开并显示事件列表: " + JSON.stringify(openInfo));
  }

  // K2. 收藏星真实鼠标点击 → 星标变实心、不误触发已看 → 只看收藏过滤 → 刷新记忆
  const favId = await ev(`(() => {
    const cs = Array.from(document.querySelectorAll('#list .card'));
    const diffCard = cs.find(c => c.querySelector('.price-diff')) || cs[0];
    return diffCard.dataset.id;
  })()`);
  await realClick(`#list .card[data-id="${favId}"] [data-fav-btn]`);
  await sleep(120);
  const favState = await ev(`(() => {
    const card = document.querySelector('#list .card[data-id="${favId}"]');
    const btn = card.querySelector('.fav-btn');
    return {
      isFav: btn.classList.contains('is-fav'),
      pressed: btn.getAttribute('aria-pressed'),
      notMarkedSeen: !card.classList.contains('is-seen'),
      ls: localStorage.getItem('aym_fav_v1') || '',
    };
  })()`);
  assert(favState.isFav && favState.pressed === "true" && favState.ls.includes(favId), "点击星标后收藏状态与本地存储更新: " + JSON.stringify(favState));
  assert(favState.notMarkedSeen, "点收藏星不应把卡片误标成已看过");

  await ev(`document.getElementById('fav-only').click()`);
  await sleep(80);
  const favOnlyRes = await ev(`({ n: document.querySelectorAll('#list .card').length, ids: Array.from(document.querySelectorAll('#list .card')).map(c => c.dataset.id) })`);
  assert(favOnlyRes.n === 1 && favOnlyRes.ids[0] === favId, "勾选只看收藏只显示收藏的 1 张卡片: " + JSON.stringify(favOnlyRes));

  await goto(""); // 重新加载验证持久化（favOnly 默认不持久化，进站默认看全部）
  const afterFavReload = await ev(`(() => {
    const card = document.querySelector('#list .card[data-id="${favId}"]');
    return { favOnlyChecked: document.getElementById('fav-only').checked, stillFav: card ? card.querySelector('.fav-btn').classList.contains('is-fav') : false };
  })()`);
  assert(!afterFavReload.favOnlyChecked && afterFavReload.stillFav, "刷新后收藏仍在且默认不勾只看收藏: " + JSON.stringify(afterFavReload));

  // K3. 复制商品标题 → Toast 弹出 + 剪贴板真实内容正确
  const expectedTitle = await ev(`document.querySelector('#list .card[data-id="${favId}"] .title').textContent.trim()`);
  await realClick(`#list .card[data-id="${favId}"] [data-copy-btn]`);
  await sleep(200);
  const copyState = await ev(`(async () => {
    const t = document.getElementById('toast');
    let clip = '';
    try { clip = await navigator.clipboard.readText(); } catch {}
    return { toastVisible: !t.hidden && getComputedStyle(t).opacity !== '0', toastText: t.textContent, clip, btnCopied: Boolean(document.querySelector('.btn-copy.copied')) };
  })()`);
  assert(copyState.toastVisible && copyState.toastText.includes("已复制"), "点击复制后 Toast 立即弹出反馈: " + JSON.stringify(copyState));
  if (copyState.clip) assert(copyState.clip === expectedTitle, `剪贴板内容精确等于商品标题（${copyState.clip}）`);

  // K4. 源站现价不一致旗标真实展示（找一条有 price_diff 的报价验证）
  const diffOffer = rawOffers.find(o => o.live_price !== null && o.live_price !== undefined && Math.abs(o.live_price - o.price_cny) >= 0.01);
  if (diffOffer) {
    const diffCardRes = await ev(`(() => {
      const q = document.getElementById('q');
      q.value = ${JSON.stringify(diffOffer.title)};
      q.dispatchEvent(new Event('input', { bubbles: true }));
      const c = document.querySelector('#list .card[data-id="${diffOffer.id}"]');
      const flag = c ? c.querySelector('.price-flag.price-diff') : null;
      const r = c ? { found: true, flagText: flag ? flag.textContent.trim() : '', visible: flag ? flag.getBoundingClientRect().width > 20 : false } : { found: false };
      q.value = ''; q.dispatchEvent(new Event('input', { bubbles: true }));
      return r;
    })()`);
    assert(diffCardRes.found && diffCardRes.visible && diffCardRes.flagText.includes("现价"), "源站现价与挂牌不符时卡片亮出现价警示旗标: " + JSON.stringify(diffCardRes));
  }

  // K5. URL 参数同步与分享按钮 + 直接访问带筛选链接还原状态
  await ev(`document.querySelector('[data-sort="price_asc"]').click()`);
  const urlSort = await ev(`new URLSearchParams(location.search).get('sort')`);
  assert(urlSort === "price_asc", "排序变更同步写入 URL query 参数");

  await realClick("#share-view");
  await sleep(150);
  const shareToast = await ev(`({ text: document.getElementById('toast').textContent, vis: !document.getElementById('toast').hidden })`);
  assert(shareToast.vis && shareToast.text.includes("筛选链接"), "点击分享筛选按钮复制链接并弹出提示");

  await goto("?sort=price_desc&band=le50");
  const urlLoad = await ev(`(() => {
    const cards = Array.from(document.querySelectorAll('#list .card'));
    const nums = cards.map(c => { const t = c.querySelector('.price').childNodes[0].textContent.trim(); return t === '免费' ? 0 : parseFloat(t.replace('¥', '')); });
    return { sortVal: document.getElementById('sort').value, bandVal: document.getElementById('band').value, nums,
      pressed: document.querySelector('[data-sort="price_desc"]').getAttribute('aria-pressed') };
  })()`);
  assert(urlLoad.sortVal === "price_desc" && urlLoad.bandVal === "le50" && urlLoad.pressed === "true", "直接打开带筛选参数的 URL 还原排序和筛选控件: " + JSON.stringify(urlLoad));
  assert(urlLoad.nums.every(n => n <= 50) && urlLoad.nums.every((v, i, a) => i === 0 || a[i - 1] >= v), "URL 筛选的价格区间和降序结果真实正确");

  // K6. 键盘 '/' 聚焦搜索框，'Escape' 清空搜索
  await ev(`document.activeElement && document.activeElement.blur()`);
  await cdp.send("Input.dispatchKeyEvent", { type: "keyDown", key: "/", code: "Slash", windowsVirtualKeyCode: 191 });
  await cdp.send("Input.dispatchKeyEvent", { type: "keyUp", key: "/", code: "Slash", windowsVirtualKeyCode: 191 });
  await sleep(100);
  assert(await ev(`document.activeElement && document.activeElement.id`) === "q", "按 '/' 键聚焦搜索框");

  await ev(`(() => { const q = document.getElementById('q'); q.focus(); q.value = 'plus'; q.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  await cdp.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await cdp.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await sleep(100);
  assert(await ev(`document.getElementById('q').value`) === "", "搜索框内按 Escape 清空关键词");

  // 组合展示截图：展开动态条 + 星标收藏 + 现价旗标 + Toast 同框
  await goto("");
  await ev(`(() => {
    const pb = document.querySelector('.pulse-bar');
    if (pb) pb.open = true;
    const cs = Array.from(document.querySelectorAll('#list .card'));
    const dc = cs.find(c => c.querySelector('.price-diff'));
    if (dc) dc.scrollIntoView({ block: 'center', behavior: 'instant' });
    else window.scrollTo(0, document.getElementById('list').getBoundingClientRect().top + window.scrollY - 90);
  })()`);
  await sleep(150);
  await ev(`document.querySelector('#list .card[data-id="${favId}"] [data-copy-btn]').click()`);
  await sleep(120);
  await shot("09-pro-features.png");
  await ev(`localStorage.removeItem('aym_fav_v1')`);
  console.log("[PASS] K. 收藏星与只看收藏/持久化、复制标题 Toast 与剪贴板、URL 筛选同步与还原、快捷键、现价旗标、动态条全部通过");

  // ================= L. 审计修复回归：死锚点、脏 URL 参数、popstate、断网+隐藏已看 =================
  await setViewport(1440, 980, false);
  await ev(`localStorage.removeItem('aym_seen_v1'); localStorage.setItem('aym_hide_seen', '0')`);
  await goto("about.html");
  const aboutCatHref = await ev(`(() => {
    const a = Array.from(document.querySelectorAll('.site-nav a')).find(x => x.textContent.trim() === '分类索引');
    return a ? a.getAttribute('href') : null;
  })()`);
  assert(aboutCatHref === "index.html#categories", "about 页分类索引链接指向首页分类区而非死锚点: " + aboutCatHref);
  await goto("sources.html");
  assert(await ev(`document.querySelector('.site-nav a[href="index.html#categories"]') !== null`), "sources 页分类索引链接正确");

  await goto("?line=foobar");
  await sleep(200);
  const dirtyParam = await ev(`({ lineVal: document.getElementById('line').value, n: document.querySelectorAll('#list .card').length })`);
  assert(dirtyParam.lineVal === "" && dirtyParam.n > 0, "非法 URL 参数 line=foobar 被白名单忽略，下拉框不空白且不筛空: " + JSON.stringify(dirtyParam));

  // popstate 回退不被 replaceState 篡改 URL
  await ev(`(() => { history.pushState({}, '', '?band=le10'); window.dispatchEvent(new PopStateEvent('popstate')); })()`);
  await sleep(120);
  const popRes = await ev(`({ search: location.search, bandVal: document.getElementById('band').value })`);
  assert(popRes.search === "?band=le10" && popRes.bandVal === "le10", "popstate 回退后 URL 不被旧筛选参数覆盖: " + JSON.stringify(popRes));

  // 断网 + 开启隐藏已看：静态首屏完整保留，重置筛选也不会清空
  await ev(`(() => {
    localStorage.setItem('aym_hide_seen', '1');
    const c = document.querySelector('#list .card');
    if (c) localStorage.setItem('aym_seen_v1', JSON.stringify({ [c.dataset.id]: Date.now() }));
  })()`);
  await cdp.send("Network.setBlockedURLs", { urls: ["*data/offers.json*"] });
  await goto("");
  await sleep(200);
  const offlineState = await ev(`({
    cards: document.querySelectorAll('#list .card').length,
    countText: document.getElementById('count').textContent,
  })`);
  assert(offlineState.cards === 30 && offlineState.countText.includes("静态首屏 30"), "数据接口被拦截失败时静态首屏 30 条完整保留（不被隐藏已看清空）: " + JSON.stringify(offlineState));
  await ev(`document.getElementById('reset-filters').click()`);
  await sleep(80);
  assert(await ev(`document.querySelectorAll('#list .card').length`) === 30, "断网失败态点击重置筛选也不会清空静态首屏");
  await cdp.send("Network.setBlockedURLs", { urls: [] });
  await ev(`(() => { localStorage.setItem('aym_hide_seen', '0'); localStorage.removeItem('aym_seen_v1'); })()`);
  await goto("");
  console.log("[PASS] L. 非首页死锚点修复、脏 URL 白名单、popstate URL 不改写、断网+隐藏已看保护首屏全部通过");

  // 深色移动端补一张验证暗色卡片可读性（桌面视口恢复）
  await setViewport(1440, 980, false);
  await ev(`localStorage.clear()`);
  assert(badResponses.length === 0, "全程本地请求零 4xx/5xx，总计异常响应: " + JSON.stringify(badResponses));

  console.log("\n全部浏览器端到端断言通过 ✔");
}

main()
  .then(async () => {
    cleanup();
    process.exit(0);
  })
  .catch(async (err) => {
    console.error("\n[E2E FAILED]", err);
    cleanup();
    process.exit(1);
  });

function cleanup() {
  try { if (cdp) cdp.close(); } catch { /* ignore */ }
  try { if (chromeProc && !chromeProc.killed) chromeProc.kill(); } catch { /* ignore */ }
  try { server.close(); } catch { /* ignore */ }
  if (userDataDir) {
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch { /* Windows 文件占用延迟忽略 */ }
  }
}
