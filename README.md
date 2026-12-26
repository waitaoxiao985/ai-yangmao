# ai-yangmao · AI 订阅羊毛与优惠比价站

[![deploy-pages](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/deploy-pages.yml)
[![daily-fallback](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/daily-fallback.yml/badge.svg)](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/daily-fallback.yml)
[![stock-watch](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/stock-watch.yml/badge.svg)](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/stock-watch.yml)

自动聚合 **Gemini、ChatGPT、Claude、Grok、Cursor、Antigravity** 等 AI 订阅的公开低价与免费渠道，标注风险等级与库存核验结果，**免注册、无后端、点开即看，交易跳转源站完成**。

## [→ 立即访问在线站点](https://waitaoxiao985.github.io/ai-yangmao/)

---

## 界面预览

| 浅色模式（Bento 卡片网格） | 深色模式（跟随系统或手动切换） |
| :---: | :---: |
| ![浅色模式](docs/images/preview-light.webp) | ![深色模式](docs/images/preview-dark.webp) |

**「已看过」标记**：点过源站链接的卡片原位保留，打上醒目的「已看过」印章并弱化样式，和没看过的报价一眼区分。

**Pro 找货工具：实时现价核对 + 收藏星 + 一键复制标题 + Toast 提示**：下图为巡检发现源站售价与挂牌不一致时亮出的琥珀色「现价」旗标。

![Pro 实时现价与收藏复制](docs/images/preview-pro.webp)

![已看卡片对比](docs/images/preview-seen.webp)

### 移动端适配

手机端快捷磁贴自动变为一排 3 个迷你卡片，筛选控件双排排布、按钮满足触控尺寸，表格页在卡片内横向滚动而不撑破屏幕。

<p align="center">
  <img src="docs/images/preview-mobile.webp" alt="移动端浅色模式" width="360">
</p>

---

## 功能特性

### 浏览与交互
- **浅色 / 深色 / 跟随系统**：三档外观切换，记忆偏好；`<head>` 内联防闪烁脚本在样式表加载前确定主题，打开网页不闪白。
- **渐进加载，拒绝一进站全刷**：首屏只输出 30 条报价，底部点击「查看更多」每次**只追加 30 条**（显示 `已显示 X / Y 条`），已有卡片 DOM 不被重建，滚动位置不跳动。
- **网格 / 列表双视图**：默认三列卡片网格（平板两列、手机单列），右上角一键切换为紧凑横向列表，布局偏好本地记忆。

### 找货与比价效率
- **显眼的价格排序胶囊**：`最近更新`、`价格从低到高`、`价格从高到低`、`免费优先` 直接放在筛选栏第一排，与下拉框双向同步；跨分页加载仍保持全局有序。
- **一键快捷筛选磁贴**：根据真实在售数据动态计数（如「10 元以内」「现货已核」「50 元以内」），点一下即筛、再点取消；手机端自动压缩为一排迷你磁贴。
- **多维组合筛选 + 实时搜索**：支持按产品线快捷胶囊、产品线/羊毛类型/风险等级/价格区间下拉、关键词与「显示归档/已下架」开关叠加筛选，全部本地毫秒级完成。搜索除标题/卖家/标签外，还支持**中文类型词**（如「卡密」「直充」「成品号」「合租」「镜像」）和产品线名。
- **⭐ 收藏夹（纯本地）**：点卡片右上角星标收藏心仪报价（金黄实心星，存 `localStorage` 跨标签同步），勾选「只看收藏」集中对比；「只看收藏」默认关闭，避免忘记取消导致以为商品变少。
- **一键复制标题 + 「定位套餐」直达锚点**：每张卡片底部复制按钮一键复制商品标题并弹出 Toast 提示，适合在源站搜索框粘贴直达；针对 `xychai`（34 条共享入口页）与 `mygpt` 等无单套餐独立购买 URL 的商品，卡片额外提供「**定位套餐**」链接，直接跳到官方定价页对应产品分组锚点（`#chatgpt`/`#claude` 等）或具体套餐卡片锚点（如 `gemini#gm-plan-pro`），方便核对价格。
- **筛选状态 URL 同步与分享**：搜索/筛选/排序/价格区间变化自动同步到地址栏 query（如 `?sort=price_asc&band=le10`），直接复制地址栏或点「**分享筛选**」即可把当前筛选结果发给别人（带参数打开自动还原，非法参数白名单忽略）。键盘快捷键：按 **`/`** 秒聚焦搜索框，搜索框内按 **`Esc`** 清空。

### 「已看过」反馈（纯本地、零追踪）
- 点击卡片内任意源站链接，立即在当前浏览器标记为已看，原位弱化显示并盖章。
- 提供 **「隐藏已看」** 开关与 **「清除已看」** 按钮；支持多标签页 `storage` 事件实时同步与浏览器后退 `bfcache` 状态恢复。
- 记录只存在访客自己的浏览器 `localStorage` 中，不上传任何服务器；换设备或清理缓存会重置。

### 每 2 小时库存与在架巡检（重点）
- **巡检频率（Muse 主跑 + 云端看门狗）**：**每 2 小时自动执行一次全量库存与在架核验**。一轮约 65~120 秒，不在用户点击网页时实时抓源站。
  - **云端看门狗兜底**：GitHub Actions `stock-watch.yml` 每 2 小时第 52 分钟以 `--if-stale-minutes 150` 醒来检查：若 `meta.last_stock_watch_iso` 距今不足 150 分钟（Muse 刚跑过），**秒退跳过、不发请求、不产生提交**；只有当超过 2.5 小时未更新时，云端才接管尽力巡检。也支持 `workflow_dispatch` 手动强制立即触发。
  - **直连优先传输（解决代理波动）**：脚本对国内发卡接口默认先走**绕过系统代理的直连**（`ProxyHandler({})` 直连 6 秒超时），直连网络异常才回退系统代理，避免代理节点波动导致国内源大面积超时。
  - **域名熔断与硬时间预算**：`wzyp` 连续 4 个商品网络超时即触发域名级熔断，剩余商品一次性保留未核实跳过（云端海外 IP 若被拦，一轮从空烧 5 分钟降到约 1 分钟）；整轮另有 10 分钟硬时间预算护栏和「0 明确答复不写盘」安全闸。
  - **并发写安全（文件锁 + 按 id 合并）**：写盘前通过跨进程文件锁保护读-改-写，并**重新读取磁盘最新 `data/` 按商品 id 合并库存字段**——不会用几分钟前的旧快照覆盖并发采集刚写入的新价格或新增商品；GitHub 云端工作流共用 `ai-yangmao-data-push` 并发组串行化，冲突重试 3 次仍失败则诚实报错退出，不伪装绿色成功。
- **库存分级如实展示（绝不编造件数）**——每张卡片价格正下方都有独立的库存状态行与核验时间：
  - 🟢 **绿色（精确件数）**：源站公开具体库存数字时写 **`库存 N 件`**（如 `库存 246 件`）；**≤10 件自动变琥珀色提醒库存紧张**。例如 `16688` 商家接口的 `stock_available_quantity`、已匹配店内的商品、`GPTHubs` 镜像卡页面的库存数。
  - 🔵 **靛蓝（源站库存等级）**：源站只公布库存等级时写源站等级（如 **`库存充足`**、**`库存非常多`**、**`库存一般`**）；**`即将售罄`** 用琥珀色突出（如 `ai_melody`，商家开启了 `inventory_hidden` 隐藏精确件数，不猜数字）。
  - ⚪ **灰色（未标库存数）**：源站只给「在架状态」或订阅套餐表时写 **`源站在售·未标库存数`**（例如 `wzyp` 商品接口 `status=1` 在架可下单但无公开件数、`xychai` 套餐列表在架等）；店铺内未精确定位到同款的写「源站收录在榜·库存待核」。
  - 🔴 **已下架 / 已售罄**：源站接口明确返回商品不存在、`商品未上架`、已售罄、或链接 404/410 时立即移出主列表。
- **核验时间透明**：正常显示 `核验 MM-DD HH:MM`，列表上方显示「库存最近巡检 X 分钟前」。遇到网络超时/403 风控/源站列表拉取失败等**未核实**情况，**保留上次库存结果和 `stock_checked_at`**，显示 `上次核验 MM-DD HH:MM` 或「库存暂未核实·下轮重试」，绝不因网络抖动误删商品。
- **下架归档与补货复活**：确认下架的商品打上 `unlisted` 标记移入归档（日常采集即使还在聚合页缓存里看到也不会错误拉回主列表）；勾选 **「显示归档/已下架」** 可查看，卡片附红色「下架原因」与核验时间；若后续巡检发现源站补货重新上架，自动复活回主列表。已看记录关联的卡片 `id` 在链接升级后保持不变。
- **直达链接升级**：原本只跳 `16688` 店铺首页的收录项，一旦在店铺商品列表里唯一匹配到具体商品，自动把跳转链接升级为直达 `/goods/<goods_no>` 商品详情页。

- **源站实时售价核对与涨跌提示**：2 小时巡检直接从商家接口取回源站当前售价（`live_price`）并与上次源站价对比：
  - 当源站实时价与列表挂牌价不一致（≥¥0.01）时，价格签旁亮琥珀色 **`现价 ¥xx.xx`** 旗标（悬停可看挂牌原价对照），防止因上游缓存价过时多花钱或错过低价；
  - 当源站价较上次巡检下降/上涨时亮绿色「源站降价」/ 红色「源站涨价」标签（`price_prev` 记录上次价，只在源站接口明确返回新价时更新）。
- **巡检实时动态情报条与动态页**：首页筛选区下方有原生 `<details>`「巡检动态」折叠条（无 JS 也能展开），显示最近下架、补货复活、源站涨跌与库存告急事件；`updates.html` 同步展示「库存巡检动态（每 2 小时）」完整表格，不会再出现「刚下架商品却显示今日无变动」。

### 信息透明度与固定链接
- **风险分级标注**：低 / 中 / 高风险独立色徽章；成品号、合租、镜像类展示高风险提示，提醒封号、售后与 ToS 风险。
- **报价时效管理**：超过 3 天未复核标「疑似下架」，超过 7 天未复核自动归档（默认隐藏，可勾选查看），价格历史最多保留 10 条。
- **可收藏的分类页**：每个有非归档报价的产品线（如 `c/chatgpt.html`）和羊毛类型（如 `c/finished_account.html`）都有独立静态页，分类页内筛选与排序自动锁定在对应维度。

---

## 数据源与采集策略

当前登记 **11 个公开来源**（覆盖比价站、卡网商店、登录墙渠道）。报价数量随每日采集动态变化，下列为当前快照：

| 来源 | 类型 | 接入层级 | 库存核验 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| [价引力 jiayl](https://jiayl.cc/) | 比价站 | 固定源 `fixed` | ✅ 开启 | 只采非赞助 `#obl` 商品，商家级接口核实有货 |
| [April-Melody-AI](https://ai-melody.shop/) | 商店 | 固定源 `fixed` | ✅ 开启 | 商品详情库存核实（真实 `/item/<id>` 页） |
| [AI API Price](https://aiapiprice.com/) | 比价站 | 发现源 `discovered` | 源站口径 | 渠道价格聚合，带脏备注展示清洗与周边黑名单 |
| [GPTHubs 镜像](https://gpthubs.net/mirror) / [代充](https://gpthubs.net/recharge) | 商店 | 发现源 `discovered` | 源站口径 | 镜像与代充双频道 |
| [MY-GPT 代充](http://my-gpt.net/plans) / [Gemini](http://my-gpt.net/gemini) | 商店 | 发现源 `discovered` | 源站口径 | 套餐与 Gemini 专页 |
| [XYAI 镜像](https://www.xychatai.com/pricing) | 商店 | 发现源 `discovered` | 源站口径 | 死链剔除与规范入口链接 |
| Parity 目录 / 苏哲AI / hh8 | 目录 / 商店 / 登录墙 | 固定源 `fixed` | — | 因 robots 限制、403 或 TLS 异常暂缓抓取；**失败源绝不清空数据** |

### 采集纪律（不可妥协）
- **公开、克制**：每日一次，请求限速 `≥ 2s`，遵守各源站 `robots.txt`，不登录、不绕付费墙、不模拟下单。
- **UA 透明披露**：采集使用模拟浏览器 User-Agent 以通过源站 bot 过滤，并在站内「关于」页公开说明。
- **失败安全**：接口整体异常时保留旧数据，绝不用空结果覆盖已有报价；单个来源失败只影响该来源，不影响整站更新。
- **核验与死链治理**：
  - `stockcheck.py`：对开启 `verify_stock` 的来源做商家级库存核验，核验成功但未确认有货的旧报价立即移除。
  - `linkcheck.py`：剔除确认死亡的链接（404/410），将旧入口 URL 规范化为源站现行路由。

---

## 自动化与部署架构

纯静态站点，无数据库、无服务器运维：

1. **每日全量采集（更新商品与价格）**：Muse 原生定时任务 `ai-yangmao-daily-collect` 每天 **08:00（Asia/Shanghai）** 主跑（2026-12-26 起由本机 DSH 彻底移交 Muse，原 DSH 每日 08:00 定时任务已删除，仅保留本机手动补跑），按 [docs/RUNBOOK.md](docs/RUNBOOK.md) 执行发现查询、固定源采集、库存与链接核验、提交并推送 `data/`。商品覆盖与报价价格以这层为准。
2. **每 2 小时库存与在架巡检（更新库存数字/等级与上下架状态）**：`scripts/stock_watch.py` 由 Muse 定时任务 `ai-yangmao-stock-watch-2h`（每 2 小时）主跑、GitHub Actions `stock-watch.yml`（偶数小时 `:52` 看门狗 `--if-stale-minutes 150`）兜底，支持 `gh workflow run stock-watch.yml` 手动触发：
   - 直连商家/发卡接口核实 `16688`（精确件数与售罄）、`wzyp`（上下架 `status`）、`ai_melody`（库存等级与售罄），并重抓列表型源核对在架；
   - 带 10 分钟硬时间预算护栏（超时预算用尽时剩余未查项保留上次结果收尾）与「0 成功答复不写盘」安全闸；
   - 有数据变更则提交推送（推送前 rebase；若与并发采集冲突则安全放弃本次推送、下一轮重算，绝不强行覆盖新数据）。
3. **云端日采兜底**：GitHub Actions `daily-fallback.yml` 每天 **UTC 04:17（北京时间 12:17，避开整点调度拥堵）** 运行 `python scripts/collect.py --sources-only --if-stale`：当天 `last_collect_date_cn` 已是今天则秒退跳过，否则补采固定源（仅作兜底；GitHub cron 高峰期可能延迟数十分钟至数小时）。
4. **自动构建发布**：任何推送到 `main` 分支的提交都会触发 `deploy-pages.yml` → 运行纯标准库 `python scripts/build.py` 生成 `site/` → 自动发布到 **GitHub Pages**（约 20–30 秒上线）。

`data/` 是唯一数据源；`site/` 为构建产物（已加入 `.gitignore`），不进入版本库。

---

## 本地开发与预览

### 环境要求
- **Python 3.12+**：`scripts/build.py` **仅用标准库**，零第三方依赖；只有运行采集器与完整测试才需要 `lxml`。
- **Node.js ≥ 22**：仅前端单元测试与浏览器端到端测试使用（原生 `node:test` + 内置 `WebSocket` 驱动 CDP，**无需 `npm install`**）。

### 构建与本地预览
```bash
python scripts/build.py
python -m http.server 8710 -d site
# 浏览器打开 http://127.0.0.1:8710/
```
> 本地预览根路径是 `/`，而线上 GitHub Pages 挂在 `/ai-yangmao/` 子路径下。前端已用相对路径与 `data-prefix` 处理子路径兼容；运行 E2E 时会自动在 `/ai-yangmao/` 子路径下挂载测试。

若需要手动跑库存巡检或补采（会真实请求源站，非 dry-run 需注明）：
```bash
pip install lxml
python scripts/stock_watch.py --dry-run   # 只读演练：打印核验汇总 JSON，绝不写 data/
python scripts/stock_watch.py            # 正式巡检一次库存与在架并写入 data/
python scripts/collect.py --sources-only --if-stale   # 可选：真实请求源站补采（当天已采会自动跳过）
```

### 运行测试
```bash
# 1. Python 单元测试（构建、XSS 转义、标签逐字同步、采集/库存/死链逻辑等）
python -m unittest discover -s tests

# 2. 前端筛选/排序/分页纯函数测试
node --test tests/test_filter.mjs

# 3. 真实无头浏览器端到端测试（自动找本机 Chrome / Edge，也可用 CHROME_PATH 指定）
python scripts/build.py
node tests/e2e_browser.mjs
```
E2E 会在本地 `/ai-yangmao/` 子路径起静态服务，用 CDP 真实鼠标点击验证：30 条首屏、SSR/JS 卡片 `outerHTML` 逐字一致、追加加载不重绘节点、跨页全局价格有序、深浅色持久化、已看/隐藏已看/清除已看、收藏星与只看收藏、复制标题剪贴板内容与 Toast、URL 参数同步与 `popstate` 不改写、`/` 与 `Esc` 快捷键、断网+隐藏已看保护首屏、分类页零 404、移动端无横向溢出，并在 `.superpowers/ui-shots/` 输出截图。

---

## 目录结构

```text
.
├── data/                       # 唯一数据源：offers.json / sources.json / meta.json
├── scripts/
│   ├── collect.py              # 采集主流程与 CLI（--sources-only / --if-stale 等）
│   ├── adapters.py             # 各源站解析适配器、价格与分类推断
│   ├── stockcheck.py           # 采集时商家级库存核验（jiayl / ai_melody）
│   ├── stock_watch.py          # 每 2 小时全量库存/在架巡检（状态机、店铺匹配、防误杀闸）
│   ├── linkcheck.py            # 死链检查与入口 URL 规范化
│   ├── store.py                # 标签口径、常量、阈值、合并与归档规则
│   ├── build.py                # 纯标准库静态站点生成器 → site/
│   └── assets/                 # 原生前端（无框架、无 CDN）
│       ├── app.js              # 主题、视图、筛选联动、增量分页、已看存储
│       ├── filter.js           # 纯函数：过滤、排序、分页切片、已看过滤
│       └── style.css           # Bento 浅色/深色设计令牌与响应式布局
├── tests/                      # Python unittest、filter 单测、无头 Chrome E2E
├── docs/
│   ├── RUNBOOK.md              # 每日采集操作手册（给定时任务 agent 用）
│   └── images/                 # README 预览图
└── .github/workflows/          # deploy-pages.yml（发布）/ stock-watch.yml（2h 巡检）/ daily-fallback.yml（日采兜底）
```

---

## 前端二次开发维护契约（重要）

改 UI 时请守住以下约束，均有自动化测试或 E2E 把关，避免回归旧问题：

1. **卡片模板必须逐字同构**：`scripts/build.py` 的 `card_html()` 与 `scripts/assets/app.js` 的 `card()` 输出必须完全一致（无换行、同属性顺序、同 `esc` 转义口径）。E2E 会比较服务端卡片与 JS 重绘卡片的 `outerHTML` 字符串，确保首屏 hydration 不“变脸”、不重绘 DOM。
2. **保留测试依赖的 DOM 契约**：
   - `<main id="list">` 必须以精确字符串出现在生成 HTML 中（不加额外属性）；网格/列表切换通过 JS 给 `#list` 加 `view-list` 类实现。
   - 卡片在 `.price` 后、`.meta` 前必须包含同构的 `.stock-row` 库存行（`stock_row_html` 与 `stockRowHtml` 同为纯字段函数，禁止在卡片模板内调用 `Date.now()` 等动态当前时间，否则会破坏 outerHTML 一致性断言）。
   - 保留 `#q`、`#line`、`#type`、`#risk`、`#band`、`#sort`、`#archived`、`#count`、`#stock-freshness` 元素 id。
   - `store.upsert_offers` 中 `unlisted=True`（确认下架/货不对板）的商品必须保持 `status="archived"`，只有 `stock_watch.py` 复核确认正常在架后才清除 `unlisted` 复活；日常采集不得冲掉已有 `stock_*`、`live_price`、`browse_url` 字段。
   - `stock_watch.py` 并发写盘必须在 `_data_file_lock` 锁内重读磁盘最新数据按 `id` 合并（见 `apply_to_base`），禁止在内存保留全量列表跑完网络后直接整表覆盖。
   - 额外卡片内元素位置契约：`.price` 包在 `.price-line` 内，价格旗标 `price_flag_html` 紧随其后；`.card-top` 内 `.top-actions` 包含 `seen-badge` 与 `data-fav-btn` 星标按钮；`card-foot` 内 `data-copy-btn` 位于 `去源站` 前。
   - 筛选面板放在 `.shell` 容器内、`<main id="list">` 外部上方，保证对齐。
3. **文案逐字同步**：`DISCLAIMER`、`HIGH_RISK_NOTE`、`RISK_LABELS`、`LINE_LABELS`、`TYPE_LABELS` 必须与 `scripts/store.py` 逐字一致（跨文件测试断言）。
4. **安全与可访问性**：外链仅放行 `http/https` 并带 `rel="noopener noreferrer" target="_blank"`；不在 HTML 中内联全量 offers JSON（避免归档数据进入首屏 HTML）；CSS 保留 `[hidden] { display: none !important; }` 防止 flex/badge 样式覆盖 `hidden` 属性。
5. **`localStorage` 键位一览**：

   | Key | 取值 | 含义 |
   | :--- | :--- | :--- |
   | `aym_theme` | `light` / `dark` / `auto` | 外观主题偏好（默认 `auto`） |
   | `aym_view` | `grid` / `list` | 列表布局偏好（默认 `grid`） |
   | `aym_seen_v1` | `{ [offerId]: timestamp }` JSON | 已点过的报价 id 与最近点击时间 |
   | `aym_hide_seen` | `"1"` / `"0"` | 「隐藏已看」开关状态 |
   | `aym_fav_v1` | `{ [offerId]: timestamp }` JSON | 「⭐ 收藏夹」收藏的报价 id（「只看收藏」过滤使用） |

---

## 风险与免责声明

> 本站仅聚合公开报价信息并跳转源站交易；不销售、不收款、不代发账号；与 Google/OpenAI/Anthropic 等官方无关联；价格以源站实时为准；请自行判断风险。

> 成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。

---

## 许可证

- 代码采用 [MIT License](LICENSE) 开源。
- `data/` 中聚合的报价、商品名称、商家信息等内容其权利归各原始来源网站与商家所有，本仓库仅作公开信息索引与自动化聚合示例。
