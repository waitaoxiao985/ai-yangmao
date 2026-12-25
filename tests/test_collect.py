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
