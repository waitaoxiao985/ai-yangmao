# 价引力（jiayl.cc）货源专项核查与清理报告（2026-12-25）

## 1. 结论摘要

用户反馈「来源为 https://jiayl.cc/ 的貌似都没有用了，把没有货源的从我们网站去掉」**属实且比预期更严重**。

对原 `data/offers.json` 中全部 **185 条** `source = "jiayl"` 的报价逐条跟随 `source_url`（含 `https://jiayl.cc/go/<id>` 302 跳转）并在真实商家平台查询商品详情/库存接口后：

- **146 条**跳转到商家 `16688.com.cn` 后，商家接口明确返回 **`商品不存在`（`code: 0`）**——商品已被商家删除或下架，页面根本无法购买。
- **29 条**是比价站的「缺货」条目，连 `/go/` 商品链接都没有，采集器把它们的 `source_url` 回退成了分类页 `https://jiayl.cc/subscriptions/gemini-pro-any-account`——用户点击后只是刷新比价列表页。
- **1 条**比价站实际标记为「费用未知」的排除项（旧正则漏抓了该徽标，导致本站 `tags` 为空、看起来正常）。
- **7 条**底层商家商品虽存在且有库存，但属于比价站明确排除的「同店同档更贵的 SKU」（同一商家更贵的重复 SKU，不参与比价站排名推荐）。
- **只有 2 条（约 1.1%）**同时满足「比价站当前参与排名」且「商家端实时确认有货」。

### 处置结果

- **全部 185 条旧 jiayl 数据已从 `data/offers.json` 移除**，重新写入经实时商家库存核验的 **2 条现货报价**（带 `现货已核` 标签与具体库存说明，点击直达商家商品页）。`ai_melody`（23 条）等其他来源不受影响，清理后全站共 **25 条**。
- **同步修复采集与构建代码**，防止每天 08:00 的定时任务 / GitHub Actions 兜底把这些无货商品再次抓回来。

## 2. 全量 185 条逐条核查交叉统计

下表按本站原 `tags` 分组与独立商家端核验结果（`verdict`）交叉统计，合计严格等于 185：

| 本站原 tags | 条数 | 商家端 / 跳转核验结果（verdict） | 数量 | 处置 |
| --- | --- | --- | --- | --- |
| `超过有效期未核验` | 139 | `NOT_EXISTS`：跳转 16688 后商品不存在（`商品不存在`） | 139 | 全部下架移除 |
| `缺货` | 29 | `NO_DIRECT_GO_LINK`：无 `/go/` 商品链接，`source_url` 仅为比价分类页（源页实为 33–35 条缺货行，同 URL 合并） | 29 | 全部下架移除 |
| `同店同档更贵的 SKU` | 11 | `NOT_EXISTS`（4）＋ `IN_STOCK`（7，但属比价站排除的更贵重复 SKU） | 11 | 全部移除（4 无货 + 7 非推荐重复 SKU） |
| `新店` | 5 | `NOT_EXISTS`（3，即使比价站仍显示「参与排名 / 25–29 小时前核验」）＋ `IN_STOCK` 且参与排名（2） | 5 | 移除 3 条无货，保留 2 条现货 |
| 空 `[]`（漏抓徽标） | 1 | `NON_16688_TARGET`：实为比价站 `费用未知` 排除项（`/go/3563` → `guitai.cc`） | 1 | 移除 |

比价站当前「参与排名」区（`#obl`，共 5 条非赞助报价）的现场核验详情同样说明问题：
- `/go/3642` → `https://www.16688.com.cn/goods/G93890482` → `商品不存在`
- `/go/1804` → `https://www.16688.com.cn/goods/G52422305` → `商品不存在`
- `/go/2498` → `https://www.16688.com.cn/goods/G68282173` → `商品不存在`
- `/go/3567` → `https://www.16688.com.cn/goods/G52759413` → **存在且有货（人工发货可下单，¥55）** ✅
- `/go/2082`（页面动态更新）→ `https://www.16688.com.cn/goods/G91143720` → **存在且有货（`normal`，库存 6–7 件，¥63.80）** ✅

## 3. 根因分析

1. **适配器把「不参与排名的报价」整段当正常商品收录**
   价引力页面分两个区域：`#obl`（`div.ofr`，参与排名，当前仅 5 条）与 `<details class="ex">` 折叠块内的 `#exl`（`div.exr`，标题明确写着「不参与排名的报价 · 缺货、费用未知、仅限新客或超过有效期未核验」，共 184 条）。
   旧 `scripts/adapters.py` 用 `re.split(r'(?=<a href="/merchants/)', text)` 粗暴切分全文，完全不区分这两个区域，把 184 条 `exr` 排除项也收录了进来。另外 `JIAYL_STATUS` 只取第一个 `t-mute|t-high` 标签，`费用未知` 等徽标被漏掉（出现 `tags=[]` 的假干净数据）。
2. **缺货行没有商品链接时回退成分类页 URL**
   缺货行展示的是「补货提醒」按钮而非 `/go/` 购买链接，旧代码 `url = abs_url(...) if go_m else base` 直接用分类页 URL 兜底，产生 29 条「点击只回列表页」的卡片。
3. **只信比价站跳转和文字状态，从不核验商家端真实库存**
   比价站的 `/go/<id>` 缓存指向商家旧的 `goods_no`，商家改 SKU 或删品后，即使比价站页面仍标「参与排名」「X 小时前核验」，点击后也是 `商品不存在`。
4. **存储与构建层残留放大问题**
   - `store.upsert_offers` 对本轮未出现的旧 offer 默认保留 `active` 3 天、`stale` 再展示 4 天，无法在「已确认无货」时立即下架。
   - `build.py` 增量构建只为当前有非归档 offer 的分类生成 `c/<enum>.html`，**不会删除已变空的旧分类页**。本次实测发现即使 `data/offers.json` 已无对应商品，旧的 `site/c/official_trial.html` 仍然残留并展示带「超过有效期未核验」标签的 `https://jiayl.cc/go/754` 死链卡片。

## 4. 清理后保留的 jiayl 商品（均为已核实现货）

截至本次复核（2026-12-25 17:30 前后，独立 API 复查通过）：

| 商品标题 | 产品线 | 价格（商家实时） | 商家库存核验 | 直达商家商品页 | 比价参考 |
| --- | --- | --- | --- | --- | --- |
| 【反重力】美区尖货 Antigravity 带RT 已过二验 2FA 成品号 谷歌 Google | antigravity | ¥55.00 | `code=1`，人工发货页面可下单（`stock_available_quantity=-1`） | https://www.16688.com.cn/goods/G52759413 | `jiayl.cc/go/3567` |
| Gemini Pro 1个月会员成品号---2年以上老号---质保订阅及封号---无反重力 | gemini | ¥63.80 | `code=1`，`stock_available_status=normal`，库存 6 件 | https://www.16688.com.cn/goods/G91143720 | `jiayl.cc/go/2082` |

两者均带 `现货已核` 标签，`notes` 展示实时库存说明，`source` 仍为 `jiayl`（来源列标注价引力），`source_url` 直接指向已核实的商家商品页（避免比价站 `/go/` 缓存跳转未来再失效或指向已删商品）。

## 5. 防复发代码改动

1. **`scripts/adapters.py`（`jiayl` 适配器改为 `lxml` DOM 解析）**
   - 只遍历 `#obl` 内的 `div.ofr`，跳过 `#exl`/`div.exr` 排除区、赞助位（`spo` / `/advertise`）、无 `/go/` 链接的行（如补货提醒）。
   - 任何含「缺货/售罄/补货/超过有效期/未核验/费用未知/仅限新客/同店同档更贵」徽标或按钮文案的行一律跳过；价格缺失或为 0 的也跳过。
   - 缺少 `#obl` 容器时返回 `[]`（配合 `collect` 的 `parse-zero` 保护，不因页面结构突变误清空数据）。
2. **新增 `scripts/stockcheck.py`（商家端库存实时核验）**
   - 先以不跟随跳转的请求解析 `/go/` 的 302 目标；若未跳转或仍回到 `jiayl.cc`，判定无有效商品链接。
   - **`16688.com.cn` 商家**：POST `<origin>/shopApi/goods/detail` `{"goods_no": ...}`；仅当 `code == 1` 且 `data` 非空、`stock_available_status != "out"`、`stock_available_quantity != 0` 时判为有货（判定条件取自该平台前端 `GoodsPurchasePanel` 组件的「商品已售罄」逻辑）；同时回写商家实时标价和库存说明。
   - **`guitai.cc` 商家**：GET `/api/v1/public/products/<slug>`；`is_sold_out` 或 `stock_status` 判定是否售罄。
   - **其他未支持公开库存查询的商家域名**：`fail-closed` 不上架（宁缺毋滥，不展示未核实货源的商品）。
   - **区分「确认无货」与「网络未核实」**：`code:0 商品不存在`、`out` 等属于确认无货；超时/SSL 中断/429/5xx/非 JSON（如 CF 挑战页）属于未核实（`in_stock=None`），不计入确认无货。若某轮所有候选均因网络异常未核实，`collect` 返回 `stock-check-unreachable`（`error` 非空），保留旧数据且不刷新 `last_seen`（由 3 天 stale 规则兜底）。
3. **`scripts/collect.py`**
   - `jiayl`（或配置 `verify_stock: true` 的来源）在解析后必须经过 `stockcheck` 核验。
   - **即时清退**：实时货源核验成功的来源（`error is None`）中，未出现在本轮「确认有货」结果里的旧报价立即从 `data/offers.json` 删除（记录在 `meta.last_changes.pruned` 与 `meta.stock_reports`），不再以 `active` 残留 3 天或归档残留在 JSON 里。采集失败（`error` 非空）仍严格保留旧数据。
   - 新增 `--only <key1,key2>` 参数用于单源定向复核；定向采集时完整保留 `sources.json` 的全部来源与 `meta.sources` 其他来源状态。
4. **`scripts/build.py`**
   - 增量构建后自动清理 `site/c/` 下已不再有任何非归档 offer 的旧分类页 HTML（消除 `c/official_trial.html` 这类残留死链页）。
5. **文档与说明**
   - `data/sources.json` 的 `jiayl` 增加 `verify_stock: true` 并在 `note` 中写明严格现货口径（`sources.html` 对用户可见）。
   - `docs/RUNBOOK.md` 同步上述口径，防止日常运维 agent 误判「条数太少」而改回宽松抓取。

## 6. 验证证据

- **单元测试**：Python `unittest` **63 项全部通过**（新增 `tests/test_stockcheck.py` 及适配器/采集/构建回归测试）；Node `node --test tests/*.mjs` **10 项全部通过**。TDD 红绿过程均实际运行验证。
- **本地独立复核**：清理并重新 build 后，`data/offers.json` 与 `site/data/offers.json` 中旧 185 条里的 183 条无货/非排名条目 ID 泄漏数为 **0**；`site/` 下全部 HTML/JSON/JS 包含 `jiayl.cc/go/` 死链跳转链接的文件数为 **0**；`site/c/official_trial.html` 已不存在；对上述保留的 2 条商品再次直接调用 16688 API 复查均 `code=1` 且非 `out` 状态。
