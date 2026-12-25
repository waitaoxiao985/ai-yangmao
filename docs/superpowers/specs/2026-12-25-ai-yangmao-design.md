# AI 羊毛聚合站（ai-yangmao）设计文档

日期：2026-12-25
状态：待用户批准
仓库：`waitaoxiao985/ai-yangmao`（公开）→ GitHub Pages
工作目录：`E:\Auto_business`

## 1. 目标与边界

做一个**无需注册、无后端、分类详细**的静态聚合站，收录 AI 订阅类"羊毛"商品（免费试用、官方优惠、直充、卡密、成品号、合租、镜像 relay、促销码），每日定时自动更新。

- 收录口径：**全量收录 + 风险分级标签**（用户已确认）。
- 采集源：5 个固定源站 + **全网发现**新源/新商品（用户已确认）。
  - parity.sirhao.top（品牌比价目录）
  - jiayl.cc（价引力，AI 订阅比价）
  - hh8.ai（打开为登录页 → 只采公开部分；如有账号另行补充）
  - suzhe.ai（苏哲AI 商店）
  - ai-melody.shop（卡密自助站）
- 本站只做：公开信息聚合、分类、比价、风险标注、**跳转源站交易**。不收款、不代发账号、不做任何账号欺诈类功能。
- 设计参考：jiayl.cc、aiapiprice.com（卡网比价雷达）的分类与呈现方式。

## 2. 架构（路线 C：本机主通道 + Actions 兜底）

```
源站(5) + 全网发现
        │  scripts/collect.py（适配器采集，规则化）
        │  + 本机 agent（全网发现/审核/风险标注，仅本机通道）
        ▼
data/offers.json  data/sources.json  data/meta.json
        │  scripts/build.py（纯静态生成，无框架）
        ▼
site/（index + 分类页 + 源站页 + 更新日志 + 免责声明）
        │  git push → GitHub Actions deploy-pages
        ▼
https://waitaoxiao985.github.io/ai-yangmao/
```

两条更新通道：

1. **本机主通道**：DSH 定时任务每天 08:00（Asia/Shanghai）开一个新会话，按 `docs/RUNBOOK.md` 执行：采集 → 全网发现 → 整理/标注 → 生成 → push。含 agent 判断力（发现新源、核对报价、写摘要）。
2. **云端兜底**：`.github/workflows/daily-fallback.yml`，cron `0 4 * * *`（北京 12:00）。先读 `data/meta.json`：若今日（北京日期）已更新则跳过；否则跑 `collect.py --sources-only`（仅 5 固定源、规则化）→ build → push。保证 PC 关机当天站点也不停更。云端不受本机代理 fake-ip 影响。

防冲突：兜底通道只在"今日未更新"时写数据；本机通道 push 前先 `git pull --rebase`。

## 3. 数据模型

`data/offers.json`：offer 数组，字段：

```json
{
  "id": "sha1(source|url|title)[:12]",
  "title": "Gemini Pro 成品号（不限地区）",
  "line": "gemini",
  "deal_type": "finished_account",
  "risk": "high",
  "price_cny": 38.5,
  "price_note": "含必付费用最低；未写时长",
  "duration": "unknown",
  "delivery": "商家提供成品账号",
  "seller": "小北Ai",
  "warranty": "未注明",
  "source": "jiayl",
  "source_url": "https://jiayl.cc/subscriptions/gemini-pro-any-account",
  "first_seen": "2026-12-25",
  "last_seen": "2026-12-25",
  "status": "active",
  "price_history": [{"date": "2026-12-25", "price": 38.5}],
  "tags": ["不限地区", "即时发账号"],
  "notes": ""
}
```

`data/sources.json`：源站登记（key、名称、URL、类型 comparison/shop/login_walled、tier=fixed/discovered、采集适配器名、最近成功时间、备注）。
`data/meta.json`：`last_collect_iso`、`last_collect_date_cn`、各源条数、失败源列表。

去重键：`source + source_url + 规范化标题`。同键再次出现只更新价格/last_seen；价格变化写入 price_history（保留最近 10 条）。
下架规则：3 天未见 → `status=stale`（页面标"疑似下架"）；7 天未见 → `archived`（默认隐藏，可开关显示）。

## 4. 分类体系（详细分类，多维筛选）

- **产品线 line**：gemini / chatgpt / claude / antigravity / cursor / grok / midjourney / api_relay / other
- **羊毛类型 deal_type**：official_trial（官方免费试用）/ official_discount（官方优惠·教育·地区价）/ recharge（直充）/ card_key（卡密）/ finished_account（成品号）/ shared_account（合租）/ mirror_relay（镜像 relay）/ promo_code（促销码）
- **风险 risk**：low（官方渠道）/ medium（直充·卡密：依赖商家质保）/ high（成品号·合租·镜像：封号/售后/ToS 风险）
- **价格带**：免费 / ≤10 / 10–50 / 50–100 / 100+
- **源站 source**：上述 5 源 + 发现源

页面：`index.html`（全量 + 客户端搜索/多维筛选/排序：价格升降、更新时间）；`c/<line>.html` 与 `c/<type>.html` 预渲染分类落地页；`sources.html`（源站清单与更新时间）；`updates.html`（每日更新日志：新增/降价/下架）；`about.html`（说明 + 免责声明）。
技术：纯 HTML/CSS/vanilla JS，无 CDN 依赖；数据以 `site/data/offers.json` 供客户端筛选。移动端自适应。

## 5. 风险标注与免责声明（合规底线）

- 每条 offer 显示风险徽章；high 风险卡片附一行提示："成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。"
- `about.html` 与全站 footer 免责声明：本站仅聚合公开报价信息并跳转源站；不销售、不收款、不代发；与任何官方（Google/OpenAI/Anthropic 等）无关联；价格以源站实时为准；用户自行判断风险。
- 采集礼仪：仅公开页面；限速 ≥2s/请求；遵守 robots.txt（Disallow 则跳过该源并记录）；不尝试登录/绕过付费墙（hh8 只采公开部分）。

## 6. 采集器设计（scripts/collect.py）

- Python 3 + requests + beautifulsoup4/lxml；每源一个适配器函数，注册表管理；单源失败隔离不影响其他源。
- comparison 源（jiayl/parity）：解析报价列表（标题/价格/交付/卖家/质保/链接）。
- shop 源（ai-melody/suzhe）：解析商品目录与分类。
- login_walled 源（hh8）：仅公开可见部分；无公开商品则记录"需登录"并跳过。
- 选择器在实施期网络打通后逐源标定；适配器带"结构变化"告警（解析到 0 条时标记源失败而非清空数据）。
- `--sources-only`：只跑固定源（供 Actions）；默认全量含 discovered 源。`--if-stale`：今日已更新则退出 0 不写。
- 全网发现（仅本机 agent 做，不写进 collect.py）：每日轮换搜索词（如 "ChatGPT Plus 卡密 低价"、"Gemini Pro 成品号 报价"、"Claude Pro 合租"、新卡网/比价站名），候选源必须有公开目录才登记进 sources.json（tier=discovered），并人工级核对首屏报价。

## 7. 自动化与部署

- 本机：`schedule_create`，RRULE `DTSTART;TZID=Asia/Shanghai:20261226T080000` + `FREQ=DAILY`，target=new；prompt 指向 `docs/RUNBOOK.md`（采集→发现→标注→build→pull rebase→push→写更新日志→汇报摘要）。预算 15–30 分钟/次。
- 云端：daily-fallback.yml（见 §2）+ deploy-pages.yml（push main → actions/deploy-pages 发布 site/）。
- 仓库初始化：`gh repo create ai-yangmao --public`；git 用户配置用 waitaoxiao985 + noreply 邮箱。
- 首次实施时手动跑一轮全量采集做种子数据（网络打通后）。

## 8. 验证清单

1. `collect.py` 对 5 源各产出 ≥0 条且失败源被记录（网络打通后）。
2. `build.py` 生成的页面本地预览（python http.server 后台 job）截图/读图确认：筛选、排序、风险徽章、免责声明、移动端。
3. push 后 `https://waitaoxiao985.github.io/ai-yangmao/` 返回 200 且含当日数据（shell HTTP 校验）。
4. Actions 兜底：手动 workflow_dispatch 一次验证"今日已更新则跳过"逻辑。
5. 定时任务：schedule_list 确认次日 08:00 排期存在。

## 9. 开放项（不阻塞设计批准）

- 用户需把 Clash DNS 改为 redir-host（或至少给 5 域加 fake-ip-filter）；**当前仍未生效**，采集验证在此之后。
- hh8.ai 若有账号可后续补充登录态采集（本次不做）。
- 全网发现的新域同样依赖 redir-host，故推荐全局改模式而非逐域白名单。
