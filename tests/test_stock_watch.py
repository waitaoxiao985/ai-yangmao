import os, sys, json, tempfile, unittest, pathlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import store

NOW = "2026-12-25T20:45:00+08:00"
TODAY = "2026-12-25"


def base_offer(oid, **kw):
    o = dict(id=oid, title="测试商品", line="chatgpt", deal_type="card_key", risk="medium",
             price_cny=10.0, source="aiapiprice", source_url="https://example.com/a",
             seller="店", warranty="未注明", duration="1月", delivery="卡密", price_note="",
             tags=[], notes="", first_seen=TODAY, last_seen=TODAY, status="active",
             price_history=[{"date": TODAY, "price": 10.0}])
    o.update(kw)
    return o


class TestPureObservations(unittest.TestCase):
    def setUp(self):
        import stock_watch
        self.sw = stock_watch

    def test_melody_labels_and_out_conditions(self):
        self.assertEqual(self.sw.melody_stock_label("充足"), "库存充足")
        self.assertEqual(self.sw.melody_stock_label("即将售罄"), "即将售罄")
        self.assertEqual(self.sw.obs_melody_item({"stock": "充足", "stock_state": 1, "status": 1})["kind"], "level")
        o = self.sw.obs_melody_item({"stock": "即将售罄", "stock_state": 1, "status": 1})
        self.assertEqual((o["kind"], o["text"]), ("level", "即将售罄"))
        out1 = self.sw.obs_melody_item({"stock": "已售罄", "stock_state": 0, "status": 1})
        self.assertEqual((out1["kind"], out1["text"]), ("out", "已售罄"))
        out2 = self.sw.obs_melody_item({"stock": "充足", "stock_state": 1, "status": 0})
        self.assertEqual(out2["kind"], "out")
        self.assertEqual(self.sw.obs_melody_item(None)["kind"], "out")

    def test_16688_response_exact_low_and_out(self):
        sw = self.sw
        exact = sw.obs_16688_response({"code": 1, "data": {"stock_available_status": "high", "stock_available_quantity": 246}})
        self.assertEqual((exact["kind"], exact["qty"], exact["text"]), ("exact", 246, "库存 246 件"))
        out_st = sw.obs_16688_response({"code": 1, "data": {"stock_available_status": "out", "stock_available_quantity": 50}})
        self.assertEqual((out_st["kind"], out_st["text"]), ("out", "已售罄"))
        out_q0 = sw.obs_16688_response({"code": 1, "data": {"stock_available_status": "high", "stock_available_quantity": 0}})
        self.assertEqual(out_q0["kind"], "out")
        manual = sw.obs_16688_response({"code": 1, "data": {"stock_available_status": "high", "stock_available_quantity": None, "delivery_method": 2}})
        self.assertEqual(manual["kind"], "level")
        self.assertIsNone(manual["qty"])
        gone = sw.obs_16688_response({"code": 0, "msg": "商品不存在", "data": None})
        self.assertEqual((gone["kind"], gone["text"]), ("out", "已下架"))
        bad = sw.obs_16688_response(None)
        self.assertEqual(bad["kind"], "unknown")

    def test_wzyp_response_rules(self):
        sw = self.sw
        ok = sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 11.5}})
        self.assertEqual(ok["kind"], "listed")
        self.assertIn("未标库存", ok["text"])
        off = sw.obs_wzyp_response({"code": 1, "data": {"status": 0}})
        self.assertEqual(off["kind"], "out")
        missing = sw.obs_wzyp_response({"code": 0, "msg": "商品不存在", "data": None})
        self.assertEqual((missing["kind"], missing["text"]), ("out", "已下架"))
        not_shelf = sw.obs_wzyp_response({"code": 0, "msg": "商品未上架，如有疑问请联系商家", "data": None})
        self.assertEqual((not_shelf["kind"], not_shelf["text"]), ("out", "已下架"))
        other_err = sw.obs_wzyp_response({"code": 0, "msg": "系统繁忙", "data": None})
        self.assertEqual(other_err["kind"], "unknown")
        self.assertEqual(sw.obs_wzyp_response(None)["kind"], "unknown")

    def test_title_similarity_and_match_shop_goods(self):
        sw = self.sw
        goods = [
            {"goods_no": "G1", "name": "ChatGPT Plus 月卡直充", "price": 120.0, "stock_available_quantity": 30},
            {"goods_no": "G2", "name": "ChatGPT Plus 月卡直充 尊享版", "price": 120.0, "stock_available_quantity": 5},
            {"goods_no": "G3", "name": "Claude Pro 独享", "price": 150.0, "stock_available_quantity": 9},
        ]
        # 同价唯一 → 直接命中
        only_one_price = [goods[2]]
        m1 = sw.match_shop_goods({"title": "Claude Pro", "price_cny": 150}, only_one_price)
        self.assertEqual(m1["goods_no"], "G3")
        # 同价两个但标题显著区分
        m2 = sw.match_shop_goods({"title": "ChatGPT Plus 月卡直充 尊享版", "price_cny": 120}, goods)
        self.assertIsNotNone(m2)
        self.assertEqual(m2["goods_no"], "G2")
        # 无同价商品 → 不跨价乱猜
        self.assertIsNone(sw.match_shop_goods({"title": "Claude Pro 独享", "price_cny": 99}, goods))
        # 同价且标题完全无法区分 → None
        amb = [{"goods_no": "A", "name": "卡密", "price": 10}, {"goods_no": "B", "name": "卡密", "price": 10}]
        self.assertIsNone(sw.match_shop_goods({"title": "卡密", "price_cny": 10}, amb))
        # 跨品牌防串货：G。rok 去标点后识别为 grok，不能配给 chatgpt
        cross_brand = [{"goods_no": "X1", "name": "【官方充值】G。rok Plus 卡充CDK", "price": 55, "stock_available_quantity": 22}]
        self.assertIsNone(sw.match_shop_goods({"title": "ChatGPT Plus 官方直充", "line": "chatgpt", "price_cny": 55}, cross_brand))
        # 同品牌缩写/无完整英文品牌词但明确含本品牌则不误杀
        same_brand = [{"goods_no": "X2", "name": "Claude成品号Free版微软邮箱", "price": 1.7}]
        self.assertIsNotNone(sw.match_shop_goods({"title": "Claude 基础账号", "line": "claude", "price_cny": 1.7}, same_brand))


class TestApplyObservation(unittest.TestCase):
    def setUp(self):
        import stock_watch
        self.sw = stock_watch

    def test_apply_exact_preserves_id_and_sets_check_time(self):
        o = base_offer("id1", source_url="https://www.16688.com.cn/shop/S1")
        obs = {"kind": "exact", "qty": 8, "text": "库存 8 件", "reason": "ok", "source": "16688 商品接口",
               "extra": {"merchant_goods_no": "G99", "source_url": "https://www.16688.com.cn/goods/G99"}}
        n, ev = self.sw.apply_observation(o, obs, NOW, TODAY)
        self.assertEqual(ev, "ok")
        self.assertEqual(n["id"], "id1")
        self.assertEqual(n["source_url"], "https://www.16688.com.cn/goods/G99")
        self.assertEqual(n["merchant_goods_no"], "G99")
        self.assertEqual((n["stock_kind"], n["stock_qty"], n["stock_text"]), ("exact", 8, "库存 8 件"))
        self.assertEqual(n["stock_checked_at"], NOW)
        self.assertFalse(n["stock_unverified"])
        # 原 dict 不被原地修改
        self.assertEqual(o["source_url"], "https://www.16688.com.cn/shop/S1")

    def test_apply_out_moves_to_archived_and_unlisted(self):
        o = base_offer("id2", status="active")
        obs = {"kind": "out", "text": "已售罄", "reason": "商家接口确认库存售罄", "source": "t"}
        n, ev = self.sw.apply_observation(o, obs, NOW, TODAY)
        self.assertEqual(ev, "delisted")
        self.assertEqual(n["status"], "archived")
        self.assertTrue(n["unlisted"])
        self.assertEqual(n["stock_kind"], "out")
        self.assertEqual(n["stock_text"], "已售罄")
        self.assertIn("售罄", n["delist_reason"])
        # 再次对同一商品标记 out：返回 still_out，不重复计新增下架
        n2, ev2 = self.sw.apply_observation(n, obs, NOW, TODAY)
        self.assertEqual(ev2, "still_out")
        self.assertTrue(n2["unlisted"])

    def test_unknown_preserves_previous_stock_and_status(self):
        o = base_offer("id3", stock_kind="exact", stock_qty=20, stock_text="库存 20 件",
                       stock_checked_at="2026-12-25T18:00:00+08:00", status="active")
        n, ev = self.sw.apply_observation(o, {"kind": "unknown", "reason": "timeout"}, NOW, TODAY)
        self.assertEqual(ev, "unknown")
        self.assertEqual(n["status"], "active")
        self.assertEqual(n["stock_kind"], "exact")
        self.assertEqual(n["stock_qty"], 20)
        self.assertEqual(n["stock_text"], "库存 20 件")
        self.assertEqual(n["stock_checked_at"], "2026-12-25T18:00:00+08:00")
        self.assertTrue(n["stock_unverified"])
        self.assertEqual(n["stock_attempt_at"], NOW)

    def test_miss_first_round_keeps_listed_second_round_delists(self):
        o = base_offer("id4", stock_kind="listed", stock_text="源站在售·未标库存数",
                       stock_checked_at="2026-12-25T18:00:00+08:00")
        m = {"kind": "miss", "text": "已下架", "reason": "源站列表未收录"}
        n1, ev1 = self.sw.apply_observation(o, m, NOW, TODAY)
        self.assertEqual(ev1, "miss_pending")
        self.assertEqual(n1["status"], "active")  # 第 1 轮不误删出主列表
        self.assertTrue(n1["delist_pending"])
        n2, ev2 = self.sw.apply_observation(n1, m, NOW, TODAY)
        self.assertEqual(ev2, "delisted")
        self.assertEqual(n2["status"], "archived")
        self.assertTrue(n2["unlisted"])
        self.assertEqual(n2["stock_text"], "已下架")

    def test_unlisted_recovers_to_main_list_when_back_in_stock(self):
        o = base_offer("id5", status="archived", unlisted=True, delist_reason="此前下架", stock_kind="out")
        obs = {"kind": "level", "text": "库存充足", "source": "商家库存接口"}
        n, ev = self.sw.apply_observation(o, obs, NOW, TODAY)
        self.assertEqual(ev, "revived")
        self.assertEqual(n["status"], "active")
        self.assertFalse(n["unlisted"])
        self.assertFalse(n.get("delist_reason"))

    def test_daily_upsert_does_not_resurrect_unlisted_items_or_wipe_stock_fields(self):
        # 商家接口确认下架（unlisted=True）后，聚合页仍缓存该商品时，每日 upsert 不得把它拉回 active
        existing = [base_offer(store.offer_id("aiapiprice", "https://example.com/u1", "聚合缓存商品"),
                               title="聚合缓存商品", source="aiapiprice", source_url="https://example.com/u1", price_cny=29.69,
                               status="archived", unlisted=True, stock_kind="out", stock_text="已下架",
                               stock_checked_at="2026-12-25T20:49:45+08:00", delist_reason="源站商品未上架"),
                    base_offer(store.offer_id("aiapiprice", "https://example.com/k1", "保留库存字段商品"),
                               title="保留库存字段商品", source="aiapiprice", source_url="https://example.com/k1",
                               stock_kind="exact", stock_qty=9, stock_text="库存 9 件")]
        # incoming 以 source/source_url/title 生成同样 id
        inc1 = {k: v for k, v in existing[0].items() if k not in ("id", "unlisted", "stock_kind", "stock_qty", "stock_text", "stock_checked_at", "delist_reason")}
        inc1["status"] = "active"; inc1["last_seen"] = TODAY
        inc2 = {k: v for k, v in existing[1].items() if k not in ("id", "stock_kind", "stock_qty", "stock_text")}
        merged, _ = store.upsert_offers(existing, [inc1, inc2], TODAY)
        by_t = {o["title"]: o for o in merged}
        self.assertEqual(by_t["聚合缓存商品"]["status"], "archived")
        self.assertTrue(by_t["聚合缓存商品"]["unlisted"])
        self.assertEqual(by_t["保留库存字段商品"]["stock_kind"], "exact")
        self.assertEqual(by_t["保留库存字段商品"]["stock_qty"], 9)


def run_inputs(tmp, offers, sources):
    store.save_json(os.path.join(tmp, "offers.json"), offers)
    store.save_json(os.path.join(tmp, "sources.json"), {"sources": sources})
    store.save_json(os.path.join(tmp, "meta.json"), {"last_collect_iso": NOW, "last_collect_date_cn": TODAY})


class TestRunStockWatch(unittest.TestCase):
    def setUp(self):
        import stock_watch
        self.sw = stock_watch
        self.sources = [
            {"key": "jiayl", "name": "价引力", "url": "https://jiayl.cc/x", "adapter": "jiayl", "tier": "fixed", "verify_stock": True},
            {"key": "ai_melody", "name": "Melody", "url": "https://ai-melody.shop/", "adapter": "ai_melody", "tier": "fixed", "verify_stock": True},
            {"key": "aiapiprice", "name": "比价", "url": "https://aiapiprice.com/channels", "adapter": "aiapiprice", "tier": "discovered"},
            {"key": "xychai", "name": "XYAI", "url": "https://www.xychatai.com/pricing", "adapter": "xychai", "tier": "discovered"},
        ]

    def test_multi_route_integration_and_id_stability(self):
        offers = [
            base_offer("j1", source="jiayl", source_url="https://www.16688.com.cn/goods/G111", price_cny=5),
            base_offer("m1", source="ai_melody", source_url="https://ai-melody.shop/item/46"),
            base_offer("m2", source="ai_melody", source_url="https://ai-melody.shop/item/99"),  # 已售罄
            base_offer("wz1", source="aiapiprice", source_url="https://wzyp.cn/item/abc123", price_cny=12),
            base_offer("sh1", source="aiapiprice", source_url="https://www.16688.com.cn/shop/S555", title="GPT Plus 独享月卡", price_cny=99),
            base_offer("xy1", source="xychai", source_url="https://new.xychatai.com/pastel/#/subscribe", title="XYAI 天卡"),
            base_offer("out0", source="aiapiprice", status="archived", title="自然归档的老商品"),
        ]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            calls = {"post": [], "get": []}

            def fake_post(url, payload=None, referer=None, timeout=15):
                calls["post"].append((url, payload))
                if "16688.com.cn/shopApi/goods/detail" in url:
                    if payload["goods_no"] == "G111":
                        return {"code": 1, "data": {"stock_available_quantity": 12, "stock_available_status": "high"}}
                if "wzyp.cn/shopApi/Shop/goodsInfo" in url:
                    return {"code": 1, "data": {"status": 1, "price": 12}}
                if "16688.com.cn/shopApi/goods/list" in url:
                    return {"code": 1, "data": {"list": [{"goods_no": "G999", "name": "GPT Plus 独享月卡", "price": 99, "stock_available_quantity": 33, "stock_available_status": "high"}]}}
                raise AssertionError("unexpected post " + url)

            def fake_get(url, referer=None, timeout=15):
                calls["get"].append(url)
                if "ai-melody.shop" in url:
                    return {"code": 200, "data": [
                        {"id": 46, "stock": "充足", "stock_state": 1, "status": 1},
                        {"id": 99, "stock": "已售罄", "stock_state": 0, "status": 1},
                    ]}
                raise AssertionError("unexpected get " + url)

            def fake_list_runner(src, sleeper):
                # xychai 列表本轮为空（0 条）→ 视为源站列表失败，保留旧数据不误杀
                return {"error": "parse-zero", "offers": []}

            summary = self.sw.run_stock_watch(
                data_dir=d, post_json=fake_post, get_json=fake_get,
                list_runner=fake_list_runner, sleeper=lambda s: None, now_iso=NOW)

            saved = {o["id"]: o for o in json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))}
            self.assertEqual(saved["j1"]["stock_kind"], "exact")
            self.assertEqual(saved["j1"]["stock_qty"], 12)
            self.assertEqual(saved["m1"]["stock_kind"], "level")
            self.assertEqual(saved["m1"]["stock_text"], "库存充足")
            self.assertEqual(saved["m2"]["status"], "archived")   # 已售罄移出主列表
            self.assertTrue(saved["m2"]["unlisted"])
            self.assertEqual(saved["wz1"]["stock_kind"], "listed")
            self.assertEqual(saved["wz1"]["status"], "active")
            self.assertEqual(saved["sh1"]["stock_kind"], "exact")
            self.assertEqual(saved["sh1"]["stock_qty"], 33)
            self.assertEqual(saved["sh1"]["id"], "sh1")           # id 不变
            self.assertEqual(saved["sh1"]["source_url"], "https://www.16688.com.cn/goods/G999")  # 升级直达
            self.assertEqual(saved["xy1"]["status"], "active")    # 列表拉取失败绝不清空
            self.assertEqual(saved["out0"]["status"], "archived")
            self.assertFalse(saved["out0"].get("unlisted"))       # 自然归档不动
            meta = json.loads((pathlib.Path(d) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["last_stock_watch_iso"], NOW)
            self.assertIn("stock_watch_summary", meta)
            # 第二轮对已定位的 merchant_goods_no 直接查 detail，不再走 shop/list
            calls["post"].clear()
            def fake_post2(url, payload=None, referer=None, timeout=15):
                calls["post"].append((url, payload))
                if url.endswith("/goods/detail"):
                    return {"code": 1, "data": {"stock_available_quantity": 30, "stock_available_status": "high"}}
                if "goodsInfo" in url:
                    return {"code": 1, "data": {"status": 1}}
                if "m2" in url:
                    pass
                raise AssertionError("unexpected post2 " + url)
            self.sw.run_stock_watch(data_dir=d, post_json=fake_post2, get_json=fake_get,
                                    list_runner=fake_list_runner, sleeper=lambda s: None,
                                    now_iso="2026-12-25T22:45:00+08:00")
            list_calls = [u for u, _ in calls["post"] if u.endswith("goods/list")]
            self.assertEqual(list_calls, [])  # sh1 已有 goods_no，不再拉店铺列表
            # m2 下架后下一轮会复查是否补货（catalog get 调用）
            self.assertTrue(any("ai-melody.shop" in u for u in calls["get"]))

    def test_shop_match_miss_never_delists_across_rounds(self):
        offers = [base_offer("sh9", source="aiapiprice", source_url="https://www.16688.com.cn/shop/S888", price_cny=77)]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            def post_shop_empty(url, payload=None, referer=None, timeout=15):
                return {"code": 1, "data": {"list": [{"goods_no": "OTHER", "name": "别的商品", "price": 5, "stock_available_quantity": 9}]}}
            for r in range(3):
                self.sw.run_stock_watch(
                    data_dir=d, post_json=post_shop_empty,
                    sleeper=lambda s: None, now_iso=f"2026-12-25T2{r}:00:00+08:00")
            saved = json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))[0]
            self.assertEqual(saved["status"], "active")
            self.assertFalse(saved.get("unlisted", False))
            self.assertEqual(saved["stock_kind"], "listed")
            self.assertIn("待核", saved["stock_text"])

    def test_zero_answered_safety_gate_leaves_files_untouched(self):
        offers = [base_offer("a1", source="aiapiprice", source_url="https://wzyp.cn/item/k1")]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            before = (pathlib.Path(d) / "offers.json").read_bytes()
            def dead_post(*a, **k):
                raise TimeoutError("network down")
            with self.assertRaises(RuntimeError):
                self.sw.run_stock_watch(data_dir=d, post_json=dead_post, get_json=lambda *a, **k: {},
                                        list_runner=lambda s, sleeper: {"error": "err", "offers": []},
                                        sleeper=lambda s: None, now_iso=NOW)
            after = (pathlib.Path(d) / "offers.json").read_bytes()
            self.assertEqual(before, after)  # 磁盘文件字节级未变

    def test_budget_seconds_cutoff_keeps_remaining_unverified_and_finishes(self):
        offers = [base_offer(f"w{i}", source="aiapiprice", source_url=f"https://wzyp.cn/item/key{i}") for i in range(5)]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            fake_clock = [1000.0]
            calls = []
            def slow_post(url, payload=None, referer=None, timeout=15):
                calls.append(payload)
                fake_clock[0] += 400.0  # 每次请求模拟耗时 400 秒
                return {"code": 1, "data": {"status": 1}}
            res = self.sw.run_stock_watch(
                data_dir=d, post_json=slow_post, sleeper=lambda s: None,
                now_iso=NOW, clock=lambda: fake_clock[0], budget_seconds=300)
            self.assertTrue(res.get("budget_cutoff"))
            self.assertEqual(len(calls), 1)  # 第 1 条查完后已超 300s 预算，后 4 条不再发请求
            self.assertEqual(res["answered"], 1)
            saved = json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))
            self.assertTrue(saved[0]["stock_kind"] == "listed")
            for o in saved[1:]:
                self.assertNotIn("stock_kind", o)  # 预算截断的条目不被编造状态
                self.assertTrue(o.get("stock_unverified"))

    def test_dry_run_does_not_write_and_if_stale_minutes_skips(self):
        offers = [base_offer("j1", source="jiayl", source_url="https://www.16688.com.cn/goods/G1")]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            before = (pathlib.Path(d) / "offers.json").read_bytes()
            def post_ok(url, payload=None, referer=None, timeout=15):
                return {"code": 1, "data": {"stock_available_quantity": 5, "stock_available_status": "high"}}
            self.sw.run_stock_watch(data_dir=d, post_json=post_ok, sleeper=lambda s: None,
                                    now_iso=NOW, dry_run=True)
            self.assertEqual((pathlib.Path(d) / "offers.json").read_bytes(), before)
            # 写一次，更新 last_stock_watch_iso
            self.sw.run_stock_watch(data_dir=d, post_json=post_ok, sleeper=lambda s: None, now_iso=NOW)
            before2 = (pathlib.Path(d) / "offers.json").read_bytes()
            res = self.sw.run_stock_watch(data_dir=d, post_json=lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not call")),
                                          sleeper=lambda s: None, now_iso="2026-12-25T21:30:00+08:00", if_stale_minutes=60)
            self.assertTrue(res.get("skipped"))
            self.assertEqual((pathlib.Path(d) / "offers.json").read_bytes(), before2)


if __name__ == "__main__":
    unittest.main()
