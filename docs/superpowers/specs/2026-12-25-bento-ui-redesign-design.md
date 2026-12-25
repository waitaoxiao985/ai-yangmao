# AI 羊毛站 Bento 重构与交互升级设计（2026-12-25）

## 用户已拍板
1. **风格**：Bento 现代卡片风（大圆角模块、柔和层次、价格强对比，浅色/深色双精调）。
2. **布局**：网格 / 列表一键切换，默认网格（记忆在 localStorage `aym_view`）。
3. **已点卡片**：原位变淡 + 醒目「已看过」角标，不打乱排序；提供「隐藏已看」开关（默认关）和「清除已看」按钮。存本浏览器 `localStorage`（key `aym_seen_v1`），纯静态无后端，换设备/清缓存重置。
4. **交付**：全部测试与真实浏览器验收通过后，直接 `git pull --rebase origin main && git push` 上线 GitHub Pages，并 `gh run watch` 确认部署成功。

## 默认决策（无需再问）
- 深浅色：「浅色 / 深色 / 跟随系统」三档，默认跟随系统；`<head>` 内联 bootstrap 脚本先设置 `document.documentElement.dataset.theme`（解析后的 `light`/`dark`）与 `dataset.themeMode`（用户选择），防 FOUC 闪屏；`auto` 模式下监听 `prefers-color-scheme` 变化实时跟随；localStorage key `aym_theme`。
- 分页：首屏服务端只渲染 30 条（`PAGE_SIZE = 30`），底部「查看更多」按钮每次**追加** 30 条（只 append 新 DOM，不重绘已有卡片、不跳动滚动位置），附状态文案「已显示 X / Y 条」；剩余 0 时按钮隐藏/禁用并显示「已全部加载」。筛选/搜索/排序/切换磁贴变更时重置回前 30 条。
- 首屏零闪动：页面加载后 JS 拉取 `${pagePrefix}data/offers.json` 仅用于内存筛选/计数，若默认视图前 30 条 ID 与服务端已渲染一致则**不重写 DOM**，只补齐已看状态、计数与按钮状态。分类页通过 `<body data-prefix="../">` 直接请求 `../data/offers.json`，消除 `/c/data/offers.json` 404。
- 价格排序：现有 `price_asc`/`price_desc` 保留在下拉 `#sort`（与胶囊按钮双向同步、保持测试兼容），新增 `free_first`；在筛选面板第一排做高可见度胶囊分段按钮：`最近更新 | 价格从低到高 | 价格从高到低 | 免费优先`（`data-sort` + `aria-pressed`）。

## 视觉与版式规范（依据 `frontend-design` + `ui-ux-pro-max`）
- **概念锚点**：「价格签 / 比价签」——电商折扣价签的灵敏感，非通用 SaaS 模板。品牌主色 Indigo `#4F46E5`（浅色文本/深色按钮 `#6366F1` 白字对比度达标），省钱/免费/现货信号用 Deal Emerald `#059669`；琥珀仅用于中风险、红仅用于高风险。
- **避免 AI 俗套**（遵循 frontend-design）：不用 `'A · B · C'` 中点串、不滥用 `'→'` 字符（外链用内联 SVG 小图标）、不用全大写 eyebrow、不全站一刀切圆角（面板 20px / 卡片 18px / 内层信息块 10px / 按钮 10px / 胶囊 999px）、不用统一大投影，仅交互反馈有动效（尊重 `prefers-reduced-motion`）。
- **统一容器**：全站 header / 主体 / footer 共用 `.shell`（`max-width: 1180px; margin: 0 auto; padding: 0 24px`）。筛选区改为 Bento 面板放在 `.shell` 内部、`<main id="list">` 外部上方（保留测试要求的精确字符串 `<main id="list">`，网格/列表切换用 JS `classList.toggle("view-list")`）。非吸顶多行大面板，避免遮挡半屏；右下角提供回到顶部浮动按钮。
- **首屏结构（首页）**：
  - 精简顶栏：SVG 价签 Logo + 站名、导航胶囊（当前页 `aria-current="page"` 高亮）、右侧三档主题切换按钮组（`data-theme-choice="light|auto|dark"`，带文字标签 + 图标）。
  - 紧凑品牌带 + 数据更新时间 pill（不做空洞营销大 hero）。
  - **Bento 快捷筛选磁贴（真实数据驱动计数，点击即筛选，再点取消）**：
    - `10 元以内`（`data-quick-band="le10"`，当前 20 条）
    - `现货已核`（`data-quick-verified="1"`，当前 24 条，对应 `tags` 含 `现货已核`）
    - `50 元以内`（`data-quick-band="le50"`，当前 45 条）
    - `band` 类磁贴互斥（radio 语义），`现货已核` 独立开关；桌面非对称栅格（5:4:3 比例跨列），平板 2+1，手机 1 列。
  - **筛选面板 Bento 卡**：
    - 行 1：搜索框 `#q` + 排序分段按钮组（4 个 `data-sort` 按钮）+ 视图切换（`data-view="grid"|"list"`）+ 视觉隐藏但保留在 DOM 并双向同步的 `<select id="sort">`（保证兼容与无 JS 兜底）。
    - 行 2：4 个带明确文字标签的下拉 `#line` / `#type` / `#risk` / `#band`（自定义 SVG 下拉箭头，44px 高触控友好）+ `#archived` 显示归档开关。分类页隐藏对应已锁定维度下拉，显示「当前分类：ChatGPT（回全站）」面包屑。
    - 行 3：产品线快捷筛选胶囊（`data-line-chip`，内联筛选不跳页，带实时数量，折行不截断；分类页则展示兄弟分类跳转链接）。
  - **结果工具条**：左侧 `#count`（如「共 120 条，当前显示 30 条」），右侧 `隐藏已看 (#hide-seen)` + `清除已看 (#clear-seen)`（显示已看数量，0 时禁用）+ 活跃筛选「一键重置」按钮（有筛选时可见）。
- **商品卡片（Python `card_html` 与 JS `card` 输出完全一致的结构和字段顺序）**：
  1. `<article class="card..." data-id="...">`
  2. `.card-top`：`.badges`（产品线徽章、类型徽章、风险色徽章、疑似下架/已归档徽章）+ 固定存在的 `<span class="badge seen-badge" hidden>已看过</span>`（JS 切换 hidden 与 `.is-seen`，不重建 DOM）
  3. `<h3 class="title">` 链接（`data-offer-link` 或靠事件委托识别卡内 `<a>`）
  4. `<p class="price[ free]">` 大字价格 + 可选 `<span class="price-note">`（Python 也补 `free` 类，修掉首屏免费价不变绿）
  5. `<ul class="meta">` 固定 4 项 2×2 网格：`卖家 / 质保 / 时长 / 交付`（空值统一 `—` / `未注明`，不再显示英文 `unknown`）
  6. `.tags`（有则渲染 `<span class="tag">`）与 `<p class="notes muted">`（有则渲染）
  7. 高风险时 `<p class="risk-note">`（Python/JS 同一位置）
  8. `.card-foot`：左侧 `来源：{source_name}` 安全链接，右侧 `{last_seen} 更新` + 明确的「去源站」CTA 链接按钮（带外链 SVG，`target="_blank" rel="noopener noreferrer"`，无危险 scheme 时降级纯文本）
  - **已看样式**：卡片 `opacity: .62`、虚线边框、 hover/focus-within 恢复到 `1` 方便复查；`.seen-badge` 用高对比实心灰绿胶囊打勾图标显示「已看过」，不受卡片整体变淡影响。
  - **列表视图**（`#list.view-list`）：单列，卡片变横向 grid：左侧徽章+标题+标签，中间 meta 横排，右侧大号价格 + CTA 按钮，notes/risk-note 单行截断。
- **其余页面**：`sources.html` / `updates.html` 表格外包 `<div class="table-wrap">`（移动端横向滚动不撑破页面）；`about.html` 用 Bento 内容卡分节；`categories_section` 保留测试断言原文本与 `href`，改成美观的标签云网格。

## 数据与可访问性
- 纯 vanilla JS（ES module）+ Python 标准库，零外部字体/CDN/框架依赖；系统字体栈 + `font-variant-numeric: tabular-nums` 对齐价格与计数。
- 所有交互按钮可键盘到达，`:focus-visible` 清晰描边；触控目标 ≥ 40px（移动端 ≥ 44px）；文字对比度 ≥ 4.5:1（muted 浅色用 `#475569`、深色用 `#94A3B8`）；尊重 `prefers-reduced-motion`；图标按钮均配 `aria-label` 或可见文字。
- `localStorage` 读写全部 `try/catch` 包裹，隐私模式/禁用存储时退回内存态不报错；监听 `storage` 与 `pageshow` 事件实现多标签页同步及后退 bfcache 恢复已看状态。
- 不在 HTML 内联全量 offers JSON（避免 archived/危险字符串破坏测试与增加首屏体积）。
