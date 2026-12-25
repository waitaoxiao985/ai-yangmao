# ai-yangmao · AI 订阅羊毛与优惠比价站

[![deploy-pages](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/deploy-pages.yml)
[![daily-fallback](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/daily-fallback.yml/badge.svg)](https://github.com/waitaoxiao985/ai-yangmao/actions/workflows/daily-fallback.yml)

自动聚合 **Gemini、ChatGPT、Claude、Grok、Cursor、Antigravity** 等 AI 订阅的公开低价与免费渠道，标注风险等级与库存核验结果，**免注册、无后端、点开即看，交易跳转源站完成**。

## [→ 立即访问在线站点](https://waitaoxiao985.github.io/ai-yangmao/)

---

## 界面预览

| 浅色模式（Bento 卡片网格） | 深色模式（跟随系统或手动切换） |
| :---: | :---: |
| ![浅色模式](docs/images/preview-light.webp) | ![深色模式](docs/images/preview-dark.webp) |

**「已看过」标记**：点过源站链接的卡片原位保留，打上醒目的「已看过」印章并弱化样式，和没看过的报价一眼区分。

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
- **多维组合筛选 + 实时搜索**：支持按产品线快捷胶囊、产品线/羊毛类型/风险等级/价格区间下拉、关键词（标题、卖家、标签）与「显示归档」开关叠加筛选，全部本地毫秒级完成。

### 「已看过」反馈（纯本地、零追踪）
- 点击卡片内任意源站链接，立即在当前浏览器标记为已看，原位弱化显示并盖章。
- 提供 **「隐藏已看」** 开关与 **「清除已看」** 按钮；支持多标签页 `storage` 事件实时同步与浏览器后退 `bfcache` 状态恢复。
- 记录只存在访客自己的浏览器 `localStorage` 中，不上传任何服务器；换设备或清理缓存会重置。

### 信息透明度与固定链接
- **风险分级标注**：低 / 中 / 高风险独立色徽章；成品号、合租、镜像类展示高风险提示，提醒封号、售后与 ToS 风险。
- **库存核验标识**：对开启商家库存核验的来源，已核实在售的报价带 `现货已核` 标签。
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

1. **主采集**：本机 DSH 定时任务每天 **08:00（Asia/Shanghai）** 按 [docs/RUNBOOK.md](docs/RUNBOOK.md) 执行发现查询、固定源采集、库存与链接核验、提交并推送 `data/`。
2. **云端兜底**：GitHub Actions `daily-fallback.yml` 每天 **UTC 04:00（北京时间 12:00）**（及手动 `workflow_dispatch`）运行 `python scripts/collect.py --sources-only --if-stale` 补充固定源过期数据，有变更则提交推送。
3. **自动构建发布**：任何推送到 `main` 分支的提交都会触发 `deploy-pages.yml` → 运行纯标准库 `python scripts/build.py` 生成 `site/` → 自动发布到 **GitHub Pages**。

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

若需要运行采集脚本或链接检查：
```bash
pip install lxml
python scripts/collect.py --sources-only --if-stale   # 可选：会真实请求源站补采，非 dry-run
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
E2E 会在本地 `/ai-yangmao/` 子路径起静态服务，用 CDP 真实鼠标点击验证：30 条首屏、追加加载不重绘节点、跨页全局价格有序、深色/浅色持久化、已看印章/隐藏已看/清除已看、分类页零 404、移动端无横向溢出，并在 `.superpowers/ui-shots/` 输出截图。

---

## 目录结构

```text
.
├── data/                       # 唯一数据源：offers.json / sources.json / meta.json
├── scripts/
│   ├── collect.py              # 采集主流程与 CLI（--sources-only / --if-stale 等）
│   ├── adapters.py             # 各源站解析适配器、价格与分类推断
│   ├── stockcheck.py           # 商家级库存核验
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
└── .github/workflows/          # deploy-pages.yml（发布）/ daily-fallback.yml（兜底采集）
```

---

## 前端二次开发维护契约（重要）

改 UI 时请守住以下约束，均有自动化测试或 E2E 把关，避免回归旧问题：

1. **卡片模板必须逐字同构**：`scripts/build.py` 的 `card_html()` 与 `scripts/assets/app.js` 的 `card()` 输出必须完全一致（无换行、同属性顺序、同 `esc` 转义口径）。E2E 会比较服务端卡片与 JS 重绘卡片的 `outerHTML` 字符串，确保首屏 hydration 不“变脸”、不重绘 DOM。
2. **保留测试依赖的 DOM 契约**：
   - `<main id="list">` 必须以精确字符串出现在生成 HTML 中（不加额外属性）；网格/列表切换通过 JS 给 `#list` 加 `view-list` 类实现。
   - 保留 `#q`、`#line`、`#type`、`#risk`、`#band`、`#sort`、`#archived`、`#count` 元素 id。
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

---

## 风险与免责声明

> 本站仅聚合公开报价信息并跳转源站交易；不销售、不收款、不代发账号；与 Google/OpenAI/Anthropic 等官方无关联；价格以源站实时为准；请自行判断风险。

> 成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。

---

## 许可证

- 代码采用 [MIT License](LICENSE) 开源。
- `data/` 中聚合的报价、商品名称、商家信息等内容其权利归各原始来源网站与商家所有，本仓库仅作公开信息索引与自动化聚合示例。
