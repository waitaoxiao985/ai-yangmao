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

if __name__ == "__main__":
    unittest.main()
