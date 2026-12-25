import os, sys, unittest, pathlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import adapters, store
FIX = pathlib.Path(__file__).parent / "fixtures"
CASES = [("jiayl", "https://jiayl.cc/subscriptions/gemini-pro-any-account"),
         ("parity", "https://parity.sirhao.top/catalog/brands/Antigravity/"),
         ("ai_melody", "https://ai-melody.shop/"),
         ("suzhe", "https://suzhe.ai/store"),
         # placeholder — hh8.ai unreachable (TLS EOF) at capture time; adapter returns [] ; not a real page
         ("hh8", "https://hh8.ai/")]

class TestAdapters(unittest.TestCase):
    def test_each_adapter_returns_valid_offers(self):
        for key, base in CASES:
            fn = getattr(adapters, key if key != "hh8" else "hh8_public")
            offers = fn((FIX / f"{key}.html").read_text(encoding="utf-8"), base)
            self.assertIsInstance(offers, list)
            for o in offers:
                self.assertTrue(o["title"] and o["source_url"].startswith("http"))
                self.assertIn(o["line"], store.LINES)
                self.assertIn(o["deal_type"], store.DEAL_TYPES)
                self.assertIsInstance(o["price_cny"], (int, float))
                self.assertGreaterEqual(o["price_cny"], 0)

    def test_jiayl_anchor(self):
        offers = adapters.jiayl((FIX / "jiayl.html").read_text(encoding="utf-8"), CASES[0][1])
        hit = [o for o in offers if o["line"] == "gemini" and o["deal_type"] == "finished_account"
               and o["price_cny"] <= 40]
        self.assertTrue(hit, "jiayl 应解析出 ≤¥40 的 Gemini 成品号报价")

    def test_registry_complete(self):
        import collect
        for a in ("jiayl", "parity", "ai_melody", "suzhe", "hh8_public"):
            self.assertIn(a, collect.ADAPTERS)
