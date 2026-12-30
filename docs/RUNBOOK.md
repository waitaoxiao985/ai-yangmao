# RUNBOOK — ai-yangmao 每日采集操作手册

供每日 **08:00（Asia/Shanghai）** 全量采集使用。
**主执行者：Muse 原生定时任务（自 2026-12-26 起彻底移交 Muse，约定任务名 `ai-yangmao-daily-collect`）。**
原 DSH 本机每日 08:00 定时任务已于 2026-12-26 删除；本机 DSH 仅在用户明确要求时手动补跑。
仓库远端：`github.com/waitaoxiao985/ai-yangmao`（git 分支 `main`）。
站点：https://waitaoxiao985.github.io/ai-yangmao/

**预算：15–30 分钟。** 超时即停止扩大范围，收尾已完成步骤并按 ⑦ 汇报；未完成的记入 blocker/明日建议。

## 执行环境与命令别名（先确认你在哪种环境）

### A. Muse 云端 Linux 沙箱（默认主跑）

- Muse 不在 Windows 本机：**不要使用** `C:\Users\...` 路径，也**不要设置** `127.0.0.1:7897` 代理（云端没有该代理端口）。
- **优先复用你现有的 `ai-yangmao` 工作区与已带推送凭据的 git remote**（你跑 2h 库存巡检用的那份克隆）。若需新克隆，使用你环境中已配置好推送凭据的 remote 地址；准备好后同步：
  ```bash
  cd <你的 ai-yangmao 仓库根目录>
  git checkout main
  git -c core.editor=true pull --rebase origin main
  python3 -c "import lxml" 2>/dev/null || pip install lxml
  ```
- 命令映射：下文 PowerShell 里的 `& $py ...` 对应 Muse 在仓库根目录执行 `python3 ...`；`& $node ...` 对应 `node ...`（若环境无 `node`，跳过该项测试并在 ⑦ 汇报注明，不因此阻断数据推送）。
- **海外 IP 与网络限制**：Muse 云端出口 IP 若在海外，部分国内源（如 `wzyp.cn`）可能超时/403/拒连。单源失败由 `collect.py` 自动隔离并保留旧数据；**绝不手工清空 `data/offers.json`、绝不因失败源删旧报价、绝不手工清除 `unlisted`**。若 ⓪ 网络自检失败，或海外 IP 导致固定源大面积失败、无法产出可信更新，**如实报告 blocker 并停止，不得编造数据**（留给本机手动补跑或后续重试）。
- **串行与 git 纪律**：Muse 同时负责 2h 库存巡检，**同一工作区内不要并发跑 `collect.py` 与 `stock_watch.py`**（避免同时写 `data/`）。提交身份沿用 Muse 现有配置（`6Ssmallcoat26 <waitaoxiao985@gmail.com>`），提交信息用 `chore: daily collection YYYY-MM-DD (Muse)`。只 `git add data`（及本次明确改过的文档/脚本），**禁止 `git add -A`**；严禁 `git push --force`。

### B. 本机 Windows DSH 手动补跑（备用）

仅当用户在本机 DSH 会话明确要求补跑时使用。工作目录 `E:\Auto_business`，以下命令均在此目录执行：

```powershell
$py   = "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
$node = "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
```

可选代理环境变量（仅本机直连失败、代理可用时设置；collect.py 用 urllib，自动读取）：

```powershell
$env:HTTP_PROXY  = "http://127.0.0.1:7897"
$env:HTTPS_PROXY = "http://127.0.0.1:7897"
# 收尾时清除：Remove-Item Env:HTTP_PROXY, Env:HTTPS_PROXY -ErrorAction SilentlyContinue
```

## ⓪ 网络自检（必须的第一步）

本机：直连或经代理 `127.0.0.1:7897` 至少一条路径可用；Muse 云端：直连可用（无本地代理）。
判据：**collect.fetch 不抛异常（源站真实可达）**。用采集器自己的 fetch（同 UA + 2s 限速）探测固定源站，不要探测 google.com——google 直连被 GFW 阻断、代理节点可能已死而源站实际可达，bot-UA 探测 google/jiayl 会误阻断。
自检失败（Muse 直连失败 / 本机直连+代理均失败）→ **报告 blocker 并停止，不得编造数据**。

```powershell
# 本机直连（期望输出 OK；抛异常即失败；失败再设代理 env 后重跑同一条命令）
& $py -c "import sys; sys.path.insert(0,'scripts'); import collect; collect.fetch('https://jiayl.cc/'); print('OK')"
```

```bash
# Muse 云端 Linux 直连（期望输出 OK）
python3 -c "import sys; sys.path.insert(0,'scripts'); import collect; collect.fetch('https://jiayl.cc/'); print('OK')"
```

本机仅代理可用时，先设置上面的代理环境变量再采集。

## ① 固定源采集

```powershell
git pull --rebase origin main    # 避免基于过期数据采集、减少 ⑥ rebase 冲突
& $py scripts/collect.py --data-dir data
```

- 内置 2s 限速、robots 检查、单源隔离（单源失败不影响其他源）。
- **失败源绝不清空数据**：采集/网络/库存接口失败（`meta.sources[key].error` 非空）一律保留既有 offers，`last_success` 只在成功时更新；任何情况下不得因采集失败而清空 `data/offers.json` 或删除既有报价。**唯一例外**：实时货源核验**成功完成**（`error is None`）的来源，不在本轮「确认有货」结果里的旧报价会被立即下架移除（见 `last_changes.pruned` / `meta.stock_reports`）——这是正常清货，不是采集失败，严禁手工把这些无货旧商品恢复回去。
- **jiayl（价引力）严格现货口径（2026-12-25 起，详见 `docs/jiayl-stock-audit-2026-12-25.md`）**：
  - 只采集 `#obl`「参与排名」报价；`#exl`「不参与排名的报价」（缺货 / 超过有效期未核验 / 费用未知 / 同店更贵 SKU）与赞助位一律不收录；无 `/go/` 商品链接的行不收录。
  - 每条候选必须经 `scripts/stockcheck.py` 跟随跳转并查询商家公开接口确认「商品存在且库存非售罄」后才上架（卡片带 `现货已核` 标签，链接直达商家商品页）。未支持库存核验的其他商家域名不上架。
  - **条数为个位数（甚至 0 条）是正常现象**，不要拿旧的 `jiayl≈185` 当基准去「修回来」。若所有候选都因网络异常未核实到库存，会记 `stock-check-unreachable` 并保留旧数据（不刷新 `last_seen`）。
- **ai_melody（April-Melody-AI，异次元发卡）口径（2026-12-25 起）**：链接直达真实商品页 `https://ai-melody.shop/item/<id>`（旧版猜测的 `#commodity-<id>` 只是哈希锚点、点了会落在首页，已彻底废弃）；适配器剔除已售罄（`stock_state=0` / `stock='已售罄'`）、停售（`status=0`）、隐藏（`hide=1`）与无 id 商品，`即将售罄`（`stock_state=1`）商家页面仍有现货（`is_stock=true`）故保留；同时开启 `verify_stock` 按目录 API 复核库存并在核验成功时立即清退下架项（卡片带 `现货已核`）；`deal_type`/`delivery` 按标题+tags 分类，不再向用户展示「类型待人工核对」。
  - 如需只复核 jiayl 而不重采其他源：`& $py scripts/collect.py --data-dir data --sources-only --only jiayl`，随后照常 `& $py scripts/build.py`（`--only` 不会影响 `sources.json`/`meta.sources` 中其他来源，也不会因 `--if-stale` 跳过）。
- **source_url 死链防护（`scripts/linkcheck.py`，2026-12-25 起）**：6 个 discovered 源开启 `verify_links`，采集后按 URL 去重复核可达性；仅 HTTP 404/410 判「确认失效」并立即剔除（含既有报价的过期 URL），403/429/5xx/超时等「未能核实」保留，不因网络波动错杀。结果记入 `meta.link_reports`。XYAI 价格页「去入口站购买」旧路径（`/subscribe`、`/vibe-code/dashboard` 实测 404/403）已由 `normalize_source_url` 规范到入口站哈希路由 `https://new.xychatai.com/pastel/#/...`，旧 URL 报价在刷新时清退。
- 云端兜底：`.github/workflows/daily-fallback.yml`（cron `17 4 * * *` UTC = 北京 12:17，避开整点调度拥堵；GitHub cron 高峰期仍可能延迟数十分钟至数小时）跑 `collect.py --sources-only --if-stale`（当天 `last_collect_date_cn` 已是今天则跳过）+ build，仅当 data 有变化才提交。当天已成功采集后兜底自动空转。

## ② 全网发现（每天 3–5 个查询，轮换）

查询池（按日轮换：以一年中的第几天 mod 池长度取起点，顺序取 3–5 个；用过的查询记入汇报，避免连续重复）：

1. "Gemini Pro 代充 卡密"
2. "ChatGPT Plus 合租 价格"
3. "Claude Pro 订阅 优惠"
4. "Antigravity 订阅 低价"
5. "Cursor Pro 卡密"
6. "Grok SuperGrok 订阅"
7. "Midjourney 合租 代充"
8. "AI 订阅 比价"

新源评估三条件：**可访问**（HTTP 200、robots 允许）、**价格可解析**、**风险可标注**。
达标 → 登记 `data/sources.json`（`tier: "discovered"`，adapter 选现有；确需新适配器才改 `scripts/collect.py` 并跑测试）。不达标只记入汇报，不登记。

### 候选池（2026-12-25 全网发现探测；证据见 `.superpowers/sdd/2026-12-25-ai-yangmao/discovery/report.md`）
- **已接入（discovered）**：aiapiprice.com/channels、gpthubs.net/mirror+/recharge、my-gpt.net/plans+/gemini、xychatai.com/pricing。
- **被阻断，每日不必重复探测**（直连+代理均失败）：shuita.xyz 403、aiprice.club 406、openprice.club TLS EOF、galaxyshare.top TLS EOF、coolai.dev 526。
- **可达但 JS shell 无公开目录，暂不接入**：nf.video（银河录像局）、universalbus.cn（环球巴士）、metshop.cn（蜜糖商店）。
- **暂缓**：gamsgo.com（本机商品页可达，但需逐商品 URL 注册 + CF IP 段拦截）。
- 每日发现查询聚焦候选池之外的**新渠道**；被阻断站若状态变化（开放目录/robots 许可/用户提供账号）再按三判据重评。

## ③ 全网 offers

对高价值线索用网页抓取工具（本机 DSH 用 `web_fetch`，Muse 用其自带网页抓取工具或 `collect.fetch`）抓原页，核实**价格/库存/质保**后才写入（经 collect 适配器或 store.upsert），必须带 `source_url`。
**不得编造**价格、库存、质保；核实不了的线索不入库，只记入汇报。

## ④ 风险标注规则

按 `deal_type` 默认映射（`store.RISK_BY_TYPE`），拿不准就高不就低：

| risk | deal_type | 徽章文案（逐字，store.RISK_LABELS） |
|---|---|---|
| low | official_trial / official_discount / promo_code | 低风险·官方渠道 |
| medium | recharge / card_key | 中风险·依赖商家质保 |
| high | finished_account / shared_account / mirror_relay | 高风险·封号/售后/ToS |

high 卡片由 build 自动附注："成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。"
全站 footer 免责声明逐字保留，不得改动。

## ⑤ 生成与本地预览

```powershell
& $py scripts/build.py          # 生成 site/，容忍空 offers
& $py -m unittest discover -s tests -v      # Python 测试（期望全部 OK，含 jiayl/ai_melody 现货核验测试）
& $node --test tests/test_filter.mjs        # 前端筛选测试
```

Muse 云端等价命令：

```bash
python3 scripts/build.py
python3 -m unittest discover -s tests
command -v node >/dev/null && node --test tests/test_filter.mjs || echo "skip node test (node not installed)"
```

若测试全过、随后又有并发 stock-watch 推入新提交导致 `pull --rebase` 重放本提交，rebase 成功且 `python3 scripts/build.py` 预检通过即可推送。

可选本地预览：`& $py -m http.server 8000 --directory site`
**Windows 注意**：`job_kill` 可能只杀外壳，python http.server 子进程会残留成孤儿继续占用端口。停止后必须验证端口已释放：

```powershell
Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue   # 无输出 = 已释放
# 若有残留：Stop-Process -Id <对应 OwningProcess>
```

## ⑥ 提交与推送

```powershell
git add data                     # 若修订了本手册，一并 add docs/RUNBOOK.md
git commit -m "chore: daily collection YYYY-MM-DD"
git -c core.editor=true pull --rebase origin main   # push 前必须 rebase，避免与 stock-watch / 云端兜底提交冲突
git push
```

Muse 云端等价流程（与 2h 巡检提交错开，non-fast-forward 或 rebase 冲突时安全重试最多 3 次；冲突无法干净解决时 `git rebase --abort` 前先用 `git status` 确认，宁可放弃本次推送并如实汇报，绝不 `--force`）：

```bash
git add data    # 只加本次明确改过的文件，禁止 git add -A
if ! git diff --cached --quiet; then
  git commit -m "chore: daily collection $(TZ=Asia/Shanghai date +%F) (Muse)"
fi
git -c core.editor=true pull --rebase origin main
git push
```

若 push 报 non-fast-forward：重新 `git -c core.editor=true pull --rebase origin main` 后再 `git push`；若 rebase 出现 `data/` 冲突且无法自动合并，安全处理（`git rebase --abort`）后重新基于最新 `origin/main` 跑采集或按 id 合并保留双方 `stock_*`/`unlisted` 字段，绝不强行覆盖远端库存巡检结果。

下文 `gh` 验证仅在本机已登录 `gh` 时适用；Muse 若未安装/未登录 `gh`，改用 `git ls-remote origin main` 确认远端已包含自己的提交，并用 `https://waitaoxiao985.github.io/ai-yangmao/` 或 GitHub 公开 API 检查 Pages 状态，在汇报中注明 deploy run 未能直接查询（不因此判任务失败）。

push 到 main 触发 `deploy-pages`（云端 pip install lxml → build → 发布 Pages）。验证：

```powershell
$rid = (gh run list --workflow=deploy-pages.yml --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch $rid --exit-status
gh api repos/waitaoxiao985/ai-yangmao/pages --jq .html_url
```

## ⑦ 汇报格式（每日摘要）

- 日期 / 实际耗时（预算 15–30 分钟）
- 网络自检：直连 / 代理结果
- 各固定源成功/失败（失败原因）
- 新增 offers / 价格变动 / 疑似下架（stale）
- 发现查询（当日所用的 3–5 个）；新登记源站
- 风险标注摘要（low/medium/high 计数）
- commit hash、deploy run id + conclusion、站点 URL
- blockers 与明日建议

## 数据与文档纪律

- **不得编造数据**：一切价格/库存/质保来自核实过的源页；网络自检失败即停。
- **失败源绝不清空数据**。
- **read 工具对 `.superpowers` 草稿文档的视图可能过期/截断**：信任前用 python 读字节并核对 sha256：

```powershell
& $py -c "import pathlib,hashlib;p=pathlib.Path(r'<文件绝对路径>');b=p.read_bytes();print(hashlib.sha256(b).hexdigest());print(b.decode('utf-8'))"
# 控制台 GBK 编码报错时：先 $env:PYTHONIOENCODING='utf-8'，并改用 sys.stdout.buffer.write(b) 输出
```

- 本手册由每日 agent 在实践中按需修订，随当日 data 一起提交。


## 附：每 2 小时库存与在架巡检（`stock_watch.py` Muse 定时任务 + 云端看门狗）

自 2026-12-25 起，库存与在架每 2 小时自动巡检（Muse 定时任务 `ai-yangmao-stock-watch-2h` 主跑，GitHub Actions `stock-watch.yml` 看门狗兜底）：

- **Muse 主跑**：每 2 小时在云端克隆仓库运行巡检（防重入、先 `git pull --rebase`、跑 `stock_watch.py` + `build.py` 预检后只提交推送 `data/offers.json` 与 `data/meta.json`，冲突安全放弃不强推）。
- **云端看门狗**：偶数小时 `:52` cron 触发并带 `--if-stale-minutes 150`：2.5 小时内更新过则跳过；主跑失联超 2.5 小时则云端接管尽力跑（海外 IP 对 `wzyp` 等源有拦截，只能部分连通，但绝不误删）。
- 每条 offer 的库存字段：`stock_kind` ∈ `exact/level/listed/out`、`stock_qty`、`stock_text`、`stock_checked_at`、`stock_unverified`；确认下架为 `unlisted=True` + `delist_reason`（`status="archived"` 移出主列表，勾选「显示归档/已下架」可查）。
- **每日采集 agent 注意**：
  - `store.upsert_offers` 已保护 `unlisted=True` 不被聚合页缓存拉回 `active`，也不冲掉 `stock_*` 字段。**不要手工清除 `unlisted`**——复活只能由 `stock_watch.py` 在源站确认补货后自动完成。
  - `meta.json` 中 `last_stock_watch_iso` 与 `stock_watch_summary` 是库存巡检专用字段，与 `last_collect_iso`（每日价格采集时间）互不覆盖。
  - 手动立即触发一次巡检：云端强制触发 `gh workflow run stock-watch.yml`（云端手动默认强制跑，受海外 IP 连通率限制）。


### wzyp 止血与 16688 重试（2026-12-30）
- **wzyp 停收新增**：阿里云 WAF 拦云端 IP，云端查不到 wzyp 库存（59 条全未核实）。`collect.py` 的 `drop_new_wzyp_offers` 在 upsert 前丢弃 wzyp 新增商品（计数记 `last_changes.wzyp_new_dropped`）；已有条目按 URL 对齐继续更新价格、保留未核实标记。已有 59 条靠本机脚本核验：涛涛在国内电脑仓库根目录跑 `python scripts/wzyp_local_check.py --push`（纯标准库、直连不走代理、连续 4 条全失败自动停且不写数据），说明见 `docs/wzyp-local-check.md`。不要试图绕 WAF/验证码，不要拿 aiapiprice 在架冒充库存核实。
- **16688 多重试**：接口偶发 Cloudflare 522（成功率约四成）。`stock_watch.py` 商品详情与店铺列表单独重试 3 次、退避 3/6/9 秒、主机最小间隔 1 秒；重试受预算闸限制（详情重试只在整轮前 60% 时间内、店铺前 75%），防止饿死其他源。整轮预算仍 600 秒。

### 库存巡检字段与并发合并补充（2026-12-25 Pro 批次）
- `stock_watch.py` 默认**直连优先（绕过 HTTP_PROXY）+ 代理兜底**，并内置 `wzyp` 连续 4 次网络异常熔断与 10 分钟硬预算。
- 新增字段：`live_price`（源站接口实时售价）、`price_prev`（上次源站价，变动时更新）、`live_price_at`、`browse_url`（共享入口页的「定位套餐」锚点，不改 `source_url`/`id`）；存量 `duration` 为 unknown 时自动按标题/备注推断天卡/周卡/月卡等。
- 货不对板保护：实链商品名含「源码/工具链/协议机」而卡片标题不含，或档位倍率（如 10x vs 20x）明显冲突时，判 `mismatch` 移入归档（`unlisted=True`、`stock_text="链接商品不符"`、`delist_reason` 写明实售商品名）；下轮确认正常在架后自动复活。
- **并发合并保护**：`stock_watch.py` 在跨进程文件锁 `_data_file_lock` 内重读磁盘最新 `offers.json/meta.json` 按 id 合并库存字段，绝不整表覆盖并发采集的新价格/新增商品。`store.upsert_offers` 的 stale 年龄取 `max(last_seen, stock_checked_at日期)`，刚核验到库存的商品不会被误标「疑似下架」。
