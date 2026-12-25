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
        # 锚点改为 #obl 参与排名的有货报价 o2498（¥48.40 / 小北Ai / /go/2498）；
        # 旧的 ¥38.50 小北Ai（o181）实测为「缺货·补货提醒」行，不得再收录。
        offers = adapters.jiayl((FIX / "jiayl.html").read_text(encoding="utf-8"), CASES[0][1])
        hit = [o for o in offers if o["price_cny"] == 48.4 and o.get("seller") == "小北Ai"
               and o["deal_type"] == "finished_account" and o["source_url"] == "https://jiayl.cc/go/2498"]
        self.assertTrue(hit, "jiayl 排名锚点：¥48.40 且 seller=小北Ai 且 /go/2498")
        self.assertFalse(any(o["price_cny"] == 38.5 for o in offers), "缺货 ¥38.50 行不得收录")
        for o in offers:
            self.assertRegex(o["source_url"], r"^https://jiayl\.cc/go/\d+$")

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

    def test_ai_melody_real_item_urls_and_no_sold_out(self):
        base = "https://ai-melody.shop/user/api/index/commodity?categoryId=0"
        payload = {"code": 200, "data": [
            {"id": 285, "name": "GROK 专属普号（没有会员的普通号）", "price": "5.80", "user_price": "5.80",
             "stock": "非常多", "stock_state": 4, "status": 1, "hide": 0, "tags": "成品账号"},
            {"id": 201, "name": "CapCut 个人版 pro 账号 1 个月会员", "price": "10.00", "user_price": "10.00",
             "stock": "即将售罄", "stock_state": 1, "status": 1, "hide": 0, "tags": "成品账号"},
            {"id": 299, "name": "GPT 已售罄商品", "price": "20.00", "user_price": "20.00",
             "stock": "已售罄", "stock_state": 0, "status": 1, "hide": 0, "tags": "成品账号"},
            {"id": 300, "name": "Claude 停售商品", "price": "20.00", "user_price": "20.00",
             "stock": "充足", "stock_state": 3, "status": 0, "hide": 0, "tags": "成品账号"},
            {"id": 301, "name": "Gemini 隐藏商品", "price": "20.00", "user_price": "20.00",
             "stock": "充足", "stock_state": 3, "status": 1, "hide": 1, "tags": "成品账号"},
            {"name": "GPT 无 id 商品", "price": "20.00", "stock": "充足", "status": 1},
        ]}
        offers = adapters.ai_melody(json.dumps(payload), base)
        by_url = {o["source_url"]: o for o in offers}
        self.assertEqual(len(offers), 2, [o["title"] for o in offers])
        self.assertIn("https://ai-melody.shop/item/285", by_url)
        self.assertIn("https://ai-melody.shop/item/201", by_url)
        # 即将售罄（stock_state=1）仍有货可拍，应保留并直达商品页
        self.assertEqual(by_url["https://ai-melody.shop/item/201"]["deal_type"], "finished_account")
        g = by_url["https://ai-melody.shop/item/285"]
        self.assertEqual(g["deal_type"], "finished_account", "成品账号不能标成卡密")
        self.assertNotIn("类型待人工核对", g["notes"])
        self.assertIn("非常多", g["notes"])

        # 真实 fixture 全部直达 /item/<id>，无 #commodity 假锚点、无已售罄、无「类型待人工核对」
        real = adapters.ai_melody((FIX / "ai_melody.html").read_text(encoding="utf-8"), base)
        self.assertTrue(real)
        for o in real:
            self.assertRegex(o["source_url"], r"^https://ai-melody\.shop/item/\d+$")
            self.assertNotIn("已售罄", o.get("notes") or "")
            self.assertNotIn("类型待人工核对", o.get("notes") or "")

    def test_ai_melody_recharge_and_cdk_types(self):
        base = "https://ai-melody.shop/"
        payload = {"code": 200, "data": [
            {"id": 46, "name": "Claude pro【官方直充｜月卡】", "price": "148", "tags": "官方充值", "stock": "一般"},
            {"id": 1119, "name": "Super Grok 3月 CDK（卡密兑换）", "price": "95", "tags": "", "stock": "充足"},
        ]}
        offers = {o["source_url"]: o for o in adapters.ai_melody(json.dumps(payload), base)}
        self.assertEqual(offers["https://ai-melody.shop/item/46"]["deal_type"], "recharge")
        self.assertEqual(offers["https://ai-melody.shop/item/1119"]["deal_type"], "card_key")

    def test_jiayl_excludes_excluded_section_and_statuses(self):
        # 价引力 <details class="ex">「不参与排名的报价」(#exl / div.exr) 整段不得收录：
        # 其中包含 缺货 / 超过有效期未核验 / 费用未知 / 同店同档更贵的 SKU。
        offers = adapters.jiayl((FIX / "jiayl.html").read_text(encoding="utf-8"), CASES[0][1])
        self.assertTrue(offers, "fixture #obl 有参与排名报价，应非空")
        bad = ("缺货", "售罄", "补货", "超过有效期", "未核验", "费用未知", "仅限新客", "同店同档更贵")
        for o in offers:
            blob = " ".join(o.get("tags", [])) + " " + o.get("notes", "")
            for b in bad:
                self.assertNotIn(b, blob, f"不得收录排除状态 {b}: {o['title']}")
            self.assertTrue(o["source_url"].startswith("https://jiayl.cc/go/"), o["source_url"])
        # fixture 中具体已知 exr 报价 /go/667（超过有效期未核验）不得出现
        self.assertFalse(any(o["source_url"].endswith("/go/667") for o in offers))

    def test_jiayl_synthetic_dom_only_ranked_with_go_link(self):
        html_doc = """<html><body>
        <div class="obl" id="obl">
          <div class="ofr best" id="o100">
            <div class="mer"><a href="/merchants/s1"><b>商家甲</b></a></div>
            <span class="t t-br">1 个月</span><span class="t t-mute">新店</span>
            <p class="otl" title="Gemini Pro 1个月成品号">Gemini Pro 1个月成品号</p>
            <span class="pr-n">¥<span class="pr-v">48.40</span></span>
            <span class="comp">无额外手续费</span>
            <a class="pp cta" href="/go/100">去购买</a>
          </div>
          <div class="ofr spo" id="spo">
            <div class="mer"><a href="/merchants/s2"><b>赞助商家</b></a></div>
            <p class="otl" title="Gemini Pro 赞助位">Gemini Pro 赞助位</p>
            <span class="pr-n">¥38.00</span><a class="cta" href="/advertise">推广</a>
          </div>
          <div class="ofr" id="o101">
            <div class="mer"><a href="/merchants/s1"><b>商家甲</b></a></div>
            <span class="t t-mute">缺货</span>
            <p class="otl" title="Gemini Pro 缺货行">Gemini Pro 缺货行</p>
            <span class="pr-n">¥39.00</span><a class="pp cta" href="/go/101">去购买</a>
          </div>
          <div class="ofr" id="o102">
            <div class="mer"><a href="/merchants/s1"><b>商家甲</b></a></div>
            <span class="t t-high">超过有效期未核验</span>
            <p class="otl" title="Gemini Pro 过期未核验行">Gemini Pro 过期未核验行</p>
            <span class="pr-n">¥40.00</span><a class="pp cta" href="/go/102">去购买</a>
          </div>
          <div class="ofr" id="o103">
            <div class="mer"><a href="/merchants/s1"><b>商家甲</b></a></div>
            <p class="otl" title="Gemini Pro 无购买链接行">Gemini Pro 无购买链接行</p>
            <span class="pr-n">¥41.00</span><button class="cta">补货提醒</button>
          </div>
        </div>
        <details class="ex"><div id="exl">
          <div class="exr" id="o200">
            <div class="mer"><a href="/merchants/s3"><b>商家乙</b></a></div>
            <span class="t t-high">超过有效期未核验</span>
            <p class="otl" title="Gemini Pro 排除区报价">Gemini Pro 排除区报价</p>
            <span class="pr-n">¥30.00</span><a class="btn cta" href="/go/200">去购买</a>
          </div>
        </div></details>
        </body></html>"""
        offers = adapters.jiayl(html_doc, CASES[0][1])
        self.assertEqual(len(offers), 1, offers)
        o = offers[0]
        self.assertEqual(o["source_url"], "https://jiayl.cc/go/100")
        self.assertEqual(o["price_cny"], 48.4)
        self.assertEqual(o["seller"], "商家甲")
        self.assertEqual(o["duration"], "1 个月")
        self.assertIn("新店", o["tags"])
        self.assertNotIn("缺货", " ".join(o["tags"]) + o["notes"])

    def test_jiayl_missing_obl_returns_empty(self):
        html_doc = """<html><body>
        <div class="exr" id="o200"><p class="otl" title="Gemini Pro 无排名容器"></p>
        <span class="pr-n">¥30.00</span><a href="/go/200">去购买</a></div>
        </body></html>"""
        self.assertEqual(adapters.jiayl(html_doc, CASES[0][1]), [])

