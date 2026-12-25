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
    def test_removes_orphan_category_pages_on_rebuild(self):
        # 当某分类（如 official_trial）不再有任何非归档 offer 时，增量重建须删除旧的 c/<type>.html，
        # 防止历史死链/缺货卡片继续通过旧分类页 URL 被访问。
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = os.path.join(d, "site")
            build.build(d, out)
            self.assertTrue(pathlib.Path(out, "c", "card_key.html").exists())
            only = json.loads(pathlib.Path(d, "offers.json").read_text(encoding="utf-8"))[:1]
            store.save_json(os.path.join(d, "offers.json"), only)
            build.build(d, out)
            self.assertTrue(pathlib.Path(out, "c", "finished_account.html").exists())
            self.assertFalse(pathlib.Path(out, "c", "card_key.html").exists(),
                             "不再含有效商品的旧分类页必须删除")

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

class TestXSS(unittest.TestCase):
    def test_escape(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            p = pathlib.Path(d)/"offers.json"
            offers = json.loads(p.read_text(encoding="utf-8"))
            offers[0]["title"] = '<script>alert(1)</script>'
            offers[0]["source_url"] = 'javascript:alert(1)'
            p.write_text(json.dumps(offers, ensure_ascii=False), encoding="utf-8")
            out = pathlib.Path(d)/"site"
            build.build(data_dir=d, out_dir=out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>alert(1)</script>", idx)
            self.assertIn("&lt;script&gt;", idx)
            self.assertNotIn('href="javascript:', idx)

class TestEmpty(unittest.TestCase):
    """Controller ruling: build must tolerate empty offers (live collection parked)."""
    def test_empty_offers(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d)/"offers.json").write_text("[]", encoding="utf-8")
            (pathlib.Path(d)/"sources.json").write_text(json.dumps({"sources": [
                dict(key="s", name="S", url="https://s.example/", kind="shop", tier="fixed",
                     last_success=None, note="")]}), encoding="utf-8")
            (pathlib.Path(d)/"meta.json").write_text("{}", encoding="utf-8")
            out = pathlib.Path(d)/"site"
            pages = build.build(data_dir=d, out_dir=out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn("暂无", idx)                       # friendly empty state
            self.assertIn(store.DISCLAIMER, idx)
            self.assertFalse(any(k.startswith("c/") for k in pages))  # no category pages
            cdir = out/"c"
            self.assertEqual(list(cdir.glob("*.html")) if cdir.exists() else [], [])
            for name in ("sources.html", "updates.html", "about.html"):
                self.assertTrue((out/name).exists(), name)
            self.assertTrue((out/"assets"/"app.js").exists())
            self.assertTrue((out/"assets"/"filter.js").exists())
            self.assertTrue((out/"assets"/"style.css").exists())
            self.assertEqual(json.loads((out/"data"/"offers.json").read_text(encoding="utf-8")), [])

    def test_missing_data_files(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)/"site"
            pages = build.build(data_dir=d, out_dir=out)   # no json files at all
            self.assertIn("index.html", pages)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn("暂无", idx)
            self.assertIn(store.DISCLAIMER, idx)
            self.assertEqual(json.loads((out/"data"/"offers.json").read_text(encoding="utf-8")), [])

class TestUpdates(unittest.TestCase):
    """meta.last_changes holds ID LISTS; updates.html must resolve them to offers."""
    def test_ids_resolved_to_offers(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            (pathlib.Path(d)/"meta.json").write_text(json.dumps({"last_changes": {
                "added": ["a1"], "price_changed": ["a2"], "revived": ["a3"], "gone": ["nope"]}}),
                encoding="utf-8")
            out = pathlib.Path(d)/"site"
            build.build(data_dir=d, out_dir=out)
            upd = (out/"updates.html").read_text(encoding="utf-8")
            self.assertIn("Gemini Pro 成品号", upd)
            self.assertIn("ChatGPT Plus 卡密", upd)
            self.assertIn("旧合租", upd)
            self.assertIn(store.DISCLAIMER, upd)

class TestCategoryIndex(unittest.TestCase):
    """Review fix 1: index nav #categories + section linking every emitted category page."""
    def test_index_categories_section(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn('href="#categories"', idx)
            self.assertIn('<section id="categories"', idx)
            self.assertIn("产品线", idx)
            self.assertIn("羊毛类型", idx)
            for rel in ("c/gemini.html", "c/chatgpt.html",
                        "c/finished_account.html", "c/card_key.html"):
                self.assertIn(f'href="{rel}"', idx)
            self.assertIn("Gemini（1）", idx)                # 计数
            self.assertIn("卡密（1）", idx)
            self.assertNotIn('href="c/grok.html"', idx)      # 无 offer 不发
            self.assertNotIn('href="c/claude.html"', idx)    # 仅 archived 不发
            g = (out/"c"/"gemini.html").read_text(encoding="utf-8")
            self.assertIn("../index.html#categories", g)     # 分类页回链

    def test_empty_categories_section(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d)/"offers.json").write_text("[]", encoding="utf-8")
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn('<section id="categories"', idx)
            self.assertIn("暂无", idx)                       # 空态
            self.assertNotIn('href="c/', idx)

class TestFooterTimestamp(unittest.TestCase):
    """Review fix 3: footer 数据更新于 meta.last_collect_iso, fallback 尚未采集."""
    def test_meta_timestamp(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn("数据更新于 2026-12-25T08:00:00+08:00", idx)

    def test_empty_meta_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn("数据更新于 尚未采集", idx)

class TestAboutTaxonomy(unittest.TestCase):
    """Review fix 4: about 页分类口径 + 采集礼仪."""
    def test_taxonomy_and_etiquette(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            about = (out/"about.html").read_text(encoding="utf-8")
            self.assertIn("分类口径", about)
            self.assertIn("采集礼仪", about)
            for label in ("Gemini", "API relay", "官方免费试用", "镜像 relay",
                          "低风险·官方渠道", "中风险·依赖商家质保", "高风险·封号/售后/ToS",
                          "免费", "≤¥10", "≤¥50", "≤¥100", "&gt;¥100"):
                self.assertIn(label, about)
            self.assertIn("robots.txt", about)
            self.assertIn("不登录", about)
            self.assertIn("限速", about)

class TestStaleUpdates(unittest.TestCase):
    """Review fix 5: updates.html 疑似下架 section (title + source + last_seen)."""
    def test_stale_section(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            upd = (out/"updates.html").read_text(encoding="utf-8")
            self.assertIn("疑似下架", upd)
            self.assertIn("ChatGPT Plus 卡密", upd)
            self.assertIn("ai_melody", upd)
            self.assertIn("2026-12-20", upd)

class TestFrontendContract(unittest.TestCase):
    """Binding Task 6 contract: filter controls, count, list container, body attrs, assets."""
    def test_controls_and_assets(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d)/"site"
            build.build(d, out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            for cid in ("q", "line", "type", "risk", "band", "sort", "archived"):
                self.assertIn(f'id="{cid}"', idx)
            self.assertIn('id="count"', idx)
            self.assertIn('<main id="list">', idx)
            self.assertIn('src="assets/app.js"', idx)
            self.assertTrue((out/"assets"/"filter.js").exists())
            self.assertTrue((out/"assets"/"style.css").exists())
            g = (out/"c"/"gemini.html").read_text(encoding="utf-8")
            self.assertIn('data-line="gemini"', g)
            t = (out/"c"/"card_key.html").read_text(encoding="utf-8")
            self.assertIn('data-type="card_key"', t)
            self.assertTrue((out/"c"/"finished_account.html").exists())
            for name in ("sources.html", "updates.html", "about.html"):
                self.assertTrue((out/name).exists(), name)

class TestSafeUrl(unittest.TestCase):
    """最终修复 wave 2(a)：safe_url 仅放行 http/https，危险 scheme 置空→纯文本。"""
    def test_dangerous_schemes_neutralized(self):
        for u in ("javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,<script>",
                  "vbscript:x", "file:///etc/passwd", ""):
            self.assertEqual(build.safe_url(u), "", u)
            out = build.link(u, "点我")
            self.assertNotIn("<a ", out, u)
            self.assertEqual(out, "点我")

    def test_http_https_kept_with_rel_target(self):
        for u in ("https://jiayl.cc/x", "http://example.com/y"):
            self.assertEqual(build.safe_url(u), u)
            out = build.link(u, "源站")
            self.assertIn(f'href="{u}"', out)
            self.assertIn('rel="noopener noreferrer"', out)
            self.assertIn('target="_blank"', out)


class TestVerbatimLabels(unittest.TestCase):
    """最终修复 wave 2(b)：store 逐字标签同时出现在 build 输出与 app.js 源码。"""
    def test_labels_in_build_output_and_appjs(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            idx = (out / "index.html").read_text(encoding="utf-8")
            about = (out / "about.html").read_text(encoding="utf-8")
            appjs = pathlib.Path(build.ASSETS_DIR, "app.js").read_text(encoding="utf-8")
            for label in store.RISK_LABELS.values():
                self.assertIn(label, about)   # about 渲染全部风险标签
                self.assertIn(label, appjs)
            self.assertIn(store.HIGH_RISK_NOTE, idx)   # 高风险卡片
            self.assertIn(store.HIGH_RISK_NOTE, appjs)
            self.assertIn(store.DISCLAIMER, idx)       # 页脚
            self.assertIn(store.DISCLAIMER, appjs)     # 跨文件逐字漂移守卫


class TestCategoryIsolation(unittest.TestCase):
    """最终修复 wave 2(d)：分类页服务端仅渲染本类 offer。"""
    def test_category_pages_only_own_offers(self):
        with tempfile.TemporaryDirectory() as d:
            offers = [
                dict(id="g1", title="Gemini独占标题", line="gemini", deal_type="finished_account",
                     risk="high", price_cny=38.5, source="jiayl", source_url="https://jiayl.cc/g",
                     seller="", warranty="", duration="", delivery="", price_note="", tags=[], notes="",
                     first_seen="2026-12-25", last_seen="2026-12-25", status="active",
                     price_history=[{"date": "2026-12-25", "price": 38.5}]),
                dict(id="c1", title="ChatGPT独占标题", line="chatgpt", deal_type="card_key",
                     risk="medium", price_cny=53.0, source="ai_melody", source_url="https://ai-melody.shop/c",
                     seller="", warranty="", duration="", delivery="", price_note="", tags=[], notes="",
                     first_seen="2026-12-25", last_seen="2026-12-25", status="active",
                     price_history=[{"date": "2026-12-25", "price": 53.0}]),
            ]
            store.save_json(os.path.join(d, "offers.json"), offers)
            store.save_json(os.path.join(d, "sources.json"), {"sources": []})
            store.save_json(os.path.join(d, "meta.json"), {})
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            g = (out / "c" / "gemini.html").read_text(encoding="utf-8")
            c = (out / "c" / "chatgpt.html").read_text(encoding="utf-8")
            self.assertIn("Gemini独占标题", g)
            self.assertNotIn("ChatGPT独占标题", g)
            self.assertIn("ChatGPT独占标题", c)
            self.assertNotIn("Gemini独占标题", c)
            fa = (out / "c" / "finished_account.html").read_text(encoding="utf-8")
            self.assertIn("Gemini独占标题", fa)
            self.assertNotIn("ChatGPT独占标题", fa)


class TestCardTagsNotes(unittest.TestCase):
    """最终修复 wave 2(e)/1：服务端卡片渲染 tags chips 与 notes muted 行。"""
    def test_renders_tags_and_notes(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            p = pathlib.Path(d) / "offers.json"
            offers = json.loads(p.read_text(encoding="utf-8"))
            offers[0]["tags"] = ["缺货", "超过有效期未核验"]
            offers[0]["notes"] = "超过有效期未核验；类型待人工核对"
            p.write_text(json.dumps(offers, ensure_ascii=False), encoding="utf-8")
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            idx = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('<span class="tag">缺货</span>', idx)
            self.assertIn('<span class="tag">超过有效期未核验</span>', idx)
            self.assertIn("超过有效期未核验；类型待人工核对", idx)   # notes 可见
            self.assertIn('class="notes muted"', idx)               # muted 行


class TestPriceNoteClass(unittest.TestCase):
    """最终修复 wave 1：price_note 统一用 price-note class（与 app.js 一致），style.css 已定义。"""
    def test_price_note_class(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            p = pathlib.Path(d) / "offers.json"
            offers = json.loads(p.read_text(encoding="utf-8"))
            offers[0]["price_note"] = "价格见源站"
            p.write_text(json.dumps(offers, ensure_ascii=False), encoding="utf-8")
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            idx = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('<span class="price-note">价格见源站</span>', idx)
            css = pathlib.Path(build.ASSETS_DIR, "style.css").read_text(encoding="utf-8")
            self.assertIn(".price-note", css)


class TestAboutUA(unittest.TestCase):
    """最终修复 wave 5：about 采集礼仪 增加模拟浏览器 UA 透明度说明。"""
    def test_ua_transparency_sentence(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            about = (out / "about.html").read_text(encoding="utf-8")
            self.assertIn("采集使用模拟浏览器 User-Agent 以通过源站 bot 过滤；仅抓取公开页面，遵守 robots.txt，不登录、不绕付费墙。", about)

def seed_many(d, n=40):
    """n 条非归档报价（价格 0..n-1，last_seen 相同 → updated 按价格升序 m00..m39），外加 1 条归档。"""
    offers = []
    for i in range(n):
        offers.append(dict(
            id=f"m{i:02d}", title=f"批量报价-{i:02d}", line="chatgpt" if i % 2 == 0 else "gemini",
            deal_type="card_key", risk="medium", price_cny=float(i), source="jiayl",
            source_url=f"https://jiayl.cc/p/{i}", seller="商家A", warranty="质保30天",
            duration="1月", delivery="卡密", price_note="",
            tags=["现货已核"] if i in (0, 5, 15) else [],
            notes="备注" + str(i) if i == 1 else "",
            first_seen="2026-12-25", last_seen="2026-12-25", status="active",
            price_history=[]))
    offers.append(dict(
        id="arch1", title="归档专用标题XYZ", line="chatgpt", deal_type="card_key",
        risk="low", price_cny=1.0, source="jiayl", source_url="https://jiayl.cc/arch",
        seller="", warranty="", duration="", delivery="", price_note="", tags=[],
        notes="", first_seen="2026-12-01", last_seen="2026-12-01", status="archived",
        price_history=[]))
    store.save_json(os.path.join(d, "offers.json"), offers)
    store.save_json(os.path.join(d, "sources.json"), {"sources": [
        {"key": "jiayl", "name": "价引力", "url": "https://jiayl.cc/", "kind": "comparison",
         "adapter": "jiayl", "tier": "fixed", "last_success": "2026-12-25T08:00:00+08:00", "note": ""}]})
    store.save_json(os.path.join(d, "meta.json"), {
        "last_collect_iso": "2026-12-25T08:00:00+08:00", "last_collect_date_cn": "2026-12-25",
        "sources": {}, "last_changes": {"added": [], "price_changed": [], "revived": [], "pruned": []}})


class TestUIRedesign(unittest.TestCase):
    def build_many(self, n=40):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        seed_many(self._tmp.name, n)
        out = os.path.join(self._tmp.name, "site")
        build.build(self._tmp.name, out)
        return pathlib.Path(out)

    def test_index_renders_only_first_30_cards_and_load_more_bar(self):
        import re
        out = self.build_many(40)
        idx = (out / "index.html").read_text(encoding="utf-8")
        m = re.search(r'<main id="list">(.*?)</main>', idx, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        self.assertEqual(body.count("<article"), 30)
        self.assertIn('data-id="m00"', body)
        self.assertIn('data-id="m29"', body)
        self.assertNotIn('data-id="m30"', body)
        self.assertNotIn("批量报价-30", idx)          # 第 31 条不进首屏 HTML
        self.assertNotIn("归档专用标题XYZ", idx)       # archived 不预渲染
        self.assertIn('id="load-more-bar"', idx)
        self.assertIn('id="load-more"', idx)
        self.assertIn("已显示 30 / 40 条", idx)
        self.assertNotRegex(idx, r'id="load-more-bar"[^>]*hidden')

    def test_load_more_hidden_when_total_fits_first_page(self):
        out = self.build_many(12)
        idx = (out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(idx.count("<article"), 12)
        self.assertIn('id="load-more-bar" hidden', idx)

    def test_theme_bootstrap_before_stylesheet_and_switcher_buttons(self):
        out = self.build_many(5)
        for name in ("index.html", "c/chatgpt.html", "sources.html", "updates.html", "about.html"):
            h = (out / name).read_text(encoding="utf-8")
            self.assertIn('data-theme-choice="light"', h, name)
            self.assertIn('data-theme-choice="auto"', h, name)
            self.assertIn('data-theme-choice="dark"', h, name)
            head = h.split("</head>")[0]
            css_pos = head.find("assets/style.css")
            boot_pos = head.find("aym_theme")
            self.assertGreater(boot_pos, 0, f"{name} head 缺内联防闪烁主题脚本")
            self.assertLess(boot_pos, css_pos, f"{name} 主题脚本必须在 CSS 之前执行")
            self.assertIn("prefers-color-scheme", head)

    def test_shell_wraps_filters_and_list_with_controls(self):
        out = self.build_many(40)
        idx = (out / "index.html").read_text(encoding="utf-8")
        i_shell = idx.find('<div class="shell')
        i_filters = idx.find('class="filters')
        i_main = idx.find('<main id="list">')
        self.assertTrue(0 < i_shell < i_filters < i_main, "筛选区必须在 .shell 容器内且在列表上方")
        for fid in ('id="q"', 'id="line"', 'id="type"', 'id="risk"', 'id="band"',
                    'id="sort"', 'id="archived"', 'id="count"'):
            self.assertIn(fid, idx)
        for key in ("updated", "price_asc", "price_desc", "free_first"):
            self.assertIn(f'data-sort="{key}"', idx)
        self.assertIn('data-view="grid"', idx)
        self.assertIn('data-view="list"', idx)
        self.assertIn('data-field="line"', idx)
        self.assertIn('data-line-chip="chatgpt"', idx)
        self.assertIn('data-line-chip="gemini"', idx)

    def test_quick_tiles_have_real_dynamic_counts(self):
        import re
        out = self.build_many(40)
        idx = (out / "index.html").read_text(encoding="utf-8")
        def block(attr):
            m = re.search(r'<button[^>]*' + attr + r'[^>]*>.*?</button>', idx, re.S)
            self.assertIsNotNone(m, attr)
            return m.group(0)
        self.assertRegex(block('data-quick-band="le10"'), r'data-tile-count="le10">11<')
        self.assertRegex(block('data-quick-verified="1"'), r'data-tile-count="verified">3<')
        self.assertRegex(block('data-quick-band="le50"'), r'data-tile-count="le50">40<')
        # 快捷磁贴是按钮而非跳转链接，不污染空态页的 href="c/ 检查

    def test_seen_controls_and_badge_placeholder(self):
        out = self.build_many(3)
        idx = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="hide-seen"', idx)
        self.assertIn('id="clear-seen"', idx)
        self.assertIn('class="badge seen-badge" hidden', idx)
        self.assertIn('data-id="m00"', idx)

    def test_card_html_structure_and_order_unified(self):
        o = dict(id="x1", title="测试免费", line="gemini", deal_type="card_key", risk="high",
                 price_cny=0, source="jiayl", source_url="https://jiayl.cc/a", seller="店",
                 warranty="", duration="unknown", delivery="卡密", price_note="底价",
                 tags=["现货已核"], notes="注意", last_seen="2026-12-25", status="active")
        h = build.card_html(o, {"jiayl": "价引力"})
        self.assertIn('data-id="x1"', h)
        self.assertIn('<p class="price free">免费 <span class="price-note">底价</span></p>', h)
        self.assertNotIn("unknown", h)  # 空/unknown 时长统一显示未注明
        self.assertIn("未注明", h)
        self.assertIn('class="badge seen-badge" hidden', h)
        self.assertIn('<p class="notes muted">注意</p>', h)
        order = ['class="badges"', 'class="title"', '<p class="price', 'class="stock-row', 'class="meta"',
                 'class="tags"', 'class="notes muted"', 'class="risk-note"', 'class="card-foot"']
        positions = [h.find(k) for k in order]
        self.assertTrue(all(p >= 0 for p in positions), f"缺少结构片段: {positions}")
        self.assertEqual(positions, sorted(positions), "卡片结构顺序必须与 app.js 完全一致")

    def test_category_pages_prefix_pagination_and_locked_field(self):
        import re
        out = self.build_many(40)
        c = (out / "c/chatgpt.html").read_text(encoding="utf-8")
        self.assertIn('data-prefix="../"', c)
        m = re.search(r'<main id="list">(.*?)</main>', c, re.S)
        self.assertEqual(m.group(1).count("<article"), 20)  # chatgpt 偶数下标 0..38 共 20 条
        self.assertIn('data-field="line" hidden', c)
        self.assertIn('href="../index.html"', c)
        self.assertIn('src="../assets/app.js"', c)
        self.assertIn('href="../index.html#categories"', c)
        idx = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-prefix=""', idx)

    def test_tables_wrapped_and_about_prose(self):
        out = self.build_many(5)
        self.assertIn('class="table-wrap"', (out / "sources.html").read_text(encoding="utf-8"))
        self.assertIn('class="prose"', (out / "about.html").read_text(encoding="utf-8"))

    def test_meta_description_and_open_graph_tags(self):
        out = self.build_many(5)
        for name in ("index.html", "c/chatgpt.html", "about.html"):
            h = (out / name).read_text(encoding="utf-8")
            head = h.split("</head>")[0]
            self.assertIn('<meta name="description" content="', head, name)
            self.assertIn('property="og:title"', head, name)
            self.assertIn('property="og:description"', head, name)
            self.assertIn('property="og:site_name"', head, name)


class TestStockRowRendering(unittest.TestCase):
    def _offer(self, **kw):
        o = dict(id="s1", title="库存测试商品", line="chatgpt", deal_type="card_key", risk="medium",
                 price_cny=10, source="s", source_url="https://example.com/x", seller="店",
                 warranty="未注明", duration="1月", delivery="卡密", price_note="",
                 tags=[], notes="", last_seen="2026-12-25", status="active")
        o.update(kw)
        return o

    def test_exact_low_listed_levels_and_unverified_text(self):
        ex = build.card_html(self._offer(stock_kind="exact", stock_qty=246, stock_text="库存 246 件",
                                         stock_checked_at="2026-12-25T20:47:11+08:00",
                                         stock_source="16688 商品接口"), {})
        self.assertIn('class="stock-row stock-exact"', ex)
        self.assertIn("库存 246 件", ex)
        self.assertIn("核验 12-25 20:47", ex)

        low = build.card_html(self._offer(stock_kind="exact", stock_qty=4, stock_text="库存 4 件",
                                          stock_checked_at="2026-12-25T20:47:11+08:00"), {})
        self.assertIn("stock-low", low)

        lst = build.card_html(self._offer(stock_kind="listed", stock_text="源站在售·未标库存数",
                                          stock_checked_at="2026-12-25T20:47:11+08:00"), {})
        self.assertIn("源站在售·未标库存数", lst)

        un = build.card_html(self._offer(stock_kind="exact", stock_qty=20, stock_text="库存 20 件",
                                         stock_checked_at="2026-12-25T18:00:00+08:00",
                                         stock_unverified=True), {})
        self.assertIn("上次核验 12-25 18:00", un)  # 本轮未核实，明示沿用上次时间

        legacy = build.card_html(self._offer(), {})
        self.assertIn('class="stock-row', legacy)
        self.assertIn("尚未核验", legacy)

        retry = build.card_html(self._offer(stock_attempt_at="2026-12-25T20:49:45+08:00", stock_unverified=True), {})
        self.assertIn("库存暂未核实", retry)

    def test_delist_reason_shown_between_stock_and_meta(self):
        h = build.card_html(self._offer(status="archived", unlisted=True, stock_kind="out",
                                        stock_text="已售罄", delist_reason="商家接口标记库存售罄",
                                        stock_checked_at="2026-12-25T20:47:11+08:00"), {})
        self.assertIn("stock-out", h)
        self.assertIn("下架原因：商家接口标记库存售罄", h)
        i_s = h.find('class="stock-row')
        i_d = h.find('class="delist-reason"')
        i_m = h.find('class="meta"')
        self.assertTrue(i_s >= 0 and i_s < i_d < i_m)

    def test_archived_label_and_stock_freshness_present(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            idx = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("显示归档/已下架", idx)
            self.assertIn('id="stock-freshness"', idx)

class TestProFeaturesMarkup(unittest.TestCase):
    def _offer(self, **kw):
        o = dict(id="p1", title="Pro测试商品", line="chatgpt", deal_type="card_key", risk="medium",
                 price_cny=10.0, source="s", source_url="https://example.com/p", seller="店",
                 warranty="未注明", duration="1月", delivery="卡密", price_note="",
                 tags=[], notes="", last_seen="2026-12-25", status="active")
        o.update(kw)
        return o

    def test_card_has_fav_star_and_copy_button_in_expected_slots(self):
        h = build.card_html(self._offer(), {})
        self.assertIn('data-fav-btn', h)
        self.assertIn('class="fav-btn"', h)
        self.assertIn('aria-pressed="false"', h)
        self.assertIn('data-copy-btn', h)
        self.assertIn('aria-label="复制商品标题"', h)
        self.assertIn('class="top-actions"', h)
        # fav 按钮在 badges 之后、title 之前；copy 按钮在去源站按钮附近（card-foot 内）
        self.assertTrue(h.find('class="badges"') < h.find('data-fav-btn') < h.find('class="title"'))
        self.assertTrue(h.find('data-copy-btn') < h.find('card-foot') + len('card-foot') + 400)
        i_copy = h.find('data-copy-btn')
        i_go = h.find('btn-go')
        self.assertTrue(h.find('class="card-foot"') < i_copy < i_go, "复制按钮应在 card-foot 内且位于去源站按钮之前")

    def test_price_flag_rules_for_diff_drop_rise_and_none(self):
        # 源站现价与挂牌不一致优先提示现价
        diff = build.price_flag_html(self._offer(price_cny=10.0, live_price=12.5))
        self.assertIn('class="price-flag price-diff"', diff)
        self.assertIn("现价 ¥12.50", diff)
        self.assertIn("10.00", diff)  # title 中包含挂牌原价供对照
        # 与挂牌一致，但相比上次源站价下降/上涨
        drop = build.price_flag_html(self._offer(price_cny=15.0, live_price=15.0, price_prev=20.0))
        self.assertIn('class="price-flag price-drop"', drop)
        self.assertIn("降价", drop)
        rise = build.price_flag_html(self._offer(price_cny=20.0, live_price=20.0, price_prev=15.0))
        self.assertIn('class="price-flag price-rise"', rise)
        self.assertIn("涨价", rise)
        # 价格未变动且无实时差异 -> 不显示多余旗标
        self.assertEqual(build.price_flag_html(self._offer(price_cny=10.0)), "")

    def test_price_flag_placed_inside_price_line_wrapper(self):
        h = build.card_html(self._offer(price_cny=10.0, live_price=15.0), {})
        self.assertIn('class="price-line"', h)
        i_line = h.find('class="price-line"')
        i_p = h.find('<p class="price')
        i_flag = h.find('class="price-flag')
        i_end = h.find('</div>', i_line)
        self.assertTrue(i_line < i_p < i_flag < i_end)

    def test_fav_only_share_toast_and_pulse_bar_on_page(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            # 注入一条巡检动态到 meta
            mp = pathlib.Path(d) / "meta.json"
            m = json.loads(mp.read_text(encoding="utf-8"))
            m["stock_watch_recent"] = [
                {"ts": "2026-12-25T21:45:00+08:00", "kind": "drop", "title": "<script>alert(1)</script>降价品", "text": "源站降价 ¥20.00 → ¥15.00"},
                {"ts": "2026-12-25T21:30:00+08:00", "kind": "delisted", "title": "下架测试品", "text": "已下架"},
            ]
            mp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            idx = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('id="fav-only"', idx)
            self.assertIn("只看收藏", idx)
            self.assertIn('id="share-view"', idx)
            self.assertIn('id="toast"', idx)
            self.assertIn('class="pulse-bar"', idx)
            self.assertIn("<summary", idx)
            self.assertIn("降价品", idx)
            self.assertNotIn("<script>alert(1)</script>", idx)  # 事件标题已转义

    def test_pulse_bar_empty_when_no_events(self):
        self.assertEqual(build.pulse_bar_html({}), "")

    def test_browse_url_helper_and_card_locate_link(self):
        # xychai 按标题映射到官方定价页 6 个真实分组锚点
        u1 = build.browse_url_for(self._offer(source="xychai", title="XYAI Claude Pro 月卡"))
        self.assertEqual(u1, "https://www.xychatai.com/pricing#claude")
        u2 = build.browse_url_for(self._offer(source="xychai", title="Codex 体验卡 天卡"))
        self.assertEqual(u2, "https://www.xychatai.com/pricing#codex")
        # mygpt_gemini 对应真实 h2 锚点
        u3 = build.browse_url_for(self._offer(source="mygpt_gemini", title="Gemini Ultra 5x 代充"))
        self.assertEqual(u3, "https://my-gpt.net/gemini#gm-plan-ultra-5x")
        # 普通商品无 browse_url 则不渲染定位链接
        plain = build.card_html(self._offer(), {})
        self.assertNotIn("src-browse", plain)
        # 有合法 browse_url 时渲染定位链接
        with_b = build.card_html(self._offer(browse_url=u1), {})
        self.assertIn('class="src-browse"', with_b)
        self.assertIn('href="https://www.xychatai.com/pricing#claude"', with_b)
        self.assertIn("定位套餐", with_b)

    def test_non_home_nav_category_link_and_updates_stock_events(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d) / "site"
            build.build(d, out)
            for name in ("sources.html", "about.html", "updates.html"):
                h = (out / name).read_text(encoding="utf-8")
                self.assertIn('href="index.html#categories"', h, name)
                self.assertNotIn('href="#categories"', h, f"{name} 非首页不应出现死锚点 #categories")

        offers = [dict(id="x1", title="正常商品", line="chatgpt", deal_type="card_key", risk="low",
                       price_cny=5, source_url="https://example.com/1", last_seen="2026-12-25", status="active")]
        meta_ev = {"last_changes": {},
                   "stock_watch_recent": [{"ts": "2026-12-25T23:10:00+08:00", "kind": "delisted",
                                           "title": "刚下架测试商品", "text": "已售罄"}]}
        u1 = build.updates_body(offers, meta_ev, {})
        self.assertIn("刚下架测试商品", u1)
        self.assertIn("已售罄", u1)
        self.assertNotIn("暂无更新记录", u1)
        # 找不到对应 offer 的旧 id 不输出裸哈希
        u2 = build.updates_body(offers, {"last_changes": {"added": ["abcdef123456deadbeef"]}}, {})
        self.assertNotIn("abcdef123456deadbeef", u2)

    def test_card_footer_dedup_and_aiapiprice_tier_note(self):
        h = build.card_html(self._offer(price_note=""), {})
        self.assertNotIn('class="updated muted"', h)
        h_ai = build.card_html(self._offer(source="aiapiprice", price_note=""), {})
        self.assertIn('<span class="price-note">最低档价</span>', h_ai)
        h_other = build.card_html(self._offer(source="xychai", price_note=""), {})
        self.assertNotIn("最低档价", h_other)

    def test_app_js_pro_tokens(self):
        appjs = (pathlib.Path(build.ASSETS_DIR) / "app.js").read_text(encoding="utf-8")
        for tok in ("aym_fav_v1", "applyFavFilter", "data-fav-btn", "data-copy-btn", "navigator.clipboard",
                    "showToast", "URLSearchParams", "replaceState", "popstate", "share-view", "fav-only",
                    "priceFlagHtml", "stock-freshness", "src-browse", "browse_url"):
            self.assertIn(tok, appjs, f"app.js 缺少 Pro token: {tok}")
        css = (pathlib.Path(build.ASSETS_DIR) / "style.css").read_text(encoding="utf-8")
        for tok in (".fav-btn", ".fav-btn.is-fav", ".top-actions", ".btn-copy", ".price-line",
                    ".price-flag", ".price-diff", ".price-drop", ".toast", ".pulse-bar"):
            self.assertIn(tok, css, f"style.css 缺少 Pro token: {tok}")

class TestCleanNotesDisplay(unittest.TestCase):
    def test_clean_notes_strips_raw_urls_and_garbled_warranty_prices(self):
        self.assertEqual(build.clean_notes(""), "")
        self.assertEqual(build.clean_notes(None), "")
        self.assertEqual(build.clean_notes("库存:充足"), "库存:充足")
        self.assertEqual(build.clean_notes("新店；商家现货库存 6 件"), "新店；商家现货库存 6 件")
        # 刮取的“质保最低”粘连多价格串（如 ¥26.992.3×、¥165033000.0×）：诚实指向源站，不编造数字
        self.assertEqual(
            build.clean_notes("质保最低 ¥26.992.3×保30天 · 月卡 · 详情 https://aiapiprice.com/gpt-go"),
            "质保分档报价详见源站说明")
        self.assertEqual(
            build.clean_notes("质保最低 ¥165033000.0×订阅质保 · 月卡 · 详情 https://aiapiprice.com/grok-x"),
            "质保分档报价详见源站说明")
        self.assertEqual(
            build.clean_notes("质保最低 ¥24.99保1小时 · 详情 https://aiapiprice.com/gpt-plus-team"),
            "质保分档报价详见源站说明")
        self.assertNotIn("http", build.clean_notes("说明文字 详情 https://example.com/a"))

    def test_card_html_uses_clean_notes_and_app_js_parity_helper(self):
        o = dict(id="n1", title="T", line="chatgpt", deal_type="card_key", risk="low",
                 price_cny=5, source="s", source_url="https://example.com/x", seller="a",
                 warranty="未注明", duration="1月", delivery="卡密", price_note="",
                 tags=[], notes="质保最低 ¥1.23.4×保30天 · 详情 https://aiapiprice.com/z",
                 last_seen="2026-12-25", status="active")
        h = build.card_html(o, {"s": "源"})
        self.assertIn("质保分档报价详见源站说明", h)
        self.assertNotIn("aiapiprice.com", h)
        appjs = pathlib.Path(build.ASSETS_DIR, "app.js").read_text(encoding="utf-8")
        self.assertIn("cleanNotes", appjs)

class TestAppJsContract(unittest.TestCase):
    def test_app_js_matches_redesign_contract(self):
        appjs = (pathlib.Path(build.ASSETS_DIR, "app.js")).read_text(encoding="utf-8")
        for token in ('PAGE_SIZE', 'beforeend', 'aym_seen_v1', 'aym_theme', 'aym_view',
                      'aym_hide_seen', 'data-sort', 'data-view', 'data-theme-choice',
                      'data-quick-band', 'data-quick-verified', 'data-line-chip',
                      'hide-seen', 'clear-seen', 'load-more', 'seen-badge', 'is-seen',
                      'dataset.prefix', 'free_first', 'data-id=', 'class="title"',
                      'stock-row', 'stock-freshness', 'stock_kind', 'stock_unverified'):
            self.assertIn(token, appjs, f"app.js 缺少契约片段: {token}")
        css = (pathlib.Path(build.ASSETS_DIR, "style.css")).read_text(encoding="utf-8")
        for token in (':root[data-theme="dark"]', 'prefers-color-scheme', '.card.is-seen',
                      '.seen-badge', 'view-list', 'bento-tiles', 'quick-tile', '.shell',
                      '.table-wrap', 'focus-visible', 'prefers-reduced-motion', '.price-note',
                      '.stock-row', '.stock-low', '.delist-reason', '.stock-freshness'):
            self.assertIn(token, css, f"style.css 缺少契约片段: {token}")

if __name__ == "__main__":
    unittest.main()
