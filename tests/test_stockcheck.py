import os, sys, unittest
from urllib.error import URLError
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import stockcheck


def cand(go="/go/2082", title="Gemini Pro 1个月会员成品号"):
    return dict(title=title, line="gemini", deal_type="finished_account",
                price_cny=63.8, price_note="无额外手续费",
                source_url="https://jiayl.cc" + go, source="jiayl",
                seller="小北Ai", tags=[], notes="", duration="1 个月")


class FakeTransport:
    """Injectable transport replacing network I/O in tests."""
    def __init__(self, redirects=None, post_responses=None, get_responses=None):
        self.redirects = redirects or {}
        self.post_responses = post_responses or {}
        self.get_responses = get_responses or {}
        self.post_calls = []
        self.get_calls = []

    def open_no_redirect(self, url, timeout=15):
        val = self.redirects[url]
        if isinstance(val, Exception):
            raise val
        return val

    def post_json(self, url, payload, referer=None, timeout=15):
        self.post_calls.append((url, payload))
        val = self.post_responses[url]
        if isinstance(val, Exception):
            raise val
        return val

    def get_json(self, url, referer=None, timeout=15):
        self.get_calls.append(url)
        val = self.get_responses[url]
        if isinstance(val, Exception):
            raise val
        return val


def check(o, t):
    return stockcheck.verify_offer_stock(
        o, open_no_redirect=t.open_no_redirect, post_json=t.post_json,
        get_json=t.get_json, sleeper=lambda s: None)


class TestStockCheck16688(unittest.TestCase):
    def test_in_stock_normal(self):
        t = FakeTransport(
            redirects={"https://jiayl.cc/go/2082": (302, "https://www.16688.com.cn/goods/G91143720")},
            post_responses={"https://www.16688.com.cn/shopApi/goods/detail": {
                "code": 1, "msg": "success",
                "data": {"goods_no": "G91143720", "price": 63.8,
                         "stock_available_status": "normal", "stock_available_quantity": 7,
                         "delivery_method": 1}}})
        v = check(cand(), t)
        self.assertIs(v["in_stock"], True, v)
        self.assertEqual(v["merchant_url"], "https://www.16688.com.cn/goods/G91143720")
        self.assertEqual(v["price"], 63.8)
        self.assertIn("7", v["stock_note"])
        self.assertEqual(t.post_calls[0][1], {"goods_no": "G91143720"})

    def test_product_not_exists(self):
        t = FakeTransport(
            redirects={"https://jiayl.cc/go/3642": (302, "https://www.16688.com.cn/goods/G93890482")},
            post_responses={"https://www.16688.com.cn/shopApi/goods/detail": {
                "code": 0, "msg": "商品不存在", "data": None}})
        v = check(cand("/go/3642"), t)
        self.assertIs(v["in_stock"], False)
        self.assertEqual(v["reason"], "merchant_not_exists")

    def test_stock_status_out(self):
        t = FakeTransport(
            redirects={"https://jiayl.cc/go/1": (302, "https://www.16688.com.cn/goods/G1")},
            post_responses={"https://www.16688.com.cn/shopApi/goods/detail": {
                "code": 1, "msg": "success",
                "data": {"goods_no": "G1", "price": 50, "stock_available_status": "out",
                         "stock_available_quantity": 0}}})
        v = check(cand("/go/1"), t)
        self.assertIs(v["in_stock"], False)
        self.assertEqual(v["reason"], "merchant_out_of_stock")

    def test_stock_qty_zero_even_if_status_blank(self):
        t = FakeTransport(
            redirects={"https://jiayl.cc/go/1": (302, "https://www.16688.com.cn/goods/G1")},
            post_responses={"https://www.16688.com.cn/shopApi/goods/detail": {
                "code": 1, "msg": "success",
                "data": {"goods_no": "G1", "price": 50, "stock_available_status": "",
                         "stock_available_quantity": 0}}})
        self.assertIs(check(cand("/go/1"), t)["in_stock"], False)

    def test_manual_unlimited_stock_ok(self):
        t = FakeTransport(
            redirects={"https://jiayl.cc/go/3567": (302, "https://www.16688.com.cn/goods/G52759413")},
            post_responses={"https://www.16688.com.cn/shopApi/goods/detail": {
                "code": 1, "msg": "success",
                "data": {"goods_no": "G52759413", "price": 55,
                         "stock_available_status": "", "stock_available_quantity": -1,
                         "delivery_method": 3}}})
        v = check(cand("/go/3567"), t)
        self.assertIs(v["in_stock"], True)
        self.assertEqual(v["price"], 55.0)

    def test_no_redirect_or_self_redirect_rejected(self):
        t1 = FakeTransport(redirects={"https://jiayl.cc/go/9": (200, None)})
        v1 = check(cand("/go/9"), t1)
        self.assertIs(v1["in_stock"], False)
        self.assertEqual(v1["reason"], "no_redirect")
        # 302 loops back to jiayl page -> not a merchant product
        t2 = FakeTransport(redirects={"https://jiayl.cc/go/9": (302, "https://jiayl.cc/subscriptions/x")})
        v2 = check(cand("/go/9"), t2)
        self.assertIs(v2["in_stock"], False)

    def test_network_error_returns_none_not_false(self):
        t = FakeTransport(redirects={"https://jiayl.cc/go/1": URLError("boom")})
        v = check(cand("/go/1"), t)
        self.assertIsNone(v["in_stock"], "网络异常属于未核实( None )，不能当成确认无货或确认有货")
        t2 = FakeTransport(
            redirects={"https://jiayl.cc/go/1": (302, "https://www.16688.com.cn/goods/G1")},
            post_responses={"https://www.16688.com.cn/shopApi/goods/detail": TimeoutError("slow")})
        self.assertIsNone(check(cand("/go/1"), t2)["in_stock"])


class TestStockCheckOtherDomains(unittest.TestCase):
    def test_guitai_in_stock_and_sold_out(self):
        url = "https://guitai.cc/api/v1/public/products/antigravity-pro-regular-account"
        t = FakeTransport(
            redirects={"https://jiayl.cc/go/3563": (302, "https://guitai.cc/products/antigravity-pro-regular-account")},
            get_responses={url: {"status_code": 0, "data": {
                "is_sold_out": False, "stock_status": "low_stock", "price_amount": "159.99"}}})
        v = check(cand("/go/3563"), t)
        self.assertIs(v["in_stock"], True)
        self.assertEqual(v["price"], 159.99)

        t2 = FakeTransport(
            redirects={"https://jiayl.cc/go/3563": (302, "https://guitai.cc/products/antigravity-pro-regular-account")},
            get_responses={url: {"status_code": 0, "data": {
                "is_sold_out": True, "stock_status": "out_of_stock", "price_amount": "159.99"}}})
        v2 = check(cand("/go/3563"), t2)
        self.assertIs(v2["in_stock"], False)
        self.assertEqual(v2["reason"], "merchant_out_of_stock")

    def test_unknown_merchant_domain_fail_closed(self):
        t = FakeTransport(redirects={"https://jiayl.cc/go/5": (302, "https://shop-unknown.example/p/123")})
        v = check(cand("/go/5"), t)
        self.assertIs(v["in_stock"], False)
        self.assertEqual(v["reason"], "unverified_merchant_domain")


class TestStockCheckMelody(unittest.TestCase):
    def _catalog_resp(self):
        return {"code": 200, "data": [
            {"id": 285, "name": "GROK 专属普号", "price": "5.80", "user_price": "5.80",
             "stock": "非常多", "stock_state": 4, "status": 1, "hide": 0},
            {"id": 299, "name": "GPT 已售罄", "price": "20.00", "user_price": "20.00",
             "stock": "已售罄", "stock_state": 0, "status": 1, "hide": 0},
        ]}

    def test_melody_direct_item_url_verified_and_cached(self):
        cat_url = "https://ai-melody.shop/user/api/index/commodity?categoryId=0"
        t = FakeTransport(get_responses={cat_url: self._catalog_resp()})
        cache = {}
        o1 = dict(source_url="https://ai-melody.shop/item/285", price_cny=5.8, notes="库存:非常多")
        v1 = stockcheck.verify_offer_stock(o1, get_json=t.get_json, sleeper=lambda s: None, cache=cache)
        self.assertIs(v1["in_stock"], True, v1)
        self.assertEqual(v1["merchant_url"], "https://ai-melody.shop/item/285")
        self.assertEqual(v1["price"], 5.8)

        # 同轮第二条核验命中缓存，不再重复请求目录 API
        o2 = dict(source_url="https://ai-melody.shop/item/299", price_cny=20.0, notes="库存:充足")
        v2 = stockcheck.verify_offer_stock(o2, get_json=t.get_json, sleeper=lambda s: None, cache=cache)
        self.assertIs(v2["in_stock"], False)
        self.assertEqual(v2["reason"], "merchant_out_of_stock")
        self.assertEqual(len(t.get_calls), 1, "同轮 melody 商品目录应只请求一次并复用缓存")

    def test_melody_missing_item_is_not_exists(self):
        cat_url = "https://ai-melody.shop/user/api/index/commodity?categoryId=0"
        t = FakeTransport(get_responses={cat_url: self._catalog_resp()})
        v = stockcheck.verify_offer_stock(dict(source_url="https://ai-melody.shop/item/99999"),
                                          get_json=t.get_json, sleeper=lambda s: None, cache={})
        self.assertIs(v["in_stock"], False)
        self.assertEqual(v["reason"], "merchant_not_exists")

    def test_melody_catalog_network_failure_is_unverified(self):
        cat_url = "https://ai-melody.shop/user/api/index/commodity?categoryId=0"
        t = FakeTransport(get_responses={cat_url: URLError("down")})
        v = stockcheck.verify_offer_stock(dict(source_url="https://ai-melody.shop/item/285"),
                                          get_json=t.get_json, sleeper=lambda s: None, cache={})
        self.assertIsNone(v["in_stock"])

    def test_enrich_replaces_stale_stock_note_without_duplication(self):
        raw = dict(source_url="https://ai-melody.shop/item/285", price_cny=5.8, notes="库存:充足", tags=["成品账号"])
        v = {"in_stock": True, "reason": "ok", "merchant_url": "https://ai-melody.shop/item/285",
             "price": 5.8, "stock_note": "库存:非常多"}
        o = stockcheck._enrich(raw, v)
        self.assertEqual(o["notes"], "库存:非常多")
        self.assertNotIn("库存:充足", o["notes"])
        self.assertIn("现货已核", o["tags"])


class TestFilterVerifiedInStock(unittest.TestCase):
    def test_keeps_only_verified_and_enriches_without_mutating_input(self):
        offers = [cand("/go/1", "Gemini Pro 有货成品号"), cand("/go/2", "Gemini Pro 无货成品号")]
        import copy
        orig = copy.deepcopy(offers)

        def fake_verify(o, **kw):
            if o["source_url"].endswith("/go/1"):
                return {"in_stock": True, "reason": "ok",
                        "merchant_url": "https://www.16688.com.cn/goods/G100",
                        "price": 65.0, "stock_note": "商家现货库存 7 件"}
            return {"in_stock": False, "reason": "merchant_out_of_stock",
                    "merchant_url": "https://www.16688.com.cn/goods/G200", "price": None, "stock_note": ""}

        kept, report = stockcheck.filter_verified_in_stock(offers, verify_fn=fake_verify, sleeper=lambda s: None)
        self.assertEqual(offers, orig, "不得修改入参字典")
        self.assertEqual(len(kept), 1)
        self.assertEqual(report["checked"], 2)
        self.assertEqual(report["kept"], 1)
        self.assertEqual(report["removed"], 1)
        self.assertEqual(report["errors"], 0)
        o = kept[0]
        self.assertEqual(o["source_url"], "https://www.16688.com.cn/goods/G100")
        self.assertEqual(o["price_cny"], 65.0)
        self.assertIn("现货已核", o["tags"])
        self.assertIn("7 件", o["notes"])

    def test_errors_counted_separately_from_confirmed_removed(self):
        offers = [cand("/go/1", "A 成品号"), cand("/go/2", "B 成品号")]

        def fake_verify(o, **kw):
            return {"in_stock": None, "reason": "network_error", "merchant_url": None, "price": None, "stock_note": ""}

        kept, report = stockcheck.filter_verified_in_stock(offers, verify_fn=fake_verify, sleeper=lambda s: None)
        self.assertEqual(kept, [])
        self.assertEqual(report["errors"], 2)
        self.assertEqual(report["removed"], 0)


if __name__ == "__main__":
    unittest.main()
