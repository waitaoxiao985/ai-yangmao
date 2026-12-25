# 2 小时库存与在架巡检实施计划

依据 `docs/superpowers/specs/2026-12-25-stock-watch-design.md`（用户已拍板三项决策并授权直接做完上线，无需再审批）。遵循 TDD：先红后绿、每个任务独立提交。

## Task 1: `scripts/stock_watch.py` 纯函数与主流程（TDD）
文件：`scripts/stock_watch.py`（新建）、`tests/test_stock_watch.py`（新建）。
接口：
- `obs_exact_from_16688(d, source_label="16688 商品接口") -> dict`
- `obs_melody_item(item_or_none) -> dict`
- `obs_wzyp_response(j_or_none) -> dict`
- `melody_stock_label(stock_raw) -> str`
- `match_shop_goods(offer, goods_list) -> dict | None`（同价 ±0.01 唯一优先，多同价用 `title_similarity` 领先 >0.1 决胜，禁止跨价猜测）
- `title_similarity(a, b) -> float`（0~1）
- `apply_observation(offer, obs, now_iso, today) -> tuple[dict, str]` 返回 `(新 dict, 事件标签: "ok"|"delisted"|"revived"|"miss_pending"|"unknown")`
- `fmt_check_time(iso_str) -> str`（与前端 JS 同口径，供测试交叉验证格式；实际卡片模板函数也可共用）
- `stock_card_meta(o) -> tuple[str, str, str]` 返回 `(cls, main_text, sub_text)`，Python 与 JS 同口径（放 `build.py` 或 `stock_watch`? 放 `build.py` 导出 `stock_row_html(o)` 更清晰，`stock_watch.py` 只管数据）
- `run_stock_watch(data_dir="data", post_json=stockcheck.default_post_json, get_json=stockcheck.default_get_json, list_runner=None, opener=None, sleeper=time.sleep, now_iso=None, if_stale_minutes=None) -> dict`：执行各路由核验，带 `checked_ok == 0` 零落盘保护闸；`if_stale_minutes` 满足未过期时返回 `{"skipped": True, ...}` 不写盘。
- CLI `main()` 支持 `--data-dir`、`--dry-run`、`--if-stale-minutes`。

测试覆盖：16688 精确件数/售罄/0件/人工发货/code!=1；melody 各库存词映射与下架条件/目录未找到/接口失败；wzyp 在架/下架/商品不存在 JSON/其他 code=0 保留/网络异常；店铺匹配唯一同价命中与歧义放弃、`id` 不变与 `source_url` 升级 `/goods/`；miss 两轮确认与第 1 轮保留；unknown 不覆盖上次 `stock_checked_at` 与 `stock_text`；补货复活；`checked_ok == 0` 不写磁盘；`if_stale_minutes` 未过期跳过。
步骤：写测试 → `python -m unittest tests.test_stock_watch` 红 → 实现 → 绿。

## Task 2: 前端与构建模板展示库存行（TDD）
修改：`scripts/build.py`（`stock_row_html(o)`、`card_html` 插入 `.stock-row` 与 `.delist-reason`、归档开关文案、`#stock-freshness`、about 小贴士一句）、`scripts/assets/app.js`（同构 `stockRowHtml(o)` + `stockCardMeta(o)`、归档开关选择器无变化、JS 动态填 `#stock-freshness`「库存最近巡检 X 分钟前」）、`scripts/assets/style.css`（`.stock-row` 各分级配色与圆点、`.stock-low` 琥珀、`.delist-reason`、`.stock-freshness`，移动端正排不换行溢出）。
测试：更新 `tests/test_build.py` 卡片顺序列表加入 `class="delist-reason`（可选时跳过）与 `class="stock-row` 在 `price` 后 `meta` 前；新增精确库存/未核实上次核验文案/默认未核验文案断言；`TestAppJsContract` 加 `stock-row`、`stock-freshness`、`stock_kind` token。跑全量单测 + `node tests/e2e_browser.mjs`（含 outerHTML 逐字一致断言）全绿后提交。

## Task 3: 本地 dry-run 实测真实数据并正式跑一轮上线
- 先运行 `python scripts/stock_watch.py --dry-run` 查看真实汇总（120 条中各 kind 数量、匹配命中、是否有异常误判下架），确认合理后再正式运行写 `data/`。
- 跑全量单测 + `build.py` + E2E（E2E 新增断言：每张卡片 `.stock-row` 可见且含「库存」或「在售」或「核验」字样；如有下架商品，勾选 `#archived` 后可见下架原因）。
- commit + `git pull --rebase origin main` + `git push`，watch `deploy-pages.yml` 成功，线上 HTTP/Chrome 验证卡片显示库存。

## Task 4: 上线 GitHub Actions 每 2 小时巡检并实测云端网络
- 新增 `.github/workflows/stock-watch.yml`（cron `7 */2 * * *` + `workflow_dispatch`、rebase 冲突 abort 不覆盖、timeout 20m）。
- 更新 README（库存巡检频率 2 小时、库存分级说明、`stock-watch.yml` 徽章与说明、数据源表状态与维护契约增加库存字段说明；README 图片如果界面库存行变化明显可顺手用新截图替换 `preview-light.webp` / `preview-dark.webp`，保持 README 预览与真实界面一致！）。
- commit + push → `gh workflow run stock-watch.yml` 立即手动触发云端跑一轮 → `gh run watch` → 查看云端汇总（每个源 checked_ok / unknown / delisted）与线上 `data/offers.json` 新字段。
- 若云端各源成功核实率高 → 纯云端定时运行完成；若云端被国内源大面积拦截 → 注册本机 Windows 计划任务每 2 小时跑并 push，云端 schedule 改带 `--if-stale-minutes 150` 看门狗接管，推送后再验证。
