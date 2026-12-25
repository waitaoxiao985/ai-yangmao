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
        hit = [o for o in offers if o["price_cny"] == 38.5 and o.get("seller") == "小北Ai"
               and o["deal_type"] == "finished_account"]
        self.assertTrue(hit, "jiayl 锚点：¥38.50 且 seller=小北Ai 且 deal_type=finished_account")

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

    def test_guess_type_mappings(self):
        # brief Step 5 guess_type 映射单元用例（Round 4）。
        cases = [("Gemini Pro 成品号", "finished_account"), ("Claude 合租共享", "shared_account"),
                 ("GPT 官方直充", "recharge"), ("卡密兑换码", "card_key"),
                 ("镜像 relay 中转", "mirror_relay"), ("免费试用", "official_trial"),
                 ("教育版", "official_discount"), ("学生优惠", "official_discount"),
                 ("促销码", "promo_code")]
        for text, expected in cases:
            self.assertEqual(adapters.guess_type(text), expected, text)
        self.assertIsNone(adapters.guess_type("普通商品无类型词"))

    def test_guess_line_reachable(self):
        # api_relay 及各 AI 产品线可达（Round 4）。
        self.assertEqual(adapters.guess_line("API relay 中转站"), "api_relay")
        self.assertEqual(adapters.guess_line("Gemini Pro"), "gemini")
        self.assertEqual(adapters.guess_line("ChatGPT Plus"), "chatgpt")
        self.assertEqual(adapters.guess_line("Claude Pro"), "claude")
        self.assertEqual(adapters.guess_line("Antigravity"), "antigravity")
        self.assertEqual(adapters.guess_line("Cursor"), "cursor")
        self.assertEqual(adapters.guess_line("Grok"), "grok")
        self.assertEqual(adapters.guess_line("Midjourney"), "midjourney")
        self.assertEqual(adapters.guess_line("YouTube 会员"), "other")

    def test_ai_melody_peripheral_skip(self):
        # Round 4：AI_MELODY_SKIP 必须排除 接码/kyc/扫码服务/邮箱-service 周边；删除 skip 应使本测试失败。
        # 合成目录：周边均带 AI 产品词（会被 AI 口径保留），唯有 AI_MELODY_SKIP 能排除。
        payload = {"code": 200, "data": [
            {"id": 1, "name": "Gemini 谷歌长效接码服务（选对100%来码）", "price": "5.00",
             "category": {"name": "谷歌会员"}, "tags": "周边"},
            {"id": 2, "name": "Claude kyc认证（身份认证/门户认证）", "price": "63.00",
             "category": {"name": "Claude"}, "tags": "周边"},
            {"id": 3, "name": "GPT 专属邮箱普号｜美国家宽注册", "price": "13.00",
             "category": {"name": "GPT"}, "tags": "成品账号"},
            {"id": 4, "name": "Gemini 全自动登录扫码服务", "price": "28.00",
             "category": {"name": "谷歌会员"}, "tags": "周边"},
            {"id": 5, "name": "Gemini Pro 成品账号 月卡 正规充值", "price": "92.00",
             "category": {"name": "谷歌会员"}, "tags": "成品账号"},
        ]}
        offers = adapters.ai_melody(json.dumps(payload), "https://ai-melody.shop/")
        self.assertEqual(len(offers), 1, [o["title"] for o in offers])
        self.assertIn("Gemini Pro 成品账号", offers[0]["title"])
        # 真实 fixture 解析不得产出任何周边标题。
        real = adapters.ai_melody((FIX / "ai_melody.html").read_text(encoding="utf-8"), "https://ai-melody.shop/")
        self.assertTrue(real)
        for o in real:
            self.assertFalse(adapters.AI_MELODY_SKIP.search(o["title"]), o["title"])

    def test_chinese_aliases_and_mother_account(self):
        # Round 5 裁定：反重力→antigravity（line 且 AI 口径保留）；gpt→chatgpt；母号→finished_account。
        self.assertEqual(adapters.guess_line("反重力 ulrta 企业team版母号"), "antigravity")
        self.assertEqual(adapters.guess_line("GPT PLUS 官方直充"), "chatgpt")
        self.assertEqual(adapters.guess_type("企业team版母号"), "finished_account")
        self.assertEqual(adapters.guess_type("团队版账号"), "finished_account")
        title = "【请下预定单】反重力 ulrta 企业team版母号"
        self.assertTrue(adapters._ai_related(title, adapters.guess_line(title)))
        payload = {"code": 200, "data": [
            {"id": 1084, "name": title, "price": "207.00",
             "category": {"name": "谷歌会员"}, "tags": "成品账号"}]}
        offers = adapters.ai_melody(json.dumps(payload), "https://ai-melody.shop/")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["line"], "antigravity")
        self.assertEqual(offers[0]["deal_type"], "finished_account")

    def test_default_line_override(self):
        # Round 5 裁定：other 标题 + default_line gemini → gemini；无 default_line 保持 other。
        t = "三个月 pro 包绑卡 过不了可退"
        self.assertEqual(adapters.guess_line(t), "other")
        o = adapters.make_offer(t, 7.15, "", "https://jiayl.cc/x", "comparison", default_line="gemini")
        self.assertEqual(o["line"], "gemini")
        o2 = adapters.make_offer(t, 7.15, "", "https://jiayl.cc/x", "comparison")
        self.assertEqual(o2["line"], "other")

    def test_jiayl_page_context_line(self):
        # Round 5：gemini-pro 页面语境把 other 覆盖为 gemini（修复 18 条误归 other）。
        offers = adapters.jiayl((FIX / "jiayl.html").read_text(encoding="utf-8"), CASES[0][1])
        self.assertTrue(offers)
        self.assertFalse(any(o["line"] == "other" for o in offers), "gemini-pro 页不应有 other")

    def test_jiayl_status_promoted_to_tags(self):
        # 最终修复 wave 1：源站状态串（缺货/超过有效期未核验/新店等）须提升为 tag，notes 保留。
        offers = adapters.jiayl((FIX / "jiayl.html").read_text(encoding="utf-8"), CASES[0][1])
        caveat = [o for o in offers if "超过有效期未核验" in (o.get("notes") or "")]
        self.assertTrue(caveat, "fixture 应含『超过有效期未核验』状态")
        for o in caveat:
            self.assertIn("超过有效期未核验", o.get("tags", []), o["title"])  # 状态提升为 tag
            self.assertIn("超过有效期未核验", o["notes"])             # notes 保留
        oos = [o for o in offers if "缺货" in (o.get("notes") or "")]
        self.assertTrue(oos)
        for o in oos:
            self.assertIn("缺货", o.get("tags", []), o["title"])
        # 任意同类状态串（新店/同店同规格多 SKU）也提升为 tag
        for o in offers:
            notes = o.get("notes") or ""
            for st in ("新店", "同店同规格多 SKU"):
                if st in notes:
                    self.assertIn(st, o.get("tags", []), o["title"])
