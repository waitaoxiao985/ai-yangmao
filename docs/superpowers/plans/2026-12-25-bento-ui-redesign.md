# Bento UI 重构与交互升级实施计划

> 依据 `docs/superpowers/specs/2026-12-25-bento-ui-redesign-design.md`。用户已授权测试全过后直推 `main` 上线，无需中途审批。在 `E:\Auto_business` 主工作区执行（用户要求直接发布至 GitHub Pages `main`）。
> 每个任务遵循 TDD：先写失败测试 → 跑红 → 最小实现 → 跑绿 → 提交。

## 文件与职责
- `scripts/assets/filter.js`：纯函数（Node 可测）：`bandOf`, `applyFilters`（新增 `f.verified`）, `sortOffers`（新增 `free_first`）, `PAGE_SIZE`, `paginate(list, limit)`, `applySeenFilter(list, seenIds, hideSeen)`。
- `scripts/build.py`：静态页生成；统一卡片结构、`PAGE_SIZE` 首屏截断、Bento 面板/磁贴/主题切换/已看工具条/load-more 条 HTML、`data-prefix`、响应式表格包裹。新增 `THEME_BOOTSTRAP` 内联脚本常量与 `PAGE_SIZE = 30`。
- `scripts/assets/style.css`：Bento 设计令牌（`:root` 浅色、`:root[data-theme="dark"]` 深色）、组件样式、网格与列表双布局、已看态、响应式、焦点与 reduced-motion。
- `scripts/assets/app.js`：主题切换、筛选/排序胶囊/快捷磁贴/行内产品线胶囊、视图切换持久化、30 条增量分页（append）、本地内存数据不重绘首屏、已看标记 localStorage 持久化与跨页/跨标签同步、清除已看、隐藏已看、回顶按钮。
- `tests/test_filter.mjs`：Node 原生测试扩展。
- `tests/test_build.py`：新增 `TestUIRedesign` 测试类。
- `tests/e2e_browser.mjs`：本地静态服务器 + Chrome headless CDP 真实交互与截图验收脚本（不纳入 unittest 发现）。

## 保留兼容契约（现有测试不得回退）
- `<main id="list">` 精确子串；`id="q"`, `id="line"`, `id="type"`, `id="risk"`, `id="band"`, `id="sort"`, `id="archived"`, `id="count"`；index 含 `src="assets/app.js"`，分类页含 `src="../assets/app.js"` 与 `data-line="..."` 及 `../index.html#categories`。
- `categories_section` 保留 `href="#categories"`, `<section id="categories"`, `href="c/<k>.html"` 仅非空分类，`Gemini（1）` 全角括号文本。
- 卡片含 `<span class="price-note">…</span>`、`<span class="tag">`、`<p class="notes muted">`、全部标签原文与 `HIGH_RISK_NOTE`、页脚 `DISCLAIMER` 与 `数据更新于`；`app.js` 顶部保留逐字标签常量；外链 `rel="noopener noreferrer" target="_blank"`。

## Task 1: filter.js 纯函数扩展（TDD）
接口：
- `export const PAGE_SIZE = 30;`
- `applyFilters(offers, f)`：`f.verified === true` 时仅保留 `(o.tags || []).includes("现货已核")`。
- `sortOffers(list, key)`：新增 `key === "free_first"` → 免费（`price_cny===0`）优先，其余按 `price_cny` 升序、再按 `last_seen` 降序；`updated/price_asc/price_desc` 逻辑与测试保持不变。
- `paginate(list, limit)` → `{ items: list.slice(0, Math.max(0, limit)), total: list.length, shown: Math.min(Math.max(0, limit), list.length), hasMore: list.length > Math.max(0, limit) }`。
- `applySeenFilter(list, seenIds, hideSeen)`：`hideSeen` 为真时过滤掉 `seenIds`（`Set` 或数组/普通对象键均可，用辅助 `hasSeen` 兼容）中的 `id`，否则原顺序原样返回（不复制重排）。
步骤：追加测试到 `tests/test_filter.mjs` → `node --test tests/test_filter.mjs` 红 → 实现 `filter.js` → 绿 → commit。

## Task 2: build.py 结构与首屏 30 条（TDD）
测试要点（`TestUIRedesign`，seed 扩充到 40 条非归档 + 原有归档/危险数据）：
1. 首页 `<main id="list">` 内 `<article` 恰好 30 个；第 31 个标题不在静态 HTML；存在 `id="load-more"` 按钮与 `id="load-more-bar"`，归档开关文本仍在。
2. 主题：`<html` 含 `data-theme` 初始值，`style.css` 前有内联脚本引用 `aym_theme` 与 `prefers-color-scheme`；存在 `data-theme-choice="light"`, `"auto"`, `"dark"`。
3. 容器对齐：`<div class="shell">` 包裹 `.filters` 与 `<main id="list">`（索引顺序断言），筛选区不在 `<main id="list">` 内。
4. 排序胶囊与视图切换：`data-sort="updated"`, `data-sort="price_asc"`, `data-sort="price_desc"`, `data-sort="free_first"`；`data-view="grid"`, `data-view="list"`；`id="sort"` 仍保留。
5. 快捷磁贴：`data-quick-band="le10"`, `data-quick-verified="1"`, `data-quick-band="le50"`，计数由传入报价实时计算（非硬编码）。
6. 已看控件：`id="hide-seen"`, `id="clear-seen"`；卡片内 `class="badge seen-badge" hidden` 与 `data-id="a1"`。
7. 卡片一致性：Python `card_html` 顺序固定为 badges → `title` → `price`（`price_cny==0` 时 `class="price free"`）→ `meta`（卖家/质保/时长/交付顺序一致，空时长显示 `未注明` 而非 `unknown`）→ tags → notes → risk-note（有则）→ card-foot；在 `app.js` 源码或浏览器执行中同序（用 Node 在本地测试辅助函数，或正则断言 `card(` 模板顺序，不引入 CI 对 Node 的硬依赖——改用 Python 断言 `card_html` 顺序 + 检查 `app.js` 含对应模板片段标记）。
8. 分类页：`<body` 含 `data-prefix="../"`，首页 `<body` 含 `data-prefix=""`；分页同样 30 条上限但计数基于该分类总数；分类页显示当前分类标识并隐藏锁定维度的冗余下拉（用外层 `<div class="field" data-field="line" hidden>` 之类保留 `id="line"`）。
9. 表格包裹：`sources.html`、`updates.html` 有 `class="table-wrap"`；`about.html` 有 `class="prose"`。
步骤：写测试 → `python -m unittest tests.test_build -v` 红 → 实现 `build.py` → 全量 Python 测试绿 → commit。

## Task 3: style.css Bento 双主题与双布局
实现全部设计令牌（`:root` 与 `:root[data-theme="dark"]` 及无 JS 时 `@media (prefers-color-scheme: dark)` 兜底），`.shell`、顶栏、主题分段控件、Bento 磁贴（桌面非对称跨列）、筛选面板、排序胶囊、视图切换、卡片网格（3→2→1）、`#list.view-list` 横向紧凑卡片、已看态（`.card.is-seen`、`.seen-badge`）、load-more 按钮、表格卡片化、移动端无横向溢出、44px 触控、`focus-visible`、`prefers-reduced-motion`。确保 `.price-note` 选择器存在。同步更新 `test_controls_and_assets` 若需要的资源断言（保持原断言通过）。commit。

## Task 4: app.js 完整交互重写
实现规格全部交互；本地 `localStorage` 安全封装 `storeGet/storeSet`；`card(o)` 与 `build.py` `card_html` 输出同构；`#list` 事件委托标记已看并立即更新 `.is-seen` 与 `.seen-badge.hidden`（若 `hideSeen` 开启则重算当前切片）；`load()` 用 `document.body.dataset.prefix || ""` 拉数据、默认状态首屏 ID 一致则不重写 `innerHTML`；load-more 只 `insertAdjacentHTML("beforeend", …)` 追加增量；`storage`/`pageshow`/`matchMedia` 监听；回到顶部浮动按钮。
在 `tests/test_build.py` 增加对 `app.js` 关键逻辑标识的静态守卫（`PAGE_SIZE`、`beforeend`、`aym_seen_v1`、`aym_theme`、`data/offers.json` 使用 `prefix` 拼接等），先红后绿。commit。

## Task 5: 全量测试 + 无头 Chrome 真实浏览器验收与视觉走查
- 运行 `python -m unittest discover -s tests` 与 `node --test tests/test_filter.mjs`。
- 编写并运行 `tests/e2e_browser.mjs`（Node 内置 `http` 静态服务 `site/` + 启动 `chrome.exe --headless=new --remote-debugging-port=0 --user-data-dir=<tmp>`，读取 `DevToolsActivePort` 文件获取端口，原生 WebSocket CDP 驱动，无需 npm 安装）：
  - 首页/分类页零 4xx/5xx 响应与零未捕获 JS 异常。
  - 初始 30 条 → 点查看更多 60 条且前 30 个 `data-id` 完全不变 → 价格升序/降序/免费优先排序正确且重置回 30 → 网格/列表切换且刷新后保持 → 浅色/深色切换计算样式改变且刷新保持 → 点击源站链接后卡片 `.is-seen`、变淡、徽章显示、刷新后仍在（关闭新开的 tab）→ 隐藏已看生效 → 清除已看恢复 → 分类页 48 条分页至 48 且排序正常、导航 `../index.html` 正确 → 手机 390px 宽度 `scrollWidth <= innerWidth`。
  - 截图保存到 `.superpowers/ui-shots/`（浅色网格、深色网格、列表视图、已看状态、移动端、分类页），用 `read_image` 逐张目检审美，不满意则迭代 CSS 后重跑。

## Task 6: 上线与线上核验
- `git status` 确认只包含预期文件（不动 `data/*.json` 报价数据）。
- `git pull --rebase origin main` → `git push origin main`。
- `gh run list --workflow=deploy-pages.yml --limit 1` 取最新 run → `gh run watch <id> --exit-status`。
- 请求 `https://waitaoxiao985.github.io/ai-yangmao/` 与 `c/chatgpt.html` 确认含新结构、CSS/JS 返回 200、首屏卡片 30 条；用无头 Chrome 直接打开线上 URL 复验主题切换、分页、已看与移动端无横向溢出。
