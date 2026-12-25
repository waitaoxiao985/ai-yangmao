import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import store

def raw(title="Gemini Pro 成品号", price=38.5, **kw):
    d = dict(title=title, line="gemini", deal_type="finished_account",
             price_cny=price, source="jiayl",
             source_url="https://jiayl.cc/subscriptions/gemini-pro-any-account")
    d.update(kw); return d

class TestStore(unittest.TestCase):
    def test_id_stable_and_norm(self):
        a = store.offer_id("jiayl", "u", "Gemini  Pro 成品号")
        b = store.offer_id("jiayl", "u", "Gemini Pro 成品号")
        self.assertEqual(a, b); self.assertEqual(len(a), 12)

    def test_upsert_add_and_dedupe(self):
        merged, ch = store.upsert_offers([], [raw(), raw()], "2026-12-25")
        self.assertEqual(len(merged), 1); self.assertEqual(len(ch["added"]), 1)
        self.assertEqual(merged[0]["first_seen"], "2026-12-25")

    def test_price_history_cap(self):
        m, _ = store.upsert_offers([], [raw(price=10)], "2026-12-01")
        for i in range(12):
            m, _ = store.upsert_offers(m, [raw(price=10 + i + 1)], f"2026-12-{i+2:02d}")
        self.assertEqual(len(m[0]["price_history"]), 10)
        self.assertEqual(m[0]["price_cny"], 22)

    def test_stale_and_archive_and_revive(self):
        m, _ = store.upsert_offers([], [raw()], "2026-12-01")
        m, _ = store.upsert_offers(m, [], "2026-12-04")
        self.assertEqual(m[0]["status"], "stale")
        m, _ = store.upsert_offers(m, [], "2026-12-08")
        self.assertEqual(m[0]["status"], "archived")
        m, ch = store.upsert_offers(m, [raw()], "2026-12-09")
        self.assertEqual(m[0]["status"], "active"); self.assertEqual(len(ch["revived"]), 1)

    def test_json_roundtrip_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            store.save_json(p, {"a": 1}); self.assertEqual(store.load_json(p, None), {"a": 1})
            self.assertEqual(store.load_json(os.path.join(d, "no.json"), "dflt"), "dflt")

    def test_price_band(self):
        self.assertEqual(store.price_band(0), "free")
        self.assertEqual(store.price_band(10), "le10")
        self.assertEqual(store.price_band(50), "le50")
        self.assertEqual(store.price_band(100), "le100")
        self.assertEqual(store.price_band(101), "gt100")

    def test_same_day_price_history_collapse(self):
        # 最终修复 wave 3：同日多次改价折叠为单条历史（更新价而非追加），changes 同 id 去重。
        m, _ = store.upsert_offers([], [raw(price=10)], "2026-12-25")
        self.assertEqual(m[0]["price_history"], [{"date": "2026-12-25", "price": 10}])
        m, ch = store.upsert_offers(m, [raw(price=20), raw(price=30)], "2026-12-25")
        self.assertEqual(m[0]["price_cny"], 30)
        self.assertEqual(m[0]["price_history"], [{"date": "2026-12-25", "price": 30}])
        self.assertEqual(ch["price_changed"], [m[0]["id"]])

    def test_changes_dedupe_order_preserving(self):
        # 最终修复 wave 3：changes 列表保序去重（多 id 在一轮内多次改价）。
        m, _ = store.upsert_offers([], [raw(title="A", price=10), raw(title="B", price=10)], "2026-12-25")
        idA = store.offer_id("jiayl", raw()["source_url"], "A")
        idB = store.offer_id("jiayl", raw()["source_url"], "B")
        m, ch = store.upsert_offers(m, [raw(title="A", price=20), raw(title="B", price=20),
                                        raw(title="A", price=30), raw(title="B", price=30)], "2026-12-26")
        self.assertEqual(ch["price_changed"], [idA, idB])
        self.assertEqual(len(m), 2)

if __name__ == "__main__":
    unittest.main()
