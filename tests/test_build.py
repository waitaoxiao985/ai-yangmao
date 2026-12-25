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
             seller="s", warranty="", duration="", delivery="合租",
             price_note="", tags=[], notes="", first_seen="2026-12-01", last_seen="2026-12-01",
             status="archived", price_history=[]),
    ]
    (pathlib.Path(d)/"offers.json").write_text(json.dumps(offers, ensure_ascii=False), encoding="utf-8")
    (pathlib.Path(d)/"sources.json").write_text(json.dumps({"sources": [
        dict(key="jiayl", name="价引力", url="https://jiayl.cc/", kind="comparison", tier="fixed",
             last_success="2026-12-25", note="比价站")]}), encoding="utf-8")
    (pathlib.Path(d)/"meta.json").write_text(json.dumps({"last_changes": {"added": ["a1"], "price_changed": [], "revived": []}}), encoding="utf-8")

class TestBuild(unittest.TestCase):
    def test_pages_and_content(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d)
            out = pathlib.Path(d)/"site"
            pages = build.build(data_dir=d, out_dir=out)
            idx = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn("Gemini Pro 成品号", idx)
            self.assertIn("成品号", idx)                      # 类型徽章
            self.assertIn("高风险·封号/售后/ToS", idx)        # 风险徽章
            self.assertIn(store.HIGH_RISK_NOTE, idx)         # high 附注
            self.assertIn(store.DISCLAIMER, idx)             # footer 逐字
            self.assertIn('id="q"', idx); self.assertIn('id="archived"', idx)
            self.assertIn('src="assets/app.js"', idx)
            self.assertTrue((out/"assets"/"filter.js").exists())
            self.assertTrue((out/"data"/"offers.json").exists())
            self.assertIn("a3", (out/"data"/"offers.json").read_text(encoding="utf-8"))  # 全量含 archived
            self.assertTrue((out/"c"/"gemini.html").exists())
            self.assertTrue((out/"c"/"finished_account.html").exists())
            g = (out/"c"/"gemini.html").read_text(encoding="utf-8")
            self.assertIn('data-line="gemini"', g)
            for name in ("sources.html", "updates.html", "about.html"):
                self.assertTrue((out/name).exists())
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

if __name__ == "__main__":
    unittest.main()
