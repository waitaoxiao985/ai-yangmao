"""Task 9 — Discovery Wave adapters (aiapiprice/gpthubs/mygpt/xychai) + 6 discovered sources.

RED before GREEN: these tests reference adapters.aiapiprice/gpthubs/mygpt/xychai and the
6 new sources.json registrations, none of which exist yet. Fixtures captured live via
collect.fetch on 2026-12-25 (tests/fixtures/discovery/<key>.html). Adapters are network-free.
"""
import os, sys, unittest, pathlib, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import adapters, store

FIXD = pathlib.Path(__file__).parent / "fixtures" / "discovery"
ROOT = pathlib.Path(__file__).parent.parent

BASES = {
    "aiapiprice": "https://aiapiprice.com/channels",
    "gpthubs_mirror": "https://gpthubs.net/mirror",
    "gpthubs_recharge": "https://gpthubs.net/recharge",
    "mygpt_plans": "http://my-gpt.net/plans",
    "mygpt_gemini": "http://my-gpt.net/gemini",
    "xychai": "https://www.xychatai.com/pricing",
}
NEW_KEYS = list(BASES)


def fx(key):
    return (FIXD / f"{key}.html").read_text(encoding="utf-8")


def _adapter_name(key):
    return {"aiapiprice": "aiapiprice", "gpthubs_mirror": "gpthubs", "gpthubs_recharge": "gpthubs",
            "mygpt_plans": "mygpt", "mygpt_gemini": "mygpt", "xychai": "xychai"}[key]


def offers(key):
    return adapters.REGISTRY[_adapter_name(key)](fx(key), BASES[key])


class TestAiapiprice(unittest.TestCase):
    def test_count_and_valid(self):
        os_ = offers("aiapiprice")
        self.assertGreaterEqual(len(os_), 40, "aiapiprice live ≥40 AI 品类")
        for o in os_:
            self.assertTrue(o["title"] and o["source_url"].startswith("http"))
            self.assertIn(o["line"], store.LINES)
            self.assertIn(o["deal_type"], store.DEAL_TYPES)
            self.assertIsInstance(o["price_cny"], (int, float))
            self.assertEqual(o["warranty"], "", "质保最低价是另一条报价，不得冒充本条质保")
            self.assertIn("质保最低", o["notes"])
            self.assertIn("详情", o["notes"])

    def test_anchor(self):
        # 锚点以实际 fixture 为准（brief 探测时点参考行「卡密/兑换码 ¥33.5 阿北AI小店」不在本 fixture）。
        os_ = offers("aiapiprice")
        hit = [o for o in os_ if o["title"] == "ChatGPT Plus 成品号" and o["price_cny"] == 24.15
               and o.get("seller") == "FranklyBuilds的AI小店" and o["source_url"] == "https://wzyp.cn/item/9ueqg7"
               and o["deal_type"] == "finished_account" and o["line"] == "chatgpt"]
        self.assertTrue(hit, "aiapiprice 锚点：ChatGPT Plus 成品号 ¥24.15 FranklyBuilds的AI小店 /item/9ueqg7")

    def test_external_url_and_seller(self):
        for o in offers("aiapiprice"):
            self.assertTrue(o["source_url"].startswith(("http://", "https://")))
            self.assertNotIn("aiapiprice.com", o["source_url"], "url 必须是外部店铺链接，非本站品类页")
            self.assertTrue(o.get("seller"), "seller=店铺名")

    def test_peripheral_skipped(self):
        titles = " ".join(o["title"] for o in offers("aiapiprice"))
        # 周边非 AI 品类必须跳过；短时号=AI 账号交易（非「非 AI 周边」）按 brief 保留，不在此列。
        for bad in ("接码", "邮箱", "Apple ID", "KYC", "Telegram", "虚拟卡", "社媒", "真人认证"):
            self.assertNotIn(bad, titles, f"周边黑产必须跳过: {bad}")

    def test_ai_other_line_kept(self):
        titles = [o["title"] for o in offers("aiapiprice")]
        # CapCut/剪映 按项目既定 AI_TITLE_KEYWORDS 归为 AI 相关（与 ai_melody 一致），保留。
        for keep in ("Kiro", "Notion", "Perplexity", "Muse", "中转站额度", "多模态创作", "CapCut"):
            self.assertTrue(any(keep in t for t in titles), f"AI 工具即使 line=other 也保留: {keep}")

    def test_stock_tag(self):
        for o in offers("aiapiprice"):
            self.assertIn("现货", o["tags"], "有货行 tags 含现货")

    def test_empty_malformed(self):
        for bad in ("", "   ", "<html><body>no table</body></html>", "not html at all <<<"):
            self.assertEqual(adapters.aiapiprice(bad, BASES["aiapiprice"]), [])


class TestGpthubs(unittest.TestCase):
    def test_mirror_three(self):
        os_ = offers("gpthubs_mirror")
        self.assertEqual(len(os_), 3, "/mirror 期望 3（日5/周25/月80），排除 Plus 交叉推销")
        by_title = {o["title"]: o for o in os_}
        self.assertEqual(by_title["GPT 日卡"]["price_cny"], 5.0)
        self.assertEqual(by_title["GPT 周卡"]["price_cny"], 25.0)
        self.assertEqual(by_title["GPT 月卡"]["price_cny"], 80.0)
        for o in os_:
            self.assertEqual(o["deal_type"], "mirror_relay")
            self.assertIn("现货", o["tags"])
            self.assertIn("库存", o["notes"])
            self.assertIn("源站口径", o["notes"])
            self.assertTrue(o["source_url"].startswith("https://gpthubs.net/buy/"))

    def test_mirror_anchor(self):
        hit = [o for o in offers("gpthubs_mirror") if o["title"] == "GPT 日卡" and o["price_cny"] == 5.0
               and o["source_url"] == "https://gpthubs.net/buy/gpt-mirror-day"]
        self.assertTrue(hit)

    def test_recharge(self):
        os_ = offers("gpthubs_recharge")
        self.assertEqual(len(os_), 3, "recharge 比较表 Plus/Pro100/Pro200；Pro500 客服报价无链接跳过")
        prices = sorted(o["price_cny"] for o in os_)
        self.assertEqual(prices, [160.0, 800.0, 1500.0])
        for o in os_:
            self.assertEqual(o["deal_type"], "recharge")
            self.assertTrue(o["source_url"].startswith("https://gpthubs.net/buy/"))
            self.assertNotIn("现货", o["tags"], "recharge 无库存数据，不编造现货")

    def test_zero_stock_skipped(self):
        html = ('<html><body>'
                '<article class="mp-pass" aria-labelledby="t1"><h3 id="t1">GPT 日卡</h3>'
                '<strong>¥5.00</strong><span>库存 5 张</span><a href="/buy/gpt-mirror-day">购买日卡</a></article>'
                '<article class="mp-pass" aria-labelledby="t2"><h3 id="t2">GPT 周卡</h3>'
                '<strong>¥25.00</strong><span>库存 0 张</span><a href="/buy/gpt-mirror-week">购买周卡</a></article>'
                '</body></html>')
        os_ = adapters.gpthubs(html, "https://gpthubs.net/mirror")
        self.assertEqual(len(os_), 1, "库存 0 跳过")
        self.assertEqual(os_[0]["title"], "GPT 日卡")

    def test_empty_malformed(self):
        for bad in ("", "   ", "<html><body>nothing</body></html>", "garbage <<<"):
            self.assertEqual(adapters.gpthubs(bad, "https://gpthubs.net/mirror"), [])
            self.assertEqual(adapters.gpthubs(bad, "https://gpthubs.net/recharge"), [])


class TestMygpt(unittest.TestCase):
    def test_plans(self):
        os_ = offers("mygpt_plans")
        self.assertEqual(len(os_), 6, "Go/Plus/Pro×3/Codex额度(¥98起)")
        prices = sorted(o["price_cny"] for o in os_)
        self.assertEqual(prices, [90.0, 98.0, 179.0, 859.0, 1589.0, 3880.0])
        for o in os_:
            self.assertEqual(o["deal_type"], "recharge")
            self.assertEqual(o["warranty"], "充值失败全额退款")
            self.assertIn("直充本人账号", o["notes"])

    def test_plans_anchor(self):
        hit = [o for o in offers("mygpt_plans") if o["title"] == "ChatGPT Plus" and o["price_cny"] == 179.0]
        self.assertTrue(hit)
        self.assertEqual(hit[0]["source_url"], "http://my-gpt.net/plans", "无独立购买链接用页面 url")

    def test_pro_tiers(self):
        tiers = {o["title"]: o["price_cny"] for o in offers("mygpt_plans") if o["title"].startswith("ChatGPT Pro")}
        self.assertEqual(tiers, {"ChatGPT Pro 100 美元档": 859.0, "ChatGPT Pro 200 美元档": 1589.0,
                                 "ChatGPT Pro 500 美元档": 3880.0})

    def test_gemini(self):
        os_ = offers("mygpt_gemini")
        self.assertEqual(len(os_), 3)
        prices = sorted(o["price_cny"] for o in os_)
        self.assertEqual(prices, [209.0, 899.0, 1599.0])
        for o in os_:
            self.assertEqual(o["deal_type"], "recharge")
            self.assertEqual(o["line"], "gemini")
            self.assertEqual(o["warranty"], "充值失败全额退款")

    def test_codex_line(self):
        codex = [o for o in offers("mygpt_plans") if "Codex" in o["title"]]
        self.assertTrue(codex)
        self.assertEqual(codex[0]["line"], "chatgpt", "codex→chatgpt（Round 5 先例授权扩展）")
        self.assertEqual(codex[0]["source_url"], "http://my-gpt.net/codex-credits")

    def test_empty_malformed(self):
        for bad in ("", "   ", "<html><body>no plans</body></html>", "garbage <<<"):
            self.assertEqual(adapters.mygpt(bad, "http://my-gpt.net/plans"), [])
            self.assertEqual(adapters.mygpt(bad, "http://my-gpt.net/gemini"), [])


class TestXychai(unittest.TestCase):
    def test_count_and_type(self):
        os_ = offers("xychai")
        self.assertGreaterEqual(len(os_), 25, "xychai ≥25")
        for o in os_:
            self.assertEqual(o["deal_type"], "mirror_relay")
            self.assertTrue(o["title"].startswith("XYAI "))
            self.assertIn("额度/规则以入口站为准", o["notes"])
            self.assertNotIn("现货", o["tags"], "无库存数据不编造现货标签")

    def test_anchor(self):
        hit = [o for o in offers("xychai") if o["title"] == "XYAI ChatGPT 轻量 天卡" and o["price_cny"] == 3.99
               and o["source_url"] == "https://new.xychatai.com/pastel/#/subscribe" and o["line"] == "chatgpt"]
        self.assertTrue(hit, "xychai 锚点：XYAI ChatGPT 轻量 天卡 ¥3.99")

    def test_buy_urls_use_live_spa_routes(self):
        """上游 /pricing 的旧路径会 404，入口站已迁移到 /pastel/# 哈希路由。"""
        urls = {o["source_url"] for o in offers("xychai")}
        self.assertTrue(urls)
        for u in urls:
            self.assertTrue(u.startswith("https://new.xychatai.com/pastel/#/"), u)
        self.assertIn("https://new.xychatai.com/pastel/#/subscribe", urls)
        self.assertIn("https://new.xychatai.com/pastel/#/vibe-code/dashboard", urls)

    def test_duplicate_url_distinct_ids(self):
        os_ = offers("xychai")
        ids = [store.offer_id("xychai", o["source_url"], o["title"]) for o in os_]
        self.assertEqual(len(ids), len(set(ids)), "重复 url 允许，但不同标题→不同 id")
        # 至少两条共享同一 subscribe url
        from collections import Counter
        self.assertTrue(any(c > 1 for c in Counter(o["source_url"] for o in os_).values()))

    def test_empty_malformed(self):
        for bad in ("", "   ", "<html><body>no plans</body></html>", "garbage <<<"):
            self.assertEqual(adapters.xychai(bad, "https://www.xychatai.com/pricing"), [])


class TestGuessLineCodex(unittest.TestCase):
    def test_codex_maps_chatgpt(self):
        self.assertEqual(adapters.guess_line("Codex 额度充值"), "chatgpt")
        self.assertEqual(adapters.guess_line("XYAI Codex 体验卡 天卡"), "chatgpt")


class TestSourcesConsistency(unittest.TestCase):
    def setUp(self):
        self.srcs = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))["sources"]

    def test_new_sources_registered(self):
        by_key = {s["key"]: s for s in self.srcs}
        for k in NEW_KEYS:
            self.assertIn(k, by_key, f"源未注册: {k}")
            s = by_key[k]
            self.assertEqual(s["tier"], "discovered")
            self.assertIn(s["adapter"], adapters.REGISTRY)
            self.assertTrue(s["url"].startswith(("http://", "https://")))
            self.assertNotIn("verify_stock", s, "新源不设 verify_stock")

    def test_all_sources_consistent(self):
        for s in self.srcs:
            self.assertIn(s["adapter"], adapters.REGISTRY, f"adapter 不在 REGISTRY: {s['adapter']}")
            self.assertIn(s["tier"], {"fixed", "discovered"})
            self.assertTrue(s["url"].startswith(("http://", "https://")))

    def test_registry_has_new_adapters(self):
        for name in ("aiapiprice", "gpthubs", "mygpt", "xychai"):
            self.assertIn(name, adapters.REGISTRY)


class TestAiapipriceFixWave(unittest.TestCase):
    """Task 9 fix wave（review-task9 M3/M4）：扫码/代注册 入专用黑名单；最低价无数字行跳过、显式 ¥0 保留。

    合成 HTML 镜像 live 9 列表结构（标准商品/平台/最低价/质保最低价/库存/渠道/最低渠道/最近更新/操作），不触网。
    """

    @staticmethod
    def _page(rows):
        trs = "".join(
            '<tr><td><a href="/cat-%d">%s</a></td><td>平台</td><td>%s</td>'
            '<td>¥999</td><td>有货 5</td><td>5</td>'
            '<td><a href="https://shop.example/item/%d">seller</a></td>'
            '<td>12-25 12:00</td><td><a href="/cat-%d">查看 ›</a></td></tr>'
            % (i, title, price, i, i)
            for i, (title, price) in enumerate(rows))
        return ('<table><thead><tr><th>标准商品</th><th>平台</th><th>最低价 ⇅</th>'
                '<th>质保最低价 ⇅</th><th>库存</th><th>渠道</th><th>最低渠道</th>'
                '<th>最近更新</th><th>操作</th></tr></thead><tbody>%s</tbody></table>' % trs)

    def test_m3_saoma_and_daizhuce_rows_skipped(self):
        # 破：AI_APIPRICE_SKIP 缺「扫码」「代注册」→ 周边行混入 AI 报价（review M3）。
        os_ = adapters.aiapiprice(self._page([
            ("Claude 扫码服务", "¥10"),
            ("ChatGPT 代注册", "¥20"),
            ("Gemini 3 Pro 日卡", "¥5"),
        ]), BASES["aiapiprice"])
        self.assertEqual([o["title"] for o in os_], ["Gemini 3 Pro 日卡"])

    def test_m4_unparseable_price_row_skipped(self):
        # 破：最低价列无数字 → parse_price 落 0.0 + note，免费档污染（review M4）。
        os_ = adapters.aiapiprice(self._page([
            ("ChatGPT Plus 月卡", "价格见源站"),
            ("Claude Pro 月卡", "面议"),
            ("Gemini 3 Pro 日卡", "¥5"),
        ]), BASES["aiapiprice"])
        self.assertEqual([o["title"] for o in os_], ["Gemini 3 Pro 日卡"])
        self.assertEqual(os_[0]["price_cny"], 5.0)

    def test_m4_explicit_zero_price_kept(self):
        # 破：M4 修复过度跳过——显式 ¥0（parse_price note 为空）必须保留，不编造也不误剔。
        os_ = adapters.aiapiprice(self._page([
            ("Grok 体验卡", "¥0"),
            ("Gemini 3 Pro 日卡", "¥5"),
        ]), BASES["aiapiprice"])
        self.assertEqual([o["title"] for o in os_], ["Grok 体验卡", "Gemini 3 Pro 日卡"])
        self.assertEqual(os_[0]["price_cny"], 0.0)
        self.assertEqual(os_[1]["price_cny"], 5.0)

    def test_fixture_count_regression_47(self):
        # 破：fix wave 误改选择器/过滤导致 live fixture 解析数漂移（review §3 实测 47，hand-derived 字面量）。
        self.assertEqual(len(offers("aiapiprice")), 47)


if __name__ == "__main__":
    unittest.main()
