# AI 羊毛聚合站（ai-yangmao）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建成无需注册、分类详细的 AI 订阅羊毛静态聚合站，每日 08:00 本机自动采集+全网发现更新，GitHub Actions 云端兜底，发布到 GitHub Pages。

**Architecture:** 数据层 JSON（offers/sources/meta）→ Python 采集器（适配器+限速+robots+失败隔离）→ Python 静态生成器 → site/（vanilla JS 筛选）→ git push → Actions deploy-pages 在云端 build 后发布。本机 DSH 定时任务为主通道，Actions cron 为兜底通道（今日已更新则跳过）。

**Tech Stack:** Python 3（stdlib urllib/robotparser/zoneinfo 不用，固定 +8 偏移）+ lxml.html；unittest（Python）与 node --test（JS）；GitHub Actions；gh CLI。

**Spec:** `docs/superpowers/specs/2026-12-25-ai-yangmao-design.md`

## Global Constraints

- 无注册、无后端、无 CDN 依赖；纯 HTML/CSS/vanilla JS（ES module）。
- 分类枚举固定：line = gemini/chatgpt/claude/antigravity/cursor/grok/midjourney/api_relay/other；deal_type = official_trial/official_discount/recharge/card_key/finished_account/shared_account/mirror_relay/promo_code；risk = low/medium/high，映射 official_trial→low, official_discount→low, recharge→medium, card_key→medium, finished_account→high, shared_account→high, mirror_relay→high, promo_code→low。
- 风险徽章文案：low="低风险·官方渠道"，medium="中风险·依赖商家质保"，high="高风险·封号/售后/ToS"。high 卡片附注："成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。"
- 全站 footer 免责声明（逐字）："本站仅聚合公开报价信息并跳转源站交易；不销售、不收款、不代发账号；与 Google/OpenAI/Anthropic 等官方无关联；价格以源站实时为准；请自行判断风险。"
- 采集礼仪：请求间隔 ≥2s；遵守 robots.txt（Disallow 跳过该源并记录）；不登录、不绕付费墙；单请求 timeout=20s。
- 网络前提：源站须真实可达。2026-12-25 实测：直连被 fake-ip(198.18.0.x) 复位；经 verge-mihomo 代理 127.0.0.1:7897 上游不可用（HTTP 502 / TLS EOF）。需用户修复 Clash（选可用节点/更新订阅，并改 redir-host 或开 TUN 或给源域加 fake-ip-filter）后 Task 4 与 Task 8 的 live 步骤才可执行；其余任务离线推进。采集必须真实抓取，不得猜数据。
- 去重键 sha1(source|source_url|规范化标题)[:12]；price_history 保留最近 10 条；3 天未见→stale，7 天未见→archived（默认隐藏）。
- 解析到 0 条或异常 → 该源标记失败，**保留旧数据**，绝不清空。
- 兜底通道 cron `0 4 * * *`（北京 12:00），`--if-stale` 今日（北京日期）已更新则跳过；本机任务每天 08:00 Asia/Shanghai。
- 仓库 `waitaoxiao985/ai-yangmao` 公开；Pages 由 deploy-pages workflow 云端 build site/ 后发布（site/ 本地生成、gitignore，不入库；data/ 入库为唯一数据源）。
- 依赖仅 lxml（本机已 bundled；Actions pip install lxml）。测试用 unittest / node --test，不引 pytest。
- 命令别名（pwsh）：`$py = "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"`；`$node = "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"`。所有 python/node 命令用 `& $py ...` / `& $node ...`，workdir `E:\Auto_business`。

## File Structure

- `scripts/store.py` — 数据层：枚举/标签/风险映射、id/去重、upsert+价格历史+stale 规则、JSON 原子读写、meta。
- `scripts/collect.py` — 采集核心：限速 fetch、robots、适配器注册表、单源隔离、CLI（--sources-only/--if-stale/--data-dir）。
- `scripts/adapters.py` — 5 源适配器（jiayl/parity/ai_melody/suzhe/hh8_public），被 collect 注册。
- `scripts/build.py` — 静态生成：index/分类页/sources/updates/about + 复制 assets 与 data。
- `scripts/assets/style.css`、`scripts/assets/filter.js`（纯函数，可测）、`scripts/assets/app.js`（渲染/交互）。
- `tests/test_store.py`、`tests/test_collect.py`、`tests/test_build.py`、`tests/test_filter.mjs`、`tests/fixtures/*.html`（Task 4 采集）。
- `.github/workflows/deploy-pages.yml`、`.github/workflows/daily-fallback.yml`。
- `docs/RUNBOOK.md`（每日 agent 操作手册）、`README.md`、`.gitignore`。
- `data/offers.json`、`data/sources.json`、`data/meta.json`（入库）。

---

### Task 1: 仓库脚手架与远程仓库

**Files:** Create: `.gitignore`, `README.md`, `data/sources.json`, `data/offers.json`, `data/meta.json`

**Interfaces:** Produces: 远程仓库 origin main；data 三文件初始结构（后续任务读写）。

- [ ] **Step 1: 写 .gitignore**

```
__pycache__/
*.pyc
site/
.pytest_cache/
.superpowers/
```

- [ ] **Step 2: 写 README.md**

```markdown
# ai-yangmao · AI 订阅羊毛聚合站
无需注册的静态聚合站：每日自动采集 AI 订阅低价/免费渠道，分类+风险标注，跳转源站交易。
- 数据：data/*.json（唯一数据源）
- 采集：scripts/collect.py（本机每日 08:00 定时任务 + Actions 兜底）
- 生成：scripts/build.py → site/（gitignore）
- 发布：.github/workflows/deploy-pages.yml → https://waitaoxiao985.github.io/ai-yangmao/
- 每日操作手册：docs/RUNBOOK.md
本地预览：& $py scripts/build.py; & $py -m http.server 8710 -d site
```

- [ ] **Step 3: 初始化 data 三文件**

`data/offers.json` = `[]`；`data/meta.json` = `{}`；
`data/sources.json`：

```json
{"sources": [
 {"key": "jiayl", "name": "价引力", "url": "https://jiayl.cc/subscriptions/gemini-pro-any-account", "kind": "comparison", "adapter": "jiayl", "tier": "fixed", "last_success": null, "note": "比价站，聚合多卡网报价"},
 {"key": "parity", "name": "Parity 目录", "url": "https://parity.sirhao.top/catalog/brands/Antigravity/", "kind": "comparison", "adapter": "parity", "tier": "fixed", "last_success": null, "note": "品牌比价目录"},
 {"key": "ai_melody", "name": "April-Melody-AI", "url": "https://ai-melody.shop/", "kind": "shop", "adapter": "ai_melody", "tier": "fixed", "last_success": null, "note": "卡密自助站"},
 {"key": "suzhe", "name": "苏哲AI", "url": "https://suzhe.ai/store", "kind": "shop", "adapter": "suzhe", "tier": "fixed", "last_success": null, "note": "自营商店"},
 {"key": "hh8", "name": "hh8", "url": "https://hh8.ai/", "kind": "login_walled", "adapter": "hh8_public", "tier": "fixed", "last_success": null, "note": "登录墙，仅公开部分"}
]}
```

- [ ] **Step 4: 建远程仓库（不推送）**

Run:
`gh repo create ai-yangmao --public --source . --remote origin`
Expected: 输出仓库 URL https://github.com/waitaoxiao985/ai-yangmao

- [ ] **Step 5: 验证**

Run: `gh repo view waitaoxiao985/ai-yangmao --json name,visibility; git remote -v`
Expected: visibility=PUBLIC；origin 指向该仓库。

- [ ] **Step 6: Commit**

`git add -A; git commit -m "chore: scaffold repo, data seeds, readme"`

- [ ] **Step 7: 推送并验证同步**

Run: `git push -u origin main; git status -sb`
Expected: 推送成功；本地 main 与 origin/main 同步。

---

### Task 2: 数据层 store.py（TDD）

**Files:** Create: `scripts/store.py`, `tests/test_store.py`

**Interfaces:** Produces: `store.LINES/DEAL_TYPES/RISK_BY_TYPE/LINE_LABELS/TYPE_LABELS/RISK_LABELS/STALE_DAYS=3/ARCHIVE_DAYS=7/HISTORY_CAP=10/CN_TZ`；`today_cn(now=None)->str`；`norm_title(t)`；`offer_id(source,url,title)`；`price_band(p)->"free|le10|le50|le100|gt100"`；`load_json(path,default)`；`save_json(path,obj)`；`upsert_offers(existing,incoming,today)->(merged,changes)`，changes={"added":[ids],"price_changed":[ids],"revived":[ids]}。incoming 元素必含：title,line,deal_type,price_cny,source,source_url；可选 seller/warranty/duration/delivery/price_note/tags/notes。

- [ ] **Step 1: 写失败测试 tests/test_store.py**

```python
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import store

def raw(title="Gemini Pro 成品号", price=38.5, **kw):
    d = dict(title=title, line="gemini", deal_type="finished_account",
             price_cny=price, source="jiayl",
             source_url="https://jiayl.cc/subscriptions/gemini-pro-any-account")
    d.update(kw); return d

class TestStore(unittest.TestCase):
    def test_id_stable_and_norm(self):
        a = store.offer_id("jiayl", "u", "Gemini  Pro 成品号")
        b = store.offer_id("jiayl", "u", "Gemini Pro 成品号")
        self.assertEqual(a, b); self.assertEqual(len(a), 12)

    def test_upsert_add_and_dedupe(self):
        merged, ch = store.upsert_offers([], [raw(), raw()], "2026-12-25")
        self.assertEqual(len(merged), 1); self.assertEqual(len(ch["added"]), 1)
        self.assertEqual(merged[0]["first_seen"], "2026-12-25")
    def test_price_history_cap(self):
        m, _ = store.upsert_offers([], [raw(price=10)], "2026-12-01")
        for i in range(12):
            m, _ = store.upsert_offers(m, [raw(price=10 + i + 1)], f"2026-12-{i+2:02d}")
        self.assertEqual(len(m[0]["price_history"]), 10)
        self.assertEqual(m[0]["price_cny"], 22)

    def test_stale_and_archive_and_revive(self):
        m, _ = store.upsert_offers([], [raw()], "2026-12-01")
        m, _ = store.upsert_offers(m, [], "2026-12-04")
        self.assertEqual(m[0]["status"], "stale")
        m, _ = store.upsert_offers(m, [], "2026-12-08")
        self.assertEqual(m[0]["status"], "archived")
        m, ch = store.upsert_offers(m, [raw()], "2026-12-09")
        self.assertEqual(m[0]["status"], "active"); self.assertEqual(len(ch["revived"]), 1)

    def test_json_roundtrip_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            store.save_json(p, {"a": 1}); self.assertEqual(store.load_json(p, None), {"a": 1})
            self.assertEqual(store.load_json(os.path.join(d, "no.json"), "dflt"), "dflt")

    def test_price_band(self):
        self.assertEqual(store.price_band(0), "free")
        self.assertEqual(store.price_band(10), "le10")
        self.assertEqual(store.price_band(50), "le50")
        self.assertEqual(store.price_band(100), "le100")
        self.assertEqual(store.price_band(101), "gt100")

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `& $py -m unittest tests.test_store -v`（workdir E:\Auto_business；需 `tests/__init__.py` 空文件先建）
Expected: FAIL/ERROR（ModuleNotFoundError: store）

- [ ] **Step 3: 实现 scripts/store.py**

```python
"""数据层：枚举、去重、价格历史、stale 规则、JSON 原子读写。"""
import hashlib, json, os, re, tempfile
from datetime import date, datetime, timedelta, timezone

CN_TZ = timezone(timedelta(hours=8))
LINES = ["gemini", "chatgpt", "claude", "antigravity", "cursor", "grok", "midjourney", "api_relay", "other"]
DEAL_TYPES = ["official_trial", "official_discount", "recharge", "card_key",
              "finished_account", "shared_account", "mirror_relay", "promo_code"]
RISK_BY_TYPE = {"official_trial": "low", "official_discount": "low", "recharge": "medium",
                "card_key": "medium", "finished_account": "high", "shared_account": "high",
                "mirror_relay": "high", "promo_code": "low"}
LINE_LABELS = {"gemini": "Gemini", "chatgpt": "ChatGPT", "claude": "Claude",
               "antigravity": "Antigravity", "cursor": "Cursor", "grok": "Grok",
               "midjourney": "Midjourney", "api_relay": "API relay", "other": "其他"}
TYPE_LABELS = {"official_trial": "官方免费试用", "official_discount": "官方优惠/教育/地区价",
               "recharge": "直充", "card_key": "卡密", "finished_account": "成品号",
               "shared_account": "合租", "mirror_relay": "镜像 relay", "promo_code": "促销码"}
RISK_LABELS = {"low": "低风险·官方渠道", "medium": "中风险·依赖商家质保", "high": "高风险·封号/售后/ToS"}
HIGH_RISK_NOTE = "成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。"
DISCLAIMER = ("本站仅聚合公开报价信息并跳转源站交易；不销售、不收款、不代发账号；"
              "与 Google/OpenAI/Anthropic 等官方无关联；价格以源站实时为准；请自行判断风险。")
STALE_DAYS, ARCHIVE_DAYS, HISTORY_CAP = 3, 7, 10

def today_cn(now=None):
    return (now or datetime.now(CN_TZ)).date().isoformat()

def norm_title(t):
    return re.sub(r"\s+", " ", t).strip()

def offer_id(source, url, title):
    return hashlib.sha1(f"{source}|{url}|{norm_title(title)}".encode("utf-8")).hexdigest()[:12]

def price_band(p):
    if p == 0: return "free"
    if p <= 10: return "le10"
    if p <= 50: return "le50"
    if p <= 100: return "le100"
    return "gt100"

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default

def save_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

def upsert_offers(existing, incoming, today):
    by_id = {o["id"]: o for o in existing}
    changes = {"added": [], "price_changed": [], "revived": []}
    for raw in incoming:
        oid = offer_id(raw["source"], raw["source_url"], raw["title"])
        o = by_id.get(oid)
        if o is None:
            o = dict(raw)
            o.update(id=oid, first_seen=today, last_seen=today, status="active",
                     price_history=[{"date": today, "price": raw["price_cny"]}])
            by_id[oid] = o
            changes["added"].append(oid)
        else:
            if o["price_cny"] != raw["price_cny"]:
                o["price_history"].append({"date": today, "price": raw["price_cny"]})
                o["price_history"] = o["price_history"][-HISTORY_CAP:]
                changes["price_changed"].append(oid)
            keep = {k: o[k] for k in ("id", "first_seen", "price_history")}
            o.update(raw); o.update(keep)
            if o["status"] != "active":
                changes["revived"].append(oid)
            o["last_seen"] = today; o["status"] = "active"
    t = date.fromisoformat(today)
    for o in by_id.values():
        age = (t - date.fromisoformat(o["last_seen"])).days
        o["status"] = "archived" if age >= ARCHIVE_DAYS else "stale" if age >= STALE_DAYS else "active"
    return list(by_id.values()), changes
```

- [ ] **Step 4: 跑测试确认通过**

Run: `& $py -m unittest tests.test_store -v`
Expected: OK（6 tests）

- [ ] **Step 5: Commit**

`git add scripts/store.py tests/test_store.py tests/__init__.py; git commit -m "feat: data layer with dedupe, price history, stale rules"`

---

### Task 3: 采集核心 collect.py（TDD，含 Review Focus 防护）

**Files:** Create: `scripts/collect.py`, `tests/test_collect.py`

**Interfaces:** Consumes: store 全部接口。Produces: `collect.fetch(url,timeout=20,sleeper=time.sleep)->str`；`collect.robots_allowed(url,fetcher)->(bool,reason)`；`collect.run_source(src,fetcher,sleeper)->{"count","error","offers"}`；`collect.ADAPTERS` dict（Task 4 注册）；`collect.main(argv)->int`；CLI flags `--sources-only --if-stale --data-dir`。meta 结构：`{"last_collect_iso","last_collect_date_cn","sources":{key:{"count","error"}},"last_changes":{...}}`。

**Review Focus:** ① 解析 0 条/异常保留旧数据；② robots Disallow 跳过；③ 单源异常隔离；④ --if-stale 今日跳过；⑤ 限速 ≥2s（sleeper 注入可测）。

- [ ] **Step 1: 写失败测试 tests/test_collect.py**

```python
import os, sys, json, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import collect, store

SRC = {"key": "t", "name": "T", "url": "https://example.com/x", "kind": "comparison",
       "adapter": "fake", "tier": "fixed"}

def fake_adapter(text, base):
    if "EMPTY" in text: return []
    return [dict(title="Gemini Pro 成品号", line="gemini", deal_type="finished_account",
                 price_cny=38.5, source_url=base + "/offer1", seller="S")]

class TestCollect(unittest.TestCase):
    def setUp(self):
        collect.ADAPTERS["fake"] = fake_adapter
        self.sleeps = []
        self.sleeper = lambda s: self.sleeps.append(s)

    def test_zero_parse_keeps_old(self):
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"),
                            [dict(id="old1", title="old", line="gemini", deal_type="card_key",
                                  price_cny=1, source="t", source_url="u", first_seen="2026-12-01",
                                  last_seen="2026-12-24", status="active", price_history=[])])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [SRC]})
            store.save_json(os.path.join(d, "meta.json"), {})
            with mock.patch.object(collect, "fetch", return_value="EMPTY"):
                rc = collect.main(["--data-dir", d])
            self.assertEqual(rc, 0)
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            self.assertEqual(len(offers), 1)  # 旧数据保留
            meta = store.load_json(os.path.join(d, "meta.json"), {})
            self.assertEqual(meta["sources"]["t"]["error"], "parse-zero")

    def test_robots_disallow_skips(self):
        robots = "User-agent: *\nDisallow: /x\n"
        fetcher = lambda url, **kw: robots if url.endswith("robots.txt") else "DATA"
        ok, reason = collect.robots_allowed(SRC["url"], fetcher)
        self.assertFalse(ok)
        r = collect.run_source(SRC, fetcher=fetcher, sleeper=self.sleeper)
        self.assertEqual(r["error"], "robots"); self.assertEqual(r["offers"], [])

    def test_source_exception_isolated(self):
        def boom(url, **kw):
            if url.endswith("robots.txt"): return ""
            raise OSError("net down")
        r = collect.run_source(SRC, fetcher=boom, sleeper=self.sleeper)
        self.assertEqual(r["count"], 0); self.assertIn("OSError", r["error"])

    def test_if_stale_skips(self):
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "meta.json"),
                            {"last_collect_date_cn": store.today_cn()})
            store.save_json(os.path.join(d, "sources.json"), {"sources": [SRC]})
            with mock.patch.object(collect, "fetch", side_effect=AssertionError("must not fetch")):
                rc = collect.main(["--data-dir", d, "--if-stale"])
            self.assertEqual(rc, 0)

    def test_throttle_min_interval(self):
        collect._last[0] = collect.time.monotonic()
        collect._throttle(self.sleeper); collect._throttle(self.sleeper)
        self.assertTrue(any(1.9 <= s <= 2.1 for s in self.sleeps))

    def test_risk_filled_from_type(self):
        r = collect.run_source(SRC, fetcher=lambda u, **kw: "" if u.endswith("robots.txt") else "DATA",
                               sleeper=self.sleeper)
        self.assertEqual(r["offers"][0]["risk"], "high")

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `& $py -m unittest tests.test_collect -v`
Expected: ERROR（ModuleNotFoundError: collect）

- [ ] **Step 3: 实现 scripts/collect.py**

```python
"""采集核心：限速、robots、适配器注册、单源隔离、CLI。"""
import argparse, os, time, urllib.request, urllib.robotparser
from datetime import datetime
from urllib.parse import urlparse
import store

UA = "ai-yangmao-bot/1.0 (+https://github.com/waitaoxiao985/ai-yangmao)"
MIN_INTERVAL = 2.0
_last = [0.0]
ADAPTERS = {}

def _throttle(sleeper=time.sleep):
    wait = MIN_INTERVAL - (time.monotonic() - _last[0])
    if wait > 0: sleeper(wait)
    _last[0] = time.monotonic()

def fetch(url, timeout=20, sleeper=time.sleep):
    _throttle(sleeper)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")

def robots_allowed(url, fetcher=fetch):
    p = urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.parse(fetcher(f"{p.scheme}://{p.netloc}/robots.txt").splitlines())
    except Exception:
        return True, "robots-unreachable"
    return rp.can_fetch(UA, url), "robots"

def run_source(src, fetcher=fetch, sleeper=time.sleep):
    allowed, reason = robots_allowed(src["url"], fetcher)
    if not allowed:
        return {"count": 0, "error": reason, "offers": []}
    try:
        text = fetcher(src["url"])
        offers = ADAPTERS[src["adapter"]](text, src["url"])
    except Exception as e:
        return {"count": 0, "error": f"{type(e).__name__}: {e}", "offers": []}
    if not offers:
        return {"count": 0, "error": "parse-zero", "offers": []}
    for o in offers:
        o["source"] = src["key"]
        o.setdefault("risk", store.RISK_BY_TYPE[o["deal_type"]])
        for k, v in (("seller", ""), ("warranty", "未注明"), ("duration", "unknown"),
                     ("delivery", ""), ("price_note", ""), ("tags", []), ("notes", "")):
            o.setdefault(k, v)
    return {"count": len(offers), "error": None, "offers": offers}

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources-only", action="store_true")
    ap.add_argument("--if-stale", action="store_true")
    ap.add_argument("--data-dir", default="data")
    a = ap.parse_args(argv)
    today = store.today_cn()
    now_iso = datetime.now(store.CN_TZ).isoformat(timespec="seconds")
    meta = store.load_json(os.path.join(a.data_dir, "meta.json"), {})
    if a.if_stale and meta.get("last_collect_date_cn") == today:
        print("skip: already collected today"); return 0
    sources = store.load_json(os.path.join(a.data_dir, "sources.json"), {"sources": []})["sources"]
    if a.sources_only:
        sources = [s for s in sources if s.get("tier") == "fixed"]
    existing = store.load_json(os.path.join(a.data_dir, "offers.json"), [])
    results, incoming = {}, []
    for s in sources:
        r = run_source(s, fetcher=fetch)  # 运行时取 fetch，保证测试 mock 生效（def-time 默认参数会绑定旧 fetch）
        results[s["key"]] = {"count": r["count"], "error": r["error"]}
        incoming += r["offers"]
        if r["error"] is None:
            s["last_success"] = now_iso
        print(f"{s['key']}: {r['count']} offers" + (f" ERROR {r['error']}" if r["error"] else ""))
    merged, changes = store.upsert_offers(existing, incoming, today)
    store.save_json(os.path.join(a.data_dir, "offers.json"), merged)
    store.save_json(os.path.join(a.data_dir, "sources.json"), {"sources": sources})
    meta.update(last_collect_iso=now_iso, last_collect_date_cn=today,
                sources=results, last_changes=changes)
    store.save_json(os.path.join(a.data_dir, "meta.json"), meta)
    print(f"total {len(merged)} offers; added {len(changes['added'])}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 跑测试确认通过**

Run: `& $py -m unittest tests.test_store tests.test_collect -v`
Expected: OK（12 tests）

- [ ] **Step 5: Commit**

`git add scripts/collect.py tests/test_collect.py; git commit -m "feat: collector core with robots, throttle, failure isolation"`

---

### Task 4: 五源适配器（网络门控：需源站真实可达，见 Global Constraints 网络前提）

**Files:** Create: `scripts/adapters.py`, `tests/fixtures/{jiayl,parity,ai_melody,suzhe,hh8}.html`, `tests/test_adapters.py`；Modify: `scripts/collect.py`（import adapters 注册）

**Interfaces:** Consumes: collect.ADAPTERS 注册表。Produces: 五个函数 `jiayl(text,base)/parity(...)/ai_melody(...)/suzhe(...)/hh8_public(...)`，各返回 raw offer list（字段见 Task 2）。

**门控：** 先 Run `& $py -c "import urllib.request;print(urllib.request.urlopen('https://jiayl.cc/',timeout=20).status)"`；若失败再 Run `$env:HTTPS_PROXY="http://127.0.0.1:7897"; & $py -c "import urllib.request;print(urllib.request.urlopen('https://jiayl.cc/',timeout=20).status)"`。任一路径 200 即通过。两路皆失败 → **本任务 BLOCKED，向用户报告网络未打通（附诊断）**，不得猜选择器上线；控制器改派后续离线任务。

- [ ] **Step 1: 抓 fixture**

Run: `& $py -c "import urllib.request,pathlib;[pathlib.Path('tests/fixtures/'+n+'.html').write_text(urllib.request.urlopen(u,timeout=20).read().decode('utf-8','replace'),encoding='utf-8') for n,u in [('jiayl','https://jiayl.cc/subscriptions/gemini-pro-any-account'),('parity','https://parity.sirhao.top/catalog/brands/Antigravity/'),('ai_melody','https://ai-melody.shop/'),('suzhe','https://suzhe.ai/store'),('hh8','https://hh8.ai/')]]"`（先建 tests/fixtures 目录；限速间隔手动 ≥2s 逐条抓亦可）
Expected: 5 个 html 文件非空。

- [ ] **Step 2: 读 fixture 定选择器**

用 read 工具逐个看 fixture 结构（报价行/商品卡的标签与 class、价格文本、链接 href、卖家/质保字段）。把每源的选择器写成 adapters.py 顶部常量 dict（如 `JIAYL_ROW = "css..."`），并在代码注释记录依据的 fixture 片段。jiayl 已知锚点：Gemini Pro 成品号最低 ¥38.50、卖家"小北Ai"、交付"商家提供成品账号"——解析结果必须能复现这些值之一作为 sanity。

- [ ] **Step 3: 写失败测试 tests/test_adapters.py**

```python
import os, sys, unittest, pathlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import adapters, store
FIX = pathlib.Path(__file__).parent / "fixtures"
CASES = [("jiayl", "https://jiayl.cc/subscriptions/gemini-pro-any-account"),
         ("parity", "https://parity.sirhao.top/catalog/brands/Antigravity/"),
         ("ai_melody", "https://ai-melody.shop/"),
         ("suzhe", "https://suzhe.ai/store"),
         ("hh8_public", "https://hh8.ai/")]

class TestAdapters(unittest.TestCase):
    def test_each_adapter_yields_valid_offers(self):
        for name, base in CASES:
            with self.subTest(adapter=name):
                text = (FIX / (name.replace("_public", "") + ".html")).read_text(encoding="utf-8")
                offers = getattr(adapters, name)(text, base)
                self.assertIsInstance(offers, list)
                if name == "hh8_public" and not offers:
                    continue  # 登录墙无公开商品允许 0（collect 会标 parse-zero）
                self.assertGreater(len(offers), 0)
                for o in offers:
                    self.assertIn(o["line"], store.LINES)
                    self.assertIn(o["deal_type"], store.DEAL_TYPES)
                    self.assertIsInstance(o["price_cny"], (int, float))
                    self.assertGreaterEqual(o["price_cny"], 0)
                    self.assertTrue(o["source_url"].startswith("http"))
                    self.assertTrue(o["title"].strip())

    def test_jiayl_sanity_anchor(self):
        text = (FIX / "jiayl.html").read_text(encoding="utf-8")
        offers = adapters.jiayl(text, CASES[0][1])
        self.assertTrue(any(o["price_cny"] <= 40 and o["deal_type"] == "finished_account"
                            for o in offers))

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 4: 跑测试确认失败**

Run: `& $py -m unittest tests.test_adapters -v`
Expected: ERROR（ModuleNotFoundError: adapters）

- [ ] **Step 5: 实现 scripts/adapters.py**

公共助手（完整代码）：

```python
"""五源适配器：lxml.html 解析公开目录/报价列表。"""
import re
from urllib.parse import urljoin
from lxml import html as LH
import store

def abs_url(base, href):
    return urljoin(base, href or "")

def parse_price(text):
    m = re.search(r"(\d+(?:\.\d+)?)", (text or "").replace(",", ""))
    return (float(m.group(1)) if m else 0.0), ("" if m else "价格见源站")

def guess_line(title):
    t = title.lower()
    for key, kw in (("gemini", "gemini"), ("chatgpt", "chatgpt"), ("claude", "claude"),
                    ("antigravity", "antigravity"), ("cursor", "cursor"), ("grok", "grok"),
                    ("midjourney", "midjourney"), ("api_relay", "api")):
        if kw in t: return key
    return "other"

def guess_type(text):
    t = (text or "").lower()
    for key, kws in (("finished_account", ("成品号", "成品", "独享号")),
                     ("shared_account", ("合租", "共享")),
                     ("mirror_relay", ("镜像", "relay", "中转")),
                     ("recharge", ("直充", "代充", "充值")),
                     ("card_key", ("卡密", "卡券", "兑换码")),
                     ("official_trial", ("免费试用", "试用", "免费")),
                     ("official_discount", ("教育", "学生", "优惠", "地区价")),
                     ("promo_code", ("促销码", "优惠码"))):
        if any(k in t for k in kws): return key
    return None

def make_offer(title, price, price_note, url, kind, **kw):
    dt = guess_type(title + " " + kw.get("delivery", ""))
    defaulted = dt is None
    if defaulted:
        dt = "card_key" if kind == "shop" else "finished_account"
    o = dict(title=store.norm_title(title), line=guess_line(title), deal_type=dt,
             price_cny=price, price_note=price_note, source_url=url,
             notes="类型待人工核对" if defaulted else "")
    o.update(kw)
    return o
```

每源函数：`doc = LH.fromstring(text)`；用 Step 2 标定的选择器常量取行/卡节点；逐节点取标题文本、价格文本（parse_price）、href（abs_url）、卖家/质保/交付/时长文本；`make_offer(..., kind=src kind)` 组装列表。jiayl/parity 为 comparison：报价行含交付方式与卖家；ai_melody/suzhe 为 shop：商品卡含分类名（可作 tags）；hh8_public 仅登录页公开商品区，无则 `[]`。
注册：末尾 `REGISTRY = {"jiayl": jiayl, "parity": parity, "ai_melody": ai_melody, "suzhe": suzhe, "hh8_public": hh8_public}`；collect.py 顶部加 `import adapters` 与 `ADAPTERS.update(adapters.REGISTRY)`。

- [ ] **Step 6: 跑测试确认通过**

Run: `& $py -m unittest tests.test_adapters -v`
Expected: OK（subTest 全绿；hh8 允许 0）

- [ ] **Step 7: 真跑一次采集验证**

Run: `& $py scripts/collect.py`
Expected: 各源 count>0（hh8 可 0 带 parse-zero/robots 记录）；data/offers.json 非空；meta.sources 有记录。

- [ ] **Step 8: Commit**

`git add scripts/adapters.py scripts/collect.py tests/fixtures tests/test_adapters.py data; git commit -m "feat: five source adapters + first live collection"`

---

### Task 5: 静态生成器 build.py（TDD）

**执行顺序裁定（2026-12-25）：** 先执行 Task 6 再执行 Task 5（build 需复制 scripts/assets/，而 assets 由 Task 6 创建）；本地预览 HTTP 校验在 Task 5 末执行。

**Files:** Create: `scripts/build.py`, `tests/test_build.py`

**Interfaces:** Consumes: store 枚举/标签/DISCLAIMER/HIGH_RISK_NOTE、data 三文件。Produces: `build.build(data_dir="data", out_dir="site")->dict 页面清单`；生成 `index.html`、`c/<line>.html`、`c/<type>.html`（仅有 offer 的枚举）、`sources.html`、`updates.html`、`about.html`、`assets/*`（复制 scripts/assets）、`data/offers.json`（全量含 archived）。页面 body 带 `data-line`/`data-type` 初始过滤属性；卡片含风险徽章与 high 附注；footer 含 DISCLAIMER 逐字。

- [ ] **Step 1: 写失败测试 tests/test_build.py**

```python
import os, sys, json, tempfile, unittest, pathlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import build, store

def seed(d):
    offers = [
        dict(id="a1", title="Gemini Pro 成品号", line="gemini", deal_type="finished_account",
             risk="high", price_cny=38.5, source="jiayl", source_url="https://jiayl.cc/x",
             seller="小北Ai", warranty="未注明", duration="unknown", delivery="成品账号",
             price_note="", tags=[], notes="", first_seen="2026-12-25", last_seen="2026-12-25",
             status="active", price_history=[{"date": "2026-12-25", "price": 38.5}]),
        dict(id="a2", title="ChatGPT Plus 卡密", line="chatgpt", deal_type="card_key",
             risk="medium", price_cny=53.0, source="ai_melody", source_url="https://ai-melody.shop/y",
             seller="April", warranty="质保30天", duration="1月", delivery="卡密",
             price_note="", tags=[], notes="", first_seen="2026-12-20", last_seen="2026-12-20",
             status="stale", price_history=[{"date": "2026-12-20", "price": 53.0}]),
        dict(id="a3", title="旧合租", line="claude", deal_type="shared_account",
             risk="high", price_cny=20.0, source="suzhe", source_url="https://suzhe.ai/z",
             seller="", warranty="", duration="", delivery="", price_note="", tags=[], notes="",
             first_seen="2026-12-01", last_seen="2026-12-01", status="archived",
             price_history=[{"date": "2026-12-01", "price": 20.0}]),
    ]
    store.save_json(os.path.join(d, "offers.json"), offers)
    store.save_json(os.path.join(d, "sources.json"), {"sources": [
        {"key": "jiayl", "name": "价引力", "url": "https://jiayl.cc/", "kind": "comparison",
         "adapter": "jiayl", "tier": "fixed", "last_success": "2026-12-25T08:00:00+08:00", "note": ""}]})
    store.save_json(os.path.join(d, "meta.json"), {
        "last_collect_iso": "2026-12-25T08:00:00+08:00", "last_collect_date_cn": "2026-12-25",
        "sources": {"jiayl": {"count": 1, "error": None}},
        "last_changes": {"added": ["a1"], "price_changed": [], "revived": []}})

class TestBuild(unittest.TestCase):
    def test_pages_and_content(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = os.path.join(d, "site")
            pages = build.build(d, out)
            idx = pathlib.Path(out, "index.html").read_text(encoding="utf-8")
            self.assertIn("Gemini Pro 成品号", idx)
            self.assertIn(store.RISK_LABELS["high"], idx)
            self.assertIn(store.HIGH_RISK_NOTE, idx)
            self.assertIn(store.DISCLAIMER, idx)
            self.assertIn("疑似下架", idx)          # stale 徽章
            self.assertNotIn("旧合租", idx)          # archived 默认不服务端渲染
            data = json.loads(pathlib.Path(out, "data", "offers.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data), 3)           # 客户端含 archived 供开关
            self.assertTrue(pathlib.Path(out, "c", "gemini.html").exists())
            self.assertTrue(pathlib.Path(out, "c", "card_key.html").exists())
            self.assertFalse(pathlib.Path(out, "c", "grok.html").exists())
            upd = pathlib.Path(out, "updates.html").read_text(encoding="utf-8")
            self.assertIn("Gemini Pro 成品号", upd)  # 今日新增
            abt = pathlib.Path(out, "about.html").read_text(encoding="utf-8")
            self.assertIn(store.DISCLAIMER, abt)
            self.assertTrue(pathlib.Path(out, "assets", "app.js").exists())
            self.assertIn("index.html", pages)

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `& $py -m unittest tests.test_build -v`
Expected: ERROR（ModuleNotFoundError: build）

- [ ] **Step 3: 实现 scripts/build.py**

要点：`html.escape` 所有动态文本；卡片模板函数 `card(o)` 含标题/价格（¥{price:.2f}，0 显示"免费"）/line+type 标签/风险徽章/卖家/质保/时长/源站链接（rel="noopener noreferrer" target="_blank"）/last_seen/疑似下架徽章/high 附注；`page(title, body, extra_head="", data_attrs="")` 统一布局：header 导航（首页 index.html、分类索引 #categories、源站 sources.html、更新日志 updates.html、关于 about.html）、筛选条（search input#q、select#line/#type/#risk/#band、select#sort、label checkbox#archived）、`<main id="list">` 服务端卡片、`<script type="module" src="assets/app.js">`、footer DISCLAIMER + "数据更新于 {meta.last_collect_iso}"。分类页复用 page 但 body data-line/data-type 预置且服务端只渲染该分类 active+stale。updates.html：今日新增（first_seen==today）、降价/涨价（price_history 末两条对比）、疑似下架列表。sources.html：源站表（名称/类型/tier/最近成功/备注/链接）。about.html：定位说明+分类口径+DISCLAIMER+采集礼仪说明。build 返回 {相对路径: True}。复制 scripts/assets → out/assets；data/offers.json 全量复制。

- [ ] **Step 4: 跑测试确认通过**

Run: `& $py -m unittest tests.test_build -v`
Expected: OK

- [ ] **Step 5: Commit**

`git add scripts/build.py tests/test_build.py; git commit -m "feat: static site generator with categories, risk badges, disclaimer"`

---

### Task 6: 前端 assets（filter.js 纯函数 TDD + app.js/style.css）与本地预览

**执行顺序裁定（2026-12-25）：** 本任务先于 Task 5 执行；Step 6 预览校验移至 Task 5 末，本任务跳过 Step 6。

**Files:** Create: `scripts/assets/filter.js`, `scripts/assets/app.js`, `scripts/assets/style.css`, `tests/test_filter.mjs`

**Interfaces:** Consumes: site/data/offers.json 结构（Task 2/5）。Produces: `filter.js` export `bandOf(p)`, `applyFilters(offers,f)`, `sortOffers(list,key)`；f={q,line,type,risk,band,showArchived}；sort key="updated"|"price_asc"|"price_desc"。app.js 读 body data-line/data-type 初始化筛选，fetch("data/offers.json") 渲染卡片（escape 同 build 口径），绑定筛选/排序/归档开关事件。

- [ ] **Step 1: 写失败测试 tests/test_filter.mjs**

```js
import test from "node:test";
import assert from "node:assert/strict";
import { applyFilters, sortOffers, bandOf } from "../scripts/assets/filter.js";

const O = (id, over = {}) => ({ id, title: "T" + id, line: "gemini", deal_type: "card_key",
  risk: "medium", price_cny: 10, status: "active", last_seen: "2026-12-25",
  seller: "", tags: [], ...over });

test("archived hidden by default, shown with flag", () => {
  const list = [O("a"), O("b", { status: "archived" })];
  assert.equal(applyFilters(list, {}).length, 1);
  assert.equal(applyFilters(list, { showArchived: true }).length, 2);
});
test("filters combine", () => {
  const list = [O("a"), O("b", { line: "chatgpt" }), O("c", { risk: "high" }), O("d", { price_cny: 0 })];
  assert.deepEqual(applyFilters(list, { line: "gemini", risk: "medium", band: "le10" }).map(o => o.id), ["a"]);
  assert.deepEqual(applyFilters(list, { band: "free" }).map(o => o.id), ["d"]);
});
test("search matches title/seller/tags case-insensitive", () => {
  const list = [O("a", { title: "Gemini Pro", seller: "XiaoBei", tags: ["不限地区"] })];
  assert.equal(applyFilters(list, { q: "xiaobei" }).length, 1);
  assert.equal(applyFilters(list, { q: "不限地区" }).length, 1);
  assert.equal(applyFilters(list, { q: "nope" }).length, 0);
});
test("sort keys", () => {
  const list = [O("a", { price_cny: 30, last_seen: "2026-12-24" }),
                O("b", { price_cny: 10, last_seen: "2026-12-25" }),
                O("c", { price_cny: 20, last_seen: "2026-12-25" })];
  assert.deepEqual(sortOffers(list, "price_asc").map(o => o.id), ["b", "c", "a"]);
  assert.deepEqual(sortOffers(list, "price_desc").map(o => o.id), ["a", "c", "b"]);
  assert.deepEqual(sortOffers(list, "updated").map(o => o.id), ["b", "c", "a"]);
});
test("bandOf boundaries", () => {
  assert.equal(bandOf(0), "free"); assert.equal(bandOf(10), "le10");
  assert.equal(bandOf(50), "le50"); assert.equal(bandOf(100), "le100"); assert.equal(bandOf(101), "gt100");
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `& $node --test tests/test_filter.mjs`
Expected: FAIL（Cannot find module filter.js）

- [ ] **Step 3: 实现 filter.js**

```js
export function bandOf(p) {
  if (p === 0) return "free";
  if (p <= 10) return "le10";
  if (p <= 50) return "le50";
  if (p <= 100) return "le100";
  return "gt100";
}
export function applyFilters(offers, f = {}) {
  const q = (f.q || "").trim().toLowerCase();
  return offers.filter(o => {
    if (!f.showArchived && o.status === "archived") return false;
    if (f.line && o.line !== f.line) return false;
    if (f.type && o.deal_type !== f.type) return false;
    if (f.risk && o.risk !== f.risk) return false;
    if (f.band && bandOf(o.price_cny) !== f.band) return false;
    if (q) {
      const hay = (o.title + " " + (o.seller || "") + " " + (o.tags || []).join(" ")).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}
export function sortOffers(list, key = "updated") {
  const l = [...list];
  if (key === "price_asc") l.sort((a, b) => a.price_cny - b.price_cny);
  else if (key === "price_desc") l.sort((a, b) => b.price_cny - a.price_cny);
  else l.sort((a, b) => (b.last_seen || "").localeCompare(a.last_seen || "") || a.price_cny - b.price_cny);
  return l;
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `& $node --test tests/test_filter.mjs`
Expected: pass 5

- [ ] **Step 5: 实现 app.js 与 style.css**

app.js：`import {applyFilters,sortOffers} from "./filter.js"`；启动 fetch("data/offers.json")；状态从 body dataset 与控件初值；render() 用与 build.card 同结构的模板字符串（escape 函数本地实现）；监听 input/change；显示计数"共 N 条"；空结果提示。style.css：CSS 变量配色（深色头部+浅色卡片）、grid auto-fill minmax(260px,1fr)、徽章色 low绿/medium橙/high红、stale 灰边、移动端单列、筛选条 sticky。无外部字体/CDN。

- [ ] **Step 6: 本地预览 HTTP 校验（裁定：移至 Task 5 末执行；本任务跳过）**

Run: `& $py scripts/build.py`；后台 job `& $py -m http.server 8710 -d site`；
`Invoke-WebRequest http://127.0.0.1:8710/ -UseBasicParsing | Select-Object StatusCode` 与 `/data/offers.json`、`/c/gemini.html`、`/assets/app.js`
Expected: 全 200；首页内容含免责声明。把预览 URL 给用户看（视觉验收）。

- [ ] **Step 7: Commit**

`git add scripts/assets tests/test_filter.mjs; git commit -m "feat: vanilla JS filters/search/sort + responsive styles"`

---

### Task 7: GitHub Actions 双 workflow + 本机定时任务 + RUNBOOK

**Files:** Create: `.github/workflows/deploy-pages.yml`, `.github/workflows/daily-fallback.yml`, `docs/RUNBOOK.md`

**Interfaces:** Consumes: collect.main CLI、build.build。Produces: Pages 发布流水线；兜底流水线；DSH schedule（每天 08:00 Asia/Shanghai，target=new）。

- [ ] **Step 1: 写 deploy-pages.yml**

```yaml
name: deploy-pages
on:
  push: { branches: [main] }
  workflow_dispatch:
permissions: { contents: read, pages: write, id-token: write }
concurrency: { group: pages, cancel-in-progress: true }
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: { name: github-pages, url: "${{ steps.deployment.outputs.page_url }}" }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install lxml
      - run: python scripts/build.py
      - uses: actions/configure-pages@v5
        with: { enablement: true }
      - uses: actions/upload-pages-artifact@v3
        with: { path: site }
      - id: deployment
        uses: actions/deploy-pages@v4
```

- [ ] **Step 2: 写 daily-fallback.yml**

```yaml
name: daily-fallback
on:
  schedule: [{ cron: "0 4 * * *" }]
  workflow_dispatch:
permissions: { contents: write }
concurrency: { group: daily-fallback, cancel-in-progress: false }
jobs:
  fallback:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install lxml
      - run: python scripts/collect.py --sources-only --if-stale
      - run: python scripts/build.py
      - name: commit if changed
        run: |
          git config user.name "ai-yangmao-bot"
          git config user.email "actions@users.noreply.github.com"
          git add data
          if git diff --cached --quiet; then echo "no change"; else
            git commit -m "chore: daily fallback collection"
            git pull --rebase origin main
            git push
          fi
```

- [ ] **Step 3: 写 docs/RUNBOOK.md**

内容：每日 agent 流程（08:00 任务 prompt 指向本文件）：⓪ 网络自检（直连或经代理任一返回 200，否则报告 blocker 并停止，不猜数据）；① `git pull --rebase`；② 跑 `& $py scripts/collect.py`；③ 全网发现：轮换搜索词表（"ChatGPT Plus 卡密 低价"/"Gemini Pro 成品号 报价"/"Claude Pro 合租"/"AI 订阅 比价 卡网"/"Antigravity 订阅 低价" 等，每日取 3-5 个），候选新源须有公开目录→登记 data/sources.json（tier=discovered, adapter 选最接近的或新增适配器并补 fixture+测试）；④ 核对 high 风险 offer 标注与 notes；⑤ `& $py scripts/build.py`；⑥ `git add data; git commit -m "chore: daily collection YYYY-MM-DD"; git pull --rebase; git push`；⑦ 汇报摘要（各源条数/新增/降价/失败源/新发现源）。预算 15–30 分钟；失败源不清空数据。附命令别名与测试命令。

- [ ] **Step 4: push 并验证 Pages 流水线**

Run: `git add .github docs/RUNBOOK.md; git commit -m "feat: pages deploy + daily fallback workflows, runbook"; git push`
Run: `gh run watch --exit-status`（取最新 deploy-pages run）
Expected: deploy 成功；`gh api repos/waitaoxiao985/ai-yangmao/pages --jq .html_url` 返回 https://waitaoxiao985.github.io/ai-yangmao/

- [ ] **Step 5: 创建本机定时任务**

用 schedule_create：title="每日采集 AI 羊毛并更新站点"；rrule=`DTSTART;TZID=Asia/Shanghai:20261226T080000\nRRULE:FREQ=DAILY`；target=new；prompt="按 E:\Auto_business\docs\RUNBOOK.md 执行每日采集与更新（预算15-30分钟），完成后汇报摘要。"
验证：schedule_list 含该任务且 next occurrence 为次日 08:00。

- [ ] **Step 6: Commit（如有 RUNBOOK 修订）**

`git add -A; git commit -m "docs: runbook final" ; git push`（无改动则跳过）

---

### Task 8: 种子全量运行 + 兜底验证 + 终检

**Files:** Modify: data/*（运行产物）；无新代码。

- [ ] **Step 1: 全量采集+生成+push**

**前提：** 网络自检通过（Global Constraints 网络前提）；否则本任务 BLOCKED 待用户修复 Clash。

Run: `& $py scripts/collect.py; & $py scripts/build.py; git add data; git commit -m "chore: seed collection"; git pull --rebase; git push`
Expected: offers>0；deploy-pages 触发成功。

- [ ] **Step 2: 线上验证**

Run: `Invoke-WebRequest https://waitaoxiao985.github.io/ai-yangmao/ -UseBasicParsing | Select-Object StatusCode, @{n='len';e={$_.Content.Length}}`；再取 `/data/offers.json` 校验含当日 last_seen。
Expected: 200 且内容含免责声明与当日数据。（若 github.io 也被 fake-ip 拦，改用 `gh api` 读 Pages build 状态 + 请用户浏览器验收。）

- [ ] **Step 3: 兜底跳过逻辑验证**

Run: `gh workflow run daily-fallback.yml`；`$rid = (gh run list --workflow=daily-fallback.yml --limit 1 --json databaseId --jq '.[0].databaseId')`；`gh run watch $rid --exit-status`
Expected: 日志含 "skip: already collected today"（因 Step 1 已更新今日）。

- [ ] **Step 4: 全测试回归**

Run: `& $py -m unittest discover -s tests -p "test_*.py" -v; & $node --test tests/test_filter.mjs`
Expected: 全绿。

- [ ] **Step 5: 终检代码审查**

派一个 reviewer subagent 对照 spec 检查：免责声明逐字、风险映射、stale 阈值、robots/限速、失败保留旧数据、无 CDN、无注册入口；发现问题修复后重跑 Step 4。

- [ ] **Step 6: 交付汇报**

给用户：Pages URL、本地预览 URL、定时任务排期、源站覆盖与失败源、开放项（hh8 登录态、Clash 模式确认）。
