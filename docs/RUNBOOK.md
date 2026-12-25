# RUNBOOK — ai-yangmao 每日采集操作手册

供每日 08:00（Asia/Shanghai）DSH 定时任务（target=new 的新会话 agent）使用。
工作目录：`E:\Auto_business`（git 分支 main，远端 github.com/waitaoxiao985/ai-yangmao）。
站点：https://waitaoxiao985.github.io/ai-yangmao/

**预算：15–30 分钟。** 超时即停止扩大范围，收尾已完成步骤并按 ⑦ 汇报；未完成的记入 blocker/明日建议。

## 命令别名（每个新会话先定义）

```powershell
$py   = "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
$node = "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
```

以下命令均在 `E:\Auto_business` 下执行。

可选代理环境变量（仅当 ⓪ 自检中直连失败、代理可用时设置；collect.py 用 urllib，自动读取）：

```powershell
$env:HTTP_PROXY  = "http://127.0.0.1:7897"
$env:HTTPS_PROXY = "http://127.0.0.1:7897"
# 收尾时清除：Remove-Item Env:HTTP_PROXY, Env:HTTPS_PROXY -ErrorAction SilentlyContinue
```

## ⓪ 网络自检（必须的第一步）

直连或经代理 `127.0.0.1:7897` 至少一条路径返回 **HTTP 200** 才能继续；两条都失败 → **报告 blocker 并停止，不得编造数据**。

```powershell
# 直连探测（期望输出 200）
& $py -c "import urllib.request as u; print(u.build_opener(u.ProxyHandler({})).open('https://www.google.com/', timeout=15).status)"
# 直连失败再试代理（期望输出 200）
& $py -c "import urllib.request as u; print(u.build_opener(u.ProxyHandler({'https':'http://127.0.0.1:7897','http':'http://127.0.0.1:7897'})).open('https://www.google.com/', timeout=15).status)"
```

探测 URL 可换成任一固定源站；判据是 HTTP 200。仅代理可用时，先设置上面的代理环境变量再采集。

## ① 固定源采集

```powershell
& $py scripts/collect.py --data-dir data
```

- 内置 2s 限速、robots 检查、单源隔离（单源失败不影响其他源）。
- **失败源绝不清空数据**：采集失败保留既有 offers；`last_success` 只在成功时更新。任何情况下不得因采集失败而清空 `data/offers.json` 或删除既有报价。
- 云端兜底：`.github/workflows/daily-fallback.yml`（cron `0 4 * * *` UTC = 北京 12:00）跑 `collect.py --sources-only --if-stale`（当天已采过则跳过）+ build，仅当 data 有变化才提交。本机成功采集后兜底自动空转。

## ② 全网发现（每天 ≤5 个查询，轮换）

查询池（按日轮换：以一年中的第几天 mod 池长度取起点，顺序取 ≤5 个；用过的查询记入汇报，避免连续重复）：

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

## ③ 全网 offers

对高价值线索用 web_fetch 抓原页，核实**价格/库存/质保**后才写入（经 collect 适配器或 store.upsert），必须带 `source_url`。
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
& $py -m unittest discover -s tests -v      # Python 测试
& $node --test tests/test_filter.mjs        # 前端筛选测试
```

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
git pull --rebase origin main    # push 前必须 rebase，避免与云端兜底提交冲突
git push
```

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
- 发现查询（当日所用的 ≤5 个）；新登记源站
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
