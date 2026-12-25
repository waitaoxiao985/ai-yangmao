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
            with mock.patch.object(collect, "fetch") as fetch:
                rc = collect.main(["--data-dir", d, "--if-stale"])
            self.assertEqual(rc, 0)
            fetch.assert_not_called()

    def test_throttle_min_interval(self):
        collect._last[0] = collect.time.monotonic()
        collect._throttle(self.sleeper); collect._throttle(self.sleeper)
        self.assertTrue(any(1.9 <= s <= 2.1 for s in self.sleeps))

    def test_risk_filled_from_type(self):
        r = collect.run_source(SRC, fetcher=lambda u, **kw: "" if u.endswith("robots.txt") else "DATA",
                               sleeper=self.sleeper)
        self.assertEqual(r["offers"][0]["risk"], "high")

    def test_malformed_offer_isolated_keeps_old(self):
        # Task 4 hardening: an adapter offer missing deal_type must fail ONLY its
        # source (error string), never abort the run; pre-existing offers survive.
        def bad_adapter(text, base):
            return [dict(title="缺 deal_type 的报价", line="gemini",
                         price_cny=9.9, source_url=base + "/bad")]
        collect.ADAPTERS["bad"] = bad_adapter
        bad_src = dict(SRC, key="bad", adapter="bad")
        with mock.patch.object(collect, "robots_allowed", return_value=(True, "robots")):
            res = collect.run_source(bad_src, fetcher=lambda u, **kw: "<html>ok</html>")
        self.assertEqual(res["count"], 0)
        self.assertEqual(res["offers"], [])
        self.assertTrue("KeyError" in res["error"] or "ValueError" in res["error"],
                        res["error"])
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"),
                            [dict(id="old1", title="old", line="gemini", deal_type="card_key",
                                  price_cny=1, source="t", source_url="u", first_seen="2026-12-01",
                                  last_seen="2026-12-24", status="active", price_history=[])])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [bad_src]})
            store.save_json(os.path.join(d, "meta.json"), {})
            with mock.patch.object(collect, "fetch", return_value="<html>ok</html>"), \
                 mock.patch.object(collect, "robots_allowed", return_value=(True, "robots")):
                rc = collect.main(["--data-dir", d])
            self.assertEqual(rc, 0)
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            self.assertEqual(len(offers), 1)  # 旧数据保留
            self.assertEqual(offers[0]["id"], "old1")
            meta = store.load_json(os.path.join(d, "meta.json"), {})
            err = meta["sources"]["bad"]["error"]
            self.assertTrue("KeyError" in err or "ValueError" in err, err)

J_SRC = {"key": "jiayl", "name": "价引力", "url": "https://jiayl.cc/subscriptions/gemini-pro-any-account",
         "kind": "comparison", "adapter": "jiayl", "tier": "fixed", "verify_stock": True}


class TestJiaylStockFlow(unittest.TestCase):
    def setUp(self):
        self._orig_jiayl = collect.ADAPTERS.get("jiayl")
        collect.ADAPTERS["jiayl"] = lambda text, base: [
            dict(title="Gemini Pro 排名A", line="gemini", deal_type="finished_account",
                 price_cny=48.4, source_url="https://jiayl.cc/go/2498", seller="小北Ai"),
            dict(title="Gemini Pro 排名B", line="gemini", deal_type="finished_account",
                 price_cny=55.0, source_url="https://jiayl.cc/go/3567", seller="小北Ai"),
        ]

    def tearDown(self):
        if self._orig_jiayl is None:
            collect.ADAPTERS.pop("jiayl", None)
        else:
            collect.ADAPTERS["jiayl"] = self._orig_jiayl

    def _fetcher(self, url, **kw):
        if url.endswith("robots.txt"):
            return "User-agent: *\nAllow: /\n"
        return "<html><div id='obl'></div></html>"

    def test_run_source_filters_by_merchant_stock(self):
        def fake_filter(offers, **kw):
            kept = [dict(offers[0], source_url="https://www.16688.com.cn/goods/G2498",
                         tags=["现货已核"])]
            return kept, {"checked": 2, "kept": 1, "removed": 1, "errors": 0}

        with mock.patch.object(collect.stockcheck, "filter_verified_in_stock", side_effect=fake_filter):
            r = collect.run_source(J_SRC, fetcher=self._fetcher)
        self.assertIsNone(r["error"], r)
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["offers"][0]["source_url"], "https://www.16688.com.cn/goods/G2498")
        self.assertEqual(r["stock_report"]["removed"], 1)

    def test_total_stock_check_network_failure_keeps_old_data(self):
        def fake_filter(offers, **kw):
            return [], {"checked": len(offers), "kept": 0, "removed": 0, "errors": len(offers)}

        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"),
                            [dict(id="old_jy", title="old", line="gemini", deal_type="finished_account",
                                  price_cny=30, source="jiayl", source_url="https://jiayl.cc/go/999",
                                  first_seen="2026-12-25", last_seen="2026-12-25", status="active",
                                  price_history=[{"date": "2026-12-25", "price": 30}])])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [J_SRC]})
            store.save_json(os.path.join(d, "meta.json"), {})
            with mock.patch.object(collect, "fetch", side_effect=self._fetcher), \
                 mock.patch.object(collect.stockcheck, "filter_verified_in_stock", side_effect=fake_filter):
                rc = collect.main(["--data-dir", d, "--only", "jiayl"])
            self.assertEqual(rc, 0)
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            self.assertEqual([o["id"] for o in offers], ["old_jy"], "库存接口整体不可达时保留旧数据")
            meta = store.load_json(os.path.join(d, "meta.json"), {})
            self.assertTrue(meta["sources"]["jiayl"]["error"].startswith("stock-check"), meta["sources"]["jiayl"])

    def test_only_prunes_unverified_jiayl_keeps_ai_melody_and_sources(self):
        def fake_filter(offers, **kw):
            kept = [dict(offers[0], source_url="https://www.16688.com.cn/goods/G2498",
                         tags=["现货已核"])]
            return kept, {"checked": 2, "kept": 1, "removed": 1, "errors": 0}

        keep_oid = store.offer_id("jiayl", "https://www.16688.com.cn/goods/G2498", "Gemini Pro 排名A")
        dead_oid = store.offer_id("jiayl", "https://jiayl.cc/subscriptions/gemini-pro-any-account", "缺货旧商品")
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"), [
                dict(id=dead_oid, title="缺货旧商品", line="gemini", deal_type="finished_account",
                     price_cny=38.5, source="jiayl",
                     source_url="https://jiayl.cc/subscriptions/gemini-pro-any-account",
                     first_seen="2026-12-25", last_seen="2026-12-25", status="active",
                     price_history=[{"date": "2026-12-25", "price": 38.5}]),
                dict(id="mel1", title="ChatGPT Plus 卡密", line="chatgpt", deal_type="card_key",
                     price_cny=50, source="ai_melody", source_url="https://ai-melody.shop/p/1",
                     first_seen="2026-12-25", last_seen="2026-12-25", status="active",
                     price_history=[{"date": "2026-12-25", "price": 50}]),
            ])
            other_src = {"key": "ai_melody", "name": "AM", "url": "https://ai-melody.shop/",
                         "kind": "shop", "adapter": "ai_melody", "tier": "fixed", "last_success": "old"}
            store.save_json(os.path.join(d, "sources.json"), {"sources": [J_SRC, other_src]})
            store.save_json(os.path.join(d, "meta.json"), {"sources": {"ai_melody": {"count": 23, "error": None}}})
            with mock.patch.object(collect, "fetch", side_effect=self._fetcher), \
                 mock.patch.object(collect.stockcheck, "filter_verified_in_stock", side_effect=fake_filter):
                rc = collect.main(["--data-dir", d, "--only", "jiayl"])
            self.assertEqual(rc, 0)
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            ids = sorted(o["id"] for o in offers)
            self.assertEqual(ids, sorted([keep_oid, "mel1"]), f"死链 jiayl 应被移除、ai_melody 不受影响: {ids}")
            src_doc = store.load_json(os.path.join(d, "sources.json"), {})
            self.assertEqual([s["key"] for s in src_doc["sources"]], ["jiayl", "ai_melody"],
                             "sources.json 不得因 --only 丢失其他来源")
            meta = store.load_json(os.path.join(d, "meta.json"), {})
            self.assertIn("ai_melody", meta["sources"], "meta.sources 保留未采集来源的旧状态")
            self.assertIn("pruned", meta["last_changes"])
            self.assertIn(dead_oid, meta["last_changes"]["pruned"])

    def test_confirmed_all_out_of_stock_clears_source_offers(self):
        # 解析到了候选，但商家端全部确认无货/商品不存在 -> error=None, offers=[] -> 下架该源旧报价
        def fake_filter(offers, **kw):
            return [], {"checked": len(offers), "kept": 0, "removed": len(offers), "errors": 0}

        old_id = store.offer_id("jiayl", "https://jiayl.cc/go/2498", "Gemini Pro 排名A")
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"),
                            [dict(id=old_id, title="Gemini Pro 排名A", line="gemini",
                                  deal_type="finished_account", price_cny=48.4, source="jiayl",
                                  source_url="https://jiayl.cc/go/2498", first_seen="2026-12-25",
                                  last_seen="2026-12-25", status="active",
                                  price_history=[{"date": "2026-12-25", "price": 48.4}])])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [J_SRC]})
            store.save_json(os.path.join(d, "meta.json"), {})
            with mock.patch.object(collect, "fetch", side_effect=self._fetcher), \
                 mock.patch.object(collect.stockcheck, "filter_verified_in_stock", side_effect=fake_filter):
                collect.main(["--data-dir", d])
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            self.assertEqual(offers, [], "确认全部无货时应从网站数据中移除该源无货商品")
            meta = store.load_json(os.path.join(d, "meta.json"), {})
            self.assertIsNone(meta["sources"]["jiayl"]["error"])


MEL_SRC = {"key": "ai_melody", "name": "April-Melody-AI", "url": "https://ai-melody.shop/user/api/index/commodity?categoryId=0",
           "kind": "shop", "adapter": "ai_melody", "tier": "fixed", "verify_stock": True}


class TestMelodyStockFlow(unittest.TestCase):
    def test_melody_verify_stock_prunes_sold_out_immediately(self):
        keep = dict(title="GROK 专属普号", line="grok", deal_type="finished_account",
                    price_cny=5.8, source="ai_melody", source_url="https://ai-melody.shop/item/285", tags=["成品账号"])
        dead_id = store.offer_id("ai_melody", "https://ai-melody.shop/item/299", "GPT 已售罄商品")
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"),
                            [dict(id=dead_id, title="GPT 已售罄商品", line="chatgpt", deal_type="finished_account",
                                  price_cny=20.0, source="ai_melody", source_url="https://ai-melody.shop/item/299",
                                  first_seen="2026-12-25", last_seen="2026-12-25", status="active",
                                  price_history=[{"date": "2026-12-25", "price": 20.0}])])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [MEL_SRC]})
            store.save_json(os.path.join(d, "meta.json"), {})

            orig = collect.ADAPTERS.get("ai_melody")
            collect.ADAPTERS["ai_melody"] = lambda text, base: [dict(keep)]
            try:
                def fake_fetch(url, **kw):
                    if url.endswith("robots.txt"):
                        return "User-agent: *\nAllow: /\n"
                    return '{"code":200,"data":[]}'

                def fake_filter(offers, **kw):
                    return ([dict(offers[0], tags=["现货已核"])] if offers else [],
                            {"checked": len(offers), "kept": len(offers), "removed": 0, "errors": 0})

                with mock.patch.object(collect, "fetch", side_effect=fake_fetch), \
                     mock.patch.object(collect.stockcheck, "filter_verified_in_stock", side_effect=fake_filter):
                    collect.main(["--data-dir", d])
            finally:
                if orig is None:
                    collect.ADAPTERS.pop("ai_melody", None)
                else:
                    collect.ADAPTERS["ai_melody"] = orig

            offers = store.load_json(os.path.join(d, "offers.json"), [])
            ids = [o["id"] for o in offers]
            self.assertNotIn(dead_id, ids, "已售罄 ai_melody 商品应立即移除")
            self.assertEqual(len(offers), 1)
            self.assertEqual(offers[0]["source_url"], "https://ai-melody.shop/item/285")


class TestLinkCheckIntegration(unittest.TestCase):
    def setUp(self):
        collect.ADAPTERS["fake_links"] = (
            lambda text, base: [
                dict(title="Live", line="chatgpt", deal_type="mirror_relay",
                     price_cny=3.99, source_url="https://new.xychatai.com/subscribe",
                     seller="S", warranty="未注明", duration="unknown", delivery="",
                     price_note="", tags=[], notes=""),
                dict(title="Dead", line="chatgpt", deal_type="mirror_relay",
                     price_cny=9.99, source_url="https://example.com/gone",
                     seller="S", warranty="未注明", duration="unknown", delivery="",
                     price_note="", tags=[], notes=""),
            ])

    def tearDown(self):
        collect.ADAPTERS.pop("fake_links", None)

    def test_run_source_filters_dead_links_when_enabled(self):
        src = dict(SRC, key="lk", adapter="fake_links", verify_links=True)
        def fake_check(url):
            return "dead" if "gone" in url else "ok"
        with mock.patch.object(collect.linkcheck, "check_link", side_effect=fake_check):
            r = collect.run_source(src, fetcher=lambda u, **kw: "DATA", sleeper=lambda s: None)
        self.assertEqual(r["error"], None)
        self.assertEqual([o["title"] for o in r["offers"]], ["Live"])
        self.assertEqual(r["offers"][0]["source_url"], "https://new.xychatai.com/pastel/#/subscribe")
        self.assertEqual(r["link_report"]["removed"], 1)

    def test_main_prunes_existing_offer_with_confirmed_dead_url(self):
        dead_url = "https://example.com/old-dead"
        dead = dict(id="dead1", title="Old", line="chatgpt", deal_type="mirror_relay",
                    price_cny=1.0, source="lk", source_url=dead_url, first_seen="2026-12-20",
                    last_seen="2026-12-25", status="active", price_history=[])
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"), [dead])
            store.save_json(os.path.join(d, "sources.json"), {"sources": []})
            store.save_json(os.path.join(d, "meta.json"), {"link_reports": {
                "lk": {"checked": 1, "kept": 0, "removed": 1, "dead_urls": [dead_url], "unverified": []}}})
            collect.main(["--data-dir", d, "--only", "none"])
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            self.assertEqual(offers, [], "确认 404 的旧报价应立即移除，不留在归档中")

    def test_main_audits_existing_urls_for_link_verified_sources(self):
        dead_url = "https://example.com/legacy-404"
        old = dict(id="old1", title="Old", line="chatgpt", deal_type="mirror_relay",
                   price_cny=1.0, source="lk", source_url=dead_url, first_seen="2026-12-20",
                   last_seen="2026-12-25", status="active", price_history=[])
        src = dict(SRC, key="lk", adapter="fake_links", verify_links=True)
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"), [old])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [src]})
            store.save_json(os.path.join(d, "meta.json"), {})
            with mock.patch.object(collect, "fetch", return_value=""), \
                 mock.patch.object(collect.linkcheck, "check_link", return_value="ok"), \
                 mock.patch.object(collect.linkcheck, "audit_urls",
                                   return_value={dead_url: "dead"}) as audit:
                collect.main(["--data-dir", d, "--only", "lk"])
            self.assertIn(dead_url, audit.call_args[0][0])
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            self.assertNotIn(dead_url, [o["source_url"] for o in offers])

    def test_main_prunes_superseded_legacy_url_even_if_403(self):
        legacy = "https://new.xychatai.com/vibe-code/dashboard"
        old = dict(id="old1", title="XYAI Codex 体验卡 天卡", line="chatgpt",
                   deal_type="mirror_relay", price_cny=3.01, source="xychai",
                   source_url=legacy, first_seen="2026-12-20",
                   last_seen="2026-12-25", status="active", price_history=[])
        src = dict(SRC, key="xychai", adapter="fake_links", verify_links=True)
        with tempfile.TemporaryDirectory() as d:
            store.save_json(os.path.join(d, "offers.json"), [old])
            store.save_json(os.path.join(d, "sources.json"), {"sources": [src]})
            store.save_json(os.path.join(d, "meta.json"), {})
            with mock.patch.object(collect, "fetch", return_value=""), \
                 mock.patch.object(collect.linkcheck, "check_link", return_value="ok"):
                collect.main(["--data-dir", d, "--only", "xychai"])
            offers = store.load_json(os.path.join(d, "offers.json"), [])
            urls = [o["source_url"] for o in offers]
            self.assertNotIn(legacy, urls, "旧入口路径已被规范 URL 替代，即使返回 403 也清退")
            self.assertIn("https://new.xychatai.com/pastel/#/subscribe", urls)


if __name__ == "__main__":
    unittest.main()
