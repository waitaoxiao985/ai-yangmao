# 库存与在架 2 小时巡检设计（2026-12-25）

## 用户已拍板
1. **频率**：每 **2 小时**巡检一次全部在售商品的「是否还在」并更新库存信息（用户将原 30 分钟改为 2 小时）。
2. **库存栏展示**：按真实来源分级写清并附核验时间：
   - 源站公开精确件数 → `库存 N 件`（精确整数；`N ≤ 10` 用琥珀色「库存紧张」样式提示，不改动文案口径）；
   - 源站公开库存等级（ai_melody）→ `库存充足` / `库存非常多` / `库存一般` / `即将售罄`；
   - 源站不公开件数但确认在架 → `源站在售·未标库存数`（普通外链可达写 `源站可达·未标库存数`）；
   - 确认下架/缺货 → `已下架` / `已售罄`；
   - 核验时间：正常显示 `核验 MM-DD HH:MM`（由 `stock_checked_at` 字段纯函数格式化，保证 SSR 与 JS 卡片 outerHTML 逐字一致）；本轮未核实（网络超时/风控 403/5xx/列表首次未命中）保留上次成功结果，显示 `上次核验 MM-DD HH:MM`，卡片不瞎变、主列表不误删。
3. **确认下架处理**：立即设 `status="archived"` 并打 `unlisted=True` + `delist_reason` 移出主列表；勾选「显示归档/已下架」仍可查看（卡片显示「已下架」库存行 + 下架原因 + 核验时间）。若后续巡检发现补货重新在架，自动复活回主列表（`status="active"`, `unlisted=False`, `delist_reason` 清空）。已看记录 `o["id"]` 永远不因 URL 升级而改变。

## 核心防误杀铁律（与 RUNBOOK 一致）
- **网络超时 / SSL / 429 / 5xx / 非 JSON / 403 风控 = `unknown`（未核实）**：保留原 `status`、原 `stock_kind`/`stock_qty`/`stock_text`、原 `stock_checked_at`，只更新 `stock_attempt_at` 并置 `stock_unverified=True`。绝不因未核实下架商品。
- **只有明确强信号才立即判 `out`**：
  - `16688` 商品/店铺详情接口：`code != 1` 或无 `data`（商品不存在）、`stock_available_status == "out"`、`stock_available_quantity == 0`；
  - `wzyp` 商品接口：`code == 1` 且 `status != 1`（下架），或 `code == 0` 且 `msg` 含 `不存在/已下架/下架/删除/售罄/缺货`；
  - `ai_melody` 目录接口成功返回（`code==200` 且 `data` 为 list）但该 `id` 不在目录、或 `stock_state==0` / `status==0` / `hide==1` / `stock` 为售罄词；
  - 普通外链 HTTP 状态码明确 `404 / 410`。
- **列表型来源（`xychai`/`mygpt_*`/`gpthubs_*`）**：复用 `collect.run_source(src, sleeper=sleeper)` 抓列表（含 robots 检查、2s 限速、原 adapter 解析）。仅当 `error is None` 且解析非空才视为列表有效；列表有效但未匹配到该 offer 记一次 `delist_misses`：第 1 次只标 `delist_pending`（主列表保留，显示上次核验时间），**连续第 2 轮仍未见**才判下架移出主列表。源站返回 `parse-zero` 或异常视为列表失败，全源 `unknown` 保留。
- **全局兜底闸**：一轮跑完若 `checked_ok == 0`（没有任何一个商品成功核实，说明运行环境网络整体故障），直接抛错退出，**磁盘 `data/offers.json` 与 `meta.json` 字节保持不变**。

## 各来源路由与精确库存来源（均已实测）
1. **已知 `merchant_goods_no` 或 `16688.com.cn/goods/<goods_no>`**（含 `jiayl` 现存 2 条直链）：POST `/shopApi/goods/detail` → `stock_available_quantity` 精确整数件数。
2. **店铺列表挖精确库存 + 链接升级直达**（`aiapiprice` 中 `16688.com.cn/shop/<shop_no>` 的 12 条，11 家店）：每店 POST `/shopApi/goods/list`（分页最多 3 页）→ `match_shop_goods` 保守匹配：
   - 先按同价（`abs(price - price_cny) < 0.01`）筛选，恰好 1 个候选直接命中；
   - 多个同价候选时用标题关键词相似度（字符 bigram Jaccard + 长度归一 SequenceMatcher）选唯一最高且领先次名 `> 0.1` 者，否则放弃（不跨价猜测）；
   - 命中后读该商品的精确库存状态/件数，写入 `merchant_goods_no`，把 `source_url` 升级为 `https://www.16688.com.cn/goods/<goods_no>`（直达具体商品页，不再让用户跳店铺首页找货），但 `o["id"]` 保持不变；下一轮直接走路由 1 单查该商品详情。
3. **`ai_melody`（22 条）**：复用目录接口缓存（一轮只请求 1 次 `commodity?categoryId=0`）→ 按 `_check_melody` 同口径判在架/下架，库存文字映射。
4. **`wzyp.cn/item/<goods_key>`（30 条）**：POST `https://wzyp.cn/shopApi/Shop/goodsInfo`（`{"goods_key": key}`）→ `code==1 && status==1` 在架写 `源站在售·未标库存数`（源站公开接口无件数，绝不编造）。
5. **列表型来源**（`xychai` 34、`mygpt` 9、`gpthubs` 6，共 49 条）：`collect.run_source` 重抓列表按 `store.offer_id(source, source_url, title)` 匹配在架。其中 `gpthubs_mirror` 页面公开 `库存 N` → 解析 N 写精确件数（`exact`），其余写 `源站在售·未标库存数`。
6. **普通外链兜底**（5 条杂域名）：GET `source_url`（自定义 UA），200 → `源站可达·未标库存数`，404/410 → `已下架`（`delist_reason="源站链接 404/410 失效"`），其他状态/异常 → `unknown`。

所有 API 请求复用 `stockcheck._call_with_retry` + `stockcheck.default_post_json` / `default_get_json`（自带每 host 限速与 2 次瞬时重试），列表页复用 `collect.fetch` / `collect.run_source`（2s 全局限速）。预计单轮耗时约 1–2 分钟。

## 数据字段（向后兼容，缺失字段前端显示「尚未核验」）
- `stock_kind`: `"exact" | "level" | "listed" | "out"`（未核实时不覆盖旧值；全新未核验缺省不存该键）
- `stock_qty`: `int | None`
- `stock_text`: 展示文本（纯函数按 kind/qty/text 统一生成）
- `stock_checked_at`: 最近一次**成功核实**时间（ISO `YYYY-MM-DDTHH:MM:SS+08:00`）
- `stock_attempt_at`: 最近一次尝试时间
- `stock_unverified`: `bool`（本轮未核实为 True）
- `stock_source`: 核验依据短句（如 `"16688 商品接口"`、`"源站商品接口"`、`"源站列表在架"`）
- `unlisted`: `bool`；`delist_reason`: `str`；`delist_misses`: `int`；`delist_pending`: `bool`
- `merchant_goods_no`: 已定位的 16688 商品编号（存在时优先按 detail 查询）
- `meta.json` 新增 `last_stock_watch_iso` 与 `stock_watch_summary`（各源成功/未核实/下架/复活统计）。

## 前端展示（SSR 与 JS 模板逐字同构）
- 在卡片 `<p class="price">` 正下方新增：
  `<div class="stock-row {cls}" title="{title}"><span class="stock-main">{stock_text}</span><span class="stock-sub">{核验时间文案}</span></div>`
  - `cls` 纯字段推导：`stock-out`（`kind=="out"` 或 `status=="archived"` 且有 `delist_reason`）、`stock-low`（`kind=="exact" && qty<=10` 或 `stock_text` 为 `即将售罄`）、`stock-exact`（`kind=="exact"`）、`stock-level`（`kind=="level"`）、`stock-listed`（默认/`listed`）。
  - `title` 属性放 `{stock_source} · {stock_checked_at}`（纯字段，无当前时间函数，保证 outerHTML 稳定）。
  - 无 `stock_kind` 时 `stock-main` 为 `库存尚未核验`、`stock-sub` 为空，CLS 为 `stock-listed`（保持所有卡片模板包含 `.stock-row` 结构，位置断言稳定）。测试 `card_html` 顺序列表加入 `'class="stock-row'` 位于 `price` 后、`meta` 前。
- 若 `o.get("delist_reason")` 非空，在 `.tags` 之前渲染 `<p class="delist-reason">原因：{esc(delist_reason)}</p>`（SSR/JS 同步，放入顺序断言）。
- `#archived` 标签文案改为 `显示归档/已下架`。
- 结果工具条 `#count` 旁加 `<span id="stock-freshness" class="stock-freshness">`（JS 根据 `offers` 中最大 `stock_checked_at` 显示「库存最近巡检 X 分钟前」，纯页面级元素不进卡片 outerHTML）。
- CSS 新增 `.stock-row`（各分级配色，文字对比度 ≥ 4.5:1）与 `.delist-reason`；`TestAppJsContract` 补充对应 token 守卫。

## 调度与运行位置策略
- 新增 `scripts/stock_watch.py` CLI：`python scripts/stock_watch.py [--data-dir data] [--dry-run]`（`--dry-run` 完整跑网络核验并打印 JSON 汇总但不写任何文件，用于云端连通性实测）。
- 新增 `.github/workflows/stock-watch.yml`：
  - `schedule`: `cron: "7 */2 * * *"`（每 2 小时第 7 分触发，避开整点拥堵）+ `workflow_dispatch`（手动立即跑，供实测与随时刷新）。
  - `permissions: { contents: write }`；`concurrency: { group: stock-watch, cancel-in-progress: false }`；`timeout-minutes: 20`。
  - 步骤：checkout → setup-python 3.12 → `pip install lxml` → `python scripts/stock_watch.py`（网络整体失败非 0 退出则停止，不写数据不构建）→ `python scripts/build.py`（确认构建通过）→ `git add data` 有差异则 commit（`ai-yangmao-bot`）→ `git pull --rebase origin main`（**若 rebase 冲突则 `git rebase --abort` 并干净退出，不强推覆盖并发采集结果，等下一轮**）→ `git push` → 自动触发 `deploy-pages.yml` 上线。
- 上线后立即用 `gh workflow run stock-watch.yml` 手动触发一次实测云端各源连通率：
  - 若云端各源成功率良好 → 纯云端 7×24 每 2 小时自动跑，不依赖用户电脑。
  - 若云端 IP 被部分国内源大面积拦截（成功核实率 < 80% 且非全源网络故障）→ 在用户本机注册 Windows 计划任务每 2 小时主跑并 push，同时给 `stock_watch.py` 加 `--if-stale-minutes N` 参数：当 `meta.last_stock_watch_iso` 距今不足 N 分钟时直接退出 0（看门狗模式）。云端 schedule 改用 `--if-stale-minutes 150`（本机超 2.5 小时未更新才由云端接管），`workflow_dispatch` 手动触发仍强制执行。
