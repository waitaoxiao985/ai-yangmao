import os, sys, unittest, pathlib, json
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

    def test_ai_scope_skips_non_ai_keeps_ai(self):
        # Round 3 收录口径=AI 相关商品：非 AI（YouTube 卡密）跳过，AI（Kling/可灵）保留。
        payload = {"code": 200, "data": [
            {"id": 9001, "name": "YouTube premium会员- 月费cdk", "price": "40.00",
             "category": {"name": "youtube-油管"}, "tags": ""},
            {"id": 9002, "name": "Kling可灵 AI Standard 账号｜赠送灵感值", "price": "260.00",
             "category": {"name": "可灵"}, "tags": "成品账号"},
        ]}
        offers = adapters.ai_melody(json.dumps(payload), "https://ai-melody.shop/")
        titles = [o["title"] for o in offers]
        self.assertFalse(any("YouTube" in t for t in titles), "YouTube 非 AI 应被跳过")
        self.assertTrue(any("Kling" in t for t in titles), "Kling 属 AI 应保留")
