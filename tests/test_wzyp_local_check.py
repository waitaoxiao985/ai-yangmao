import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import collect
import store
import wzyp_local_check as wz


def offer(oid, url, **kw):
    o = dict(id=oid, title="ChatGPT Plus 月卡", line="chatgpt", deal_type="card_key",
             price_cny=10, source="aiapiprice", source_url=url, seller="S",
             status="active", first_seen="2026-12-25", last_seen="2026-12-30",
             price_history=[], stock_unverified=True)
    o.update(kw)
    return o


class TestDropNewWzyp(unittest.TestCase):
    def test_new_wzyp_dropped_existing_kept_and_aligned(self):
        existing = [offer(store.offer_id("aiapiprice", "https://wzyp.cn/item/aaa", "旧标题"),
                          "https://wzyp.cn/item/aaa", title="旧标题")]
        incoming = [
            dict(title="新标题", source="aiapiprice", source_url="https://wzyp.cn/item/aaa", price_cny=9),
            dict(title="全新商品", source="aiapiprice", source_url="https://wzyp.cn/item/bbb", price_cny=9),
            dict(title="别家", source="aiapiprice", source_url="https://www.16688.com.cn/goods/G1", price_cny=9),
        ]
        kept, dropped = collect.drop_new_wzyp_offers(existing, incoming)
        self.assertEqual(dropped, 1)
        self.assertEqual([k["source_url"] for k in kept],
                         ["https://wzyp.cn/item/aaa", "https://www.16688.com.cn/goods/G1"])
        # 已有条目对齐旧标题，upsert 时命中同一 id，不产生重复新条
        self.assertEqual(kept[0]["title"], "旧标题")
        merged, changes = store.upsert_offers(existing, kept[:1], "2026-12-30")
        self.assertEqual(len(merged), 1)
        self.assertEqual(changes["added"], [])


class TestWzypLocalCheck(unittest.TestCase):
    def _setup(self, d, offers):
        store.save_json(os.path.join(d, "offers.json"), offers)
        store.save_json(os.path.join(d, "meta.json"), {})

    def test_listed_and_out_applied_unknown_kept(self):
        offers = [offer("w1", "https://wzyp.cn/item/aaa"),
                  offer("w2", "https://wzyp.cn/item/bbb"),
                  offer("w3", "https://wzyp.cn/item/ccc"),
                  offer("x1", "https://www.16688.com.cn/goods/G1")]
        with tempfile.TemporaryDirectory() as d:
            self._setup(d, offers)

            def post(url, payload, referer, timeout=10):
                k = payload["goods_key"]
                if k == "aaa":
                    return {"code": 1, "data": {"status": 1, "price": 11, "name": "ChatGPT Plus 月卡"}}
                if k == "bbb":
                    return {"code": 0, "msg": "商品不存在", "data": None}
                return {"code": 500, "msg": "繁忙"}

            res = wz.run(data_dir=d, post=post, sleeper=lambda s: None, interval=0,
                         now_iso="2026-12-30T19:00:00+08:00", log=lambda *a: None)
            self.assertEqual(res["answered"], 2)
            saved = {o["id"]: o for o in json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))}
            self.assertEqual(saved["w1"]["stock_kind"], "listed")
            self.assertFalse(saved["w1"]["stock_unverified"])
            self.assertEqual(saved["w1"]["live_price"], 11)
            self.assertEqual(saved["w2"]["status"], "archived")
            self.assertTrue(saved["w2"]["unlisted"])
            self.assertTrue(saved["w3"]["stock_unverified"])  # 未确认不误杀
            self.assertEqual(saved["w3"]["status"], "active")
            meta = json.loads((pathlib.Path(d) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["wzyp_local_check_summary"]["answered"], 2)

    def test_all_fail_aborts_without_writing(self):
        offers = [offer(f"w{i}", f"https://wzyp.cn/item/k{i}") for i in range(6)]
        with tempfile.TemporaryDirectory() as d:
            self._setup(d, offers)
            before = (pathlib.Path(d) / "offers.json").read_bytes()

            def post(url, payload, referer, timeout=10):
                raise TimeoutError("waf")

            res = wz.run(data_dir=d, post=post, sleeper=lambda s: None, interval=0,
                         now_iso="2026-12-30T19:00:00+08:00", log=lambda *a: None)
            self.assertTrue(res["aborted"])
            self.assertEqual((pathlib.Path(d) / "offers.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
