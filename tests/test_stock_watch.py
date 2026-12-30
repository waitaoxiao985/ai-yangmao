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


class TestLivePriceAndDirectTransport(unittest.TestCase):
    def setUp(self):
        import stock_watch
        self.sw = stock_watch

    def test_live_price_extracted_from_observations(self):
        e = self.sw.obs_16688_response({"code": 1, "data": {"price": "9.90", "stock_available_quantity": 5}})
        self.assertEqual(e.get("live_price"), 9.9)
        e_none = self.sw.obs_16688_response({"code": 1, "data": {"stock_available_quantity": 5}})
        self.assertIsNone(e_none.get("live_price"))

        w = self.sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 15, "real_price": 12.5}})
        self.assertEqual(w.get("live_price"), 12.5)  # 有折后 real_price 优先取实付价
        w0 = self.sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 0, "real_price": 0}})
        self.assertIsNone(w0.get("live_price"))

        m = self.sw.obs_melody_item({"stock": "充足", "user_price": "38.50"})
        self.assertEqual(m.get("live_price"), 38.5)

    def test_direct_first_post_falls_back_only_on_network_exception(self):
        calls = []
        def ok_direct(u, payload=None, referer=None, timeout=8):
            calls.append("direct")
            return {"code": 1}
        def fb(u, payload=None, referer=None, timeout=15):
            calls.append("fallback")
            return {"code": 1, "via": "proxy"}
        r1 = self.sw.direct_first_post_json("https://x/api", payload={"a": 1}, _direct=ok_direct, _fallback=fb)
        self.assertEqual(r1["code"], 1)
        self.assertEqual(calls, ["direct"])  # 直连成功绝不走代理

        calls.clear()
        def timeout_direct(u, payload=None, referer=None, timeout=8):
            calls.append("direct")
            raise TimeoutError("proxy/direct timeout")
        r2 = self.sw.direct_first_post_json("https://x/api", payload={"a": 1}, _direct=timeout_direct, _fallback=fb)
        self.assertEqual(r2["via"], "proxy")
        self.assertEqual(calls, ["direct", "fallback"])  # 直连异常才回退代理

    def test_price_prev_tracks_live_price_changes(self):
        o = base_offer("lp1", live_price=20.0)
        obs1 = {"kind": "listed", "text": "源站在售·未标库存数", "source": "t", "live_price": 18.0}
        n1, _ = self.sw.apply_observation(o, obs1, NOW, TODAY)
        self.assertEqual(n1["live_price"], 18.0)
        self.assertEqual(n1["price_prev"], 20.0)  # 记录变动前的源站价
        # 下轮价格没变：price_prev 保持 20 不被刷成 18
        n2, _ = self.sw.apply_observation(n1, obs1, NOW, TODAY)
        self.assertEqual(n2["price_prev"], 20.0)
        # 无价格数据的观察不会清空已有 live_price / price_prev
        n3, _ = self.sw.apply_observation(n2, {"kind": "listed", "text": "源站在售", "source": "t"}, NOW, TODAY)
        self.assertEqual(n3["live_price"], 18.0)
        self.assertEqual(n3["price_prev"], 20.0)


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
        offers = [
            base_offer("sh9", source="aiapiprice", source_url="https://www.16688.com.cn/shop/S888", price_cny=77),
            base_offer("ok9", source="jiayl", source_url="https://www.16688.com.cn/goods/G777"),
        ]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, [{"key": "aiapiprice", "url": "https://aiapiprice.com/channels", "adapter": "aiapiprice"},
                                   {"key": "jiayl", "url": "https://jiayl.cc/", "adapter": "jiayl"}])
            def post_shop_empty(url, payload=None, referer=None, timeout=15):
                if url.endswith("goods/list"):
                    return {"code": 1, "data": {"list": [{"goods_no": "OTHER", "name": "别的商品", "price": 5, "stock_available_quantity": 9}]}}
                return {"code": 1, "data": {"stock_available_quantity": 10, "stock_available_status": "high", "price": 5}}
            for r in range(3):
                self.sw.run_stock_watch(
                    data_dir=d, post_json=post_shop_empty,
                    sleeper=lambda s: None, now_iso=f"2026-12-25T2{r}:00:00+08:00")
            saved = {o["id"]: o for o in json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))}
            self.assertEqual(saved["sh9"]["status"], "active")
            self.assertFalse(saved["sh9"].get("unlisted", False))
            self.assertTrue(saved["sh9"]["stock_unverified"])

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

    def test_recent_events_logged_for_delist_restock_drop_and_new_low_stock(self):
        with tempfile.TemporaryDirectory() as d:
            offers = [
                base_offer("s_old", source="jiayl", source_url="https://www.16688.com.cn/goods/G001",
                           stock_kind="exact", stock_qty=3, title="老紧张"),
                base_offer("s_new", source="jiayl", source_url="https://www.16688.com.cn/goods/G002",
                           stock_kind="exact", stock_qty=20, title="新紧张"),
                base_offer("s_drop", source="jiayl", source_url="https://www.16688.com.cn/goods/G003",
                           live_price=20.0, title="降价品"),
                base_offer("s_gone", source="jiayl", source_url="https://www.16688.com.cn/goods/G004",
                           title="下架品"),
            ]
            run_inputs(d, offers, self.sources)
            meta_in = store.load_json(pathlib.Path(d) / "meta.json", {})
            meta_in["stock_watch_recent"] = [{"ts": "2026-12-25T18:00:00+08:00", "kind": "restocked", "title": "旧动态", "text": "历史"}]
            store.save_json(str(pathlib.Path(d) / "meta.json"), meta_in)

            seen_payloads = []
            def mock_post(url, payload=None, referer=None, timeout=15):
                seen_payloads.append(dict(payload or {}))
                gno = (payload or {}).get("goods_no")
                if gno == "G004":
                    return {"code": 0, "msg": "商品不存在", "data": None}
                if gno == "G001":
                    return {"code": 1, "data": {"price": 10, "stock_available_quantity": 3}}
                if gno == "G002":
                    return {"code": 1, "data": {"price": 10, "stock_available_quantity": 4}}
                if gno == "G003":
                    return {"code": 1, "data": {"price": 15, "stock_available_quantity": 50}}
                return {"code": 0, "msg": "unknown goods_no in mock: " + str(gno)}

            self.sw.run_stock_watch(data_dir=d, post_json=mock_post, get_json=lambda *a, **k: {"code": 200, "data": []},
                                    sleeper=lambda s: None, now_iso=NOW)
            meta_out = json.loads((pathlib.Path(d) / "meta.json").read_text(encoding="utf-8"))
            recent = meta_out.get("stock_watch_recent", [])
            round_recs = [r for r in recent if r["ts"] == NOW]
            self.assertEqual(len(round_recs), 3, f"老紧张不重复发低库存事件，只应有3条新事件: {seen_payloads} recent={recent}")
            kinds = [r["kind"] for r in round_recs]
            self.assertIn("delisted", kinds)
            self.assertIn("drop", kinds)
            self.assertIn("low_stock", kinds)
            low_titles = [r["title"] for r in round_recs if r["kind"] == "low_stock"]
            self.assertIn("新紧张", low_titles)
            self.assertNotIn("老紧张", low_titles)
            for r in recent:
                self.assertTrue({"ts", "kind", "title", "text"} <= set(r.keys()))
            self.assertEqual(recent[-1]["title"], "旧动态")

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


class TestAuditFixes(unittest.TestCase):
    def setUp(self):
        import stock_watch
        self.sw = stock_watch

    def test_16688_only_explicit_gone_signals_delist(self):
        sw = self.sw
        self.assertEqual(sw.obs_16688_response({"code": 500, "msg": "服务器繁忙", "data": None})["kind"], "unknown")
        self.assertEqual(sw.obs_16688_response({"code": 403, "msg": "操作过于频繁", "data": None})["kind"], "unknown")
        self.assertEqual(sw.obs_16688_response({"code": 0, "msg": "操作失败"})["kind"], "unknown")
        self.assertEqual(sw.obs_16688_response({"code": 0, "status_code": 404, "msg": "http 404"})["kind"], "out")
        self.assertEqual(sw.obs_16688_response({"code": 0, "msg": "商品不存在"})["kind"], "out")
        self.assertEqual(sw.obs_16688_response({"code": 0, "msg": "商品未上架，如有疑问请联系商家"})["kind"], "out")

    def test_shop_unmatched_in_real_run_never_revives_unlisted(self):
        offers = [
            base_offer("u_sh", source="aiapiprice", source_url="https://www.16688.com.cn/shop/S777",
                       status="archived", unlisted=True, stock_kind="out", stock_text="已下架",
                       delist_reason="商家接口确认商品不存在"),
            base_offer("g_live", source="jiayl", source_url="https://www.16688.com.cn/goods/G778"),
        ]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, [{"key": "aiapiprice", "url": "https://aiapiprice.com/channels", "adapter": "aiapiprice"}])
            def post_shop(url, payload=None, referer=None, timeout=15):
                if url.endswith("goods/list"):
                    return {"code": 1, "data": {"list": [{"goods_no": "OTHER1", "name": "Claude Pro", "price": 99, "stock_available_quantity": 5}]}}
                return {"code": 1, "data": {"stock_available_quantity": 6, "stock_available_status": "high", "price": 5}}
            self.sw.run_stock_watch(data_dir=d, post_json=post_shop, sleeper=lambda s: None, now_iso=NOW)
            saved = {o["id"]: o for o in json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))}
            self.assertEqual(saved["u_sh"]["status"], "archived")
            self.assertTrue(saved["u_sh"]["unlisted"])
            self.assertEqual(saved["u_sh"]["stock_kind"], "out")

    def test_wzyp_circuit_breaker_after_4_network_failures(self):
        offers = [base_offer(f"w{i}", source="aiapiprice", source_url=f"https://wzyp.cn/item/k{i}") for i in range(10)]
        offers.append(base_offer("g_ok", source="jiayl", source_url="https://www.16688.com.cn/goods/G900"))
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources_full())
            attempted_keys = set()
            def flaky_post(url, payload=None, referer=None, timeout=15):
                if "wzyp.cn" in url:
                    attempted_keys.add(payload["goods_key"])
                    raise TimeoutError("wzyp unreachable")
                return {"code": 1, "data": {"stock_available_quantity": 5, "stock_available_status": "high"}}
            res = self.sw.run_stock_watch(data_dir=d, post_json=flaky_post, sleeper=lambda s: None,
                                          now_iso=NOW, req_timeout=1, retries=1)
            self.assertEqual(len(attempted_keys), 4, "连续 4 个商品网络超时后应熔断剩余 wzyp 查询")
            saved = {o["id"]: o for o in json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))}
            for i in range(10):
                self.assertEqual(saved[f"w{i}"]["status"], "active")
                self.assertTrue(saved[f"w{i}"]["stock_unverified"])
            self.assertEqual(saved["g_ok"]["stock_kind"], "exact")
            self.assertEqual(res["answered"], 1)

    def sources_full(self):
        return [{"key": "aiapiprice", "url": "https://aiapiprice.com/channels", "adapter": "aiapiprice"},
                {"key": "jiayl", "url": "https://jiayl.cc/", "adapter": "jiayl"}]

    def test_wzyp_mismatch_detection_and_apply_lifecycle(self):
        sw = self.sw
        # 实链卖源码/协议机而卡片是订阅价 -> mismatch
        m1 = sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 11.5, "name": "Go支付协议机-打野-注册-登录", "description": "只有 zip 文件"}},
                                  offer=base_offer("m1", title="ChatGPT Go ｜ 官方轻量订阅"))
        self.assertEqual(m1["kind"], "mismatch")
        m2 = sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 19.9, "name": "自动化开通 GP替付费订阅工具链的源码 + 说明文档"}},
                                  offer=base_offer("m2", title="ChatGPT Plus ｜ 拼车车位"))
        self.assertEqual(m2["kind"], "mismatch")
        # 倍率冲突：卡片 10X vs 实链 20x
        m3 = sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 480, "name": "Gpro20x拼车四人车"}},
                                  offer=base_offer("m3", title="ChatGPT Pro 10X 官方代充（200刀档）"))
        self.assertEqual(m3["kind"], "mismatch")
        # 正常商品不误判
        ok = sw.obs_wzyp_response({"code": 1, "data": {"status": 1, "price": 10, "name": "ChatGPT 普通账号卡密"}},
                                  offer=base_offer("ok", title="ChatGPT 基础普通号"))
        self.assertEqual(ok["kind"], "listed")

        # mismatch 移出主列表并写明真实商品名；下轮恢复正常则自动复活
        o = base_offer("mm1", title="ChatGPT Go ｜ 官方轻量订阅")
        n1, ev1 = sw.apply_observation(o, m1, NOW, TODAY)
        self.assertEqual(ev1, "delisted")
        self.assertEqual(n1["status"], "archived")
        self.assertTrue(n1["unlisted"])
        self.assertIn("协议机", n1["delist_reason"])
        # 店铺弱信号未匹配绝不能复活它
        n_hold, ev_hold = sw.apply_observation(n1, {"kind": "unknown", "reason": "店铺未匹配"}, NOW, TODAY)
        self.assertEqual(n_hold["status"], "archived")
        self.assertTrue(n_hold["unlisted"])
        # 后续商品接口确认正常在架（非源码/非冲突）→ 复活
        n2, ev2 = sw.apply_observation(n1, ok, NOW, TODAY)
        self.assertEqual(ev2, "revived")
        self.assertEqual(n2["status"], "active")
        self.assertFalse(n2["unlisted"])

    def test_merge_on_save_preserves_concurrent_price_and_new_offers(self):
        with tempfile.TemporaryDirectory() as d:
            a = base_offer(store.offer_id("jiayl", "https://www.16688.com.cn/goods/G801", "商品A"),
                           title="商品A", source="jiayl", source_url="https://www.16688.com.cn/goods/G801", price_cny=10.0)
            run_inputs(d, [a], [{"key": "jiayl", "url": "https://jiayl.cc/", "adapter": "jiayl"}])
            injected = {"done": False}
            def concurrent_post(url, payload=None, referer=None, timeout=15):
                if not injected["done"]:
                    injected["done"] = True
                    # 模拟巡检途中每日采集完成：改了 A 的价格、新增了 C，并更新了 last_collect_iso
                    disk = json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))
                    disk[0]["price_cny"] = 12.5
                    c_new = base_offer("c_new", title="并发新增商品")
                    disk.append(c_new)
                    store.save_json(str(pathlib.Path(d) / "offers.json"), disk)
                    m = json.loads((pathlib.Path(d) / "meta.json").read_text(encoding="utf-8"))
                    m["last_collect_iso"] = "2026-12-25T23:59:00+08:00"
                    store.save_json(str(pathlib.Path(d) / "meta.json"), m)
                return {"code": 1, "data": {"price": 10, "stock_available_quantity": 42}}
            self.sw.run_stock_watch(data_dir=d, post_json=concurrent_post, sleeper=lambda s: None, now_iso=NOW)
            disk_after = json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))
            by_title = {o["title"]: o for o in disk_after}
            self.assertIn("并发新增商品", by_title)               # 新增商品不被旧快照覆盖掉
            self.assertEqual(by_title["商品A"]["price_cny"], 12.5)  # 并发新价格不被回滚
            self.assertEqual(by_title["商品A"]["stock_kind"], "exact")  # 巡检库存结果正常合并
            self.assertEqual(by_title["商品A"]["stock_qty"], 42)
            m_after = json.loads((pathlib.Path(d) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(m_after["last_collect_iso"], "2026-12-25T23:59:00+08:00")

    def test_store_stale_uses_stock_checked_and_defensive_keep(self):
        o = base_offer(store.offer_id("s", "https://example.com/x", "T"), id=store.offer_id("s", "https://example.com/x", "T"),
                       title="T", source="s", source_url="https://example.com/x", last_seen="2026-12-20",
                       status="active", stock_kind="exact", stock_qty=50, stock_checked_at="2026-12-25T20:00:00+08:00")
        merged, _ = store.upsert_offers([o], [], TODAY)
        self.assertEqual(merged[0]["status"], "active")  # 今天刚核验到库存，不能因 last_seen 旧就判 stale
        # 缺 first_seen 键的老数据不抛 KeyError
        o2 = dict(o); o2.pop("first_seen", None)
        inc = {k: v for k, v in o2.items() if k != "id"}
        merged2, _ = store.upsert_offers([o2], [inc], TODAY)  # 不应抛异常

    def test_guess_type_car_pool_and_google_ai_line_and_infer_duration(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        import adapters
        self.assertEqual(adapters.guess_type("ChatGPT Plus 拼车车位 代充"), "shared_account")
        self.assertEqual(adapters.guess_type("Gemini Ultra 20x 家庭组拼车"), "shared_account")
        self.assertEqual(store.RISK_BY_TYPE["shared_account"], "high")
        self.assertEqual(adapters.guess_line("Google AI Ultra 5x 代充"), "gemini")
        self.assertEqual(store.infer_duration("XYAI ChatGPT Pro 天卡"), "天卡")
        self.assertEqual(store.infer_duration("普通号", "质保最低 ... · 月卡 · 详情"), "月卡")
        self.assertEqual(store.infer_duration("季度订阅 季卡"), "季卡")
        self.assertEqual(store.infer_duration("无时间词商品", ""), "")

        # stock_watch 回填 unknown 时长
        o = base_offer("dur1", title="Claude Pro 月卡 成品", duration="unknown")
        n, _ = self.sw.apply_observation(o, {"kind": "listed", "text": "源站在售·未标库存数", "source": "t"}, NOW, TODAY)
        self.assertEqual(n["duration"], "月卡")

        # 存量拼车/车位商品类型纠偏为合租高风险
        o_car = base_offer("car1", title="ChatGPT Plus ｜ 拼车车位", deal_type="recharge", risk="medium")
        nc, _ = self.sw.apply_observation(o_car, {"kind": "listed", "text": "源站在售·未标库存数", "source": "t"}, NOW, TODAY)
        self.assertEqual(nc["deal_type"], "shared_account")
        self.assertEqual(nc["risk"], "high")


class Test16688Retry(unittest.TestCase):
    """16688 偶发 522：详情与店铺列表要重试多次、间隔拉长，预算闸防饿死其他源。"""

    def setUp(self):
        import stock_watch
        self.sw = stock_watch
        self.sources = [{"key": "aiapiprice", "url": "https://aiapiprice.com/channels", "adapter": "aiapiprice"},
                        {"key": "jiayl", "url": "https://jiayl.cc/", "adapter": "jiayl"}]

    def test_detail_retries_on_522_then_succeeds(self):
        offers = [base_offer("g1", source="jiayl", source_url="https://www.16688.com.cn/goods/G1")]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            calls, sleeps = [], []

            def flaky(url, payload=None, referer=None, timeout=15):
                calls.append(url)
                if len(calls) <= 2:
                    raise TimeoutError("cloudflare 522")
                return {"code": 1, "data": {"stock_available_quantity": 7,
                                            "stock_available_status": "high", "price": 5}}

            res = self.sw.run_stock_watch(data_dir=d, post_json=flaky,
                                          sleeper=sleeps.append, now_iso=NOW)
            self.assertEqual(len(calls), 3)
            self.assertEqual(res["answered"], 1)
            self.assertIn(3.0, sleeps)   # 第一次重试间隔拉长到 3s
            self.assertIn(6.0, sleeps)   # 第二次 6s
            saved = json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["stock_qty"], 7)

    def test_detail_retries_on_5xx_json_code(self):
        offers = [base_offer("g1", source="jiayl", source_url="https://www.16688.com.cn/goods/G1")]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            calls = []

            def flaky(url, payload=None, referer=None, timeout=15):
                calls.append(url)
                if len(calls) == 1:
                    return {"code": 522, "msg": "origin timeout"}
                return {"code": 1, "data": {"stock_available_quantity": 3,
                                            "stock_available_status": "high"}}

            res = self.sw.run_stock_watch(data_dir=d, post_json=flaky,
                                          sleeper=lambda s: None, now_iso=NOW)
            self.assertEqual(len(calls), 2)
            self.assertEqual(res["answered"], 1)

    def test_shop_list_retries_then_matches(self):
        offers = [base_offer("sh1", source="aiapiprice",
                             source_url="https://www.16688.com.cn/shop/S1",
                             title="GPT Plus 独享月卡", price_cny=99)]
        with tempfile.TemporaryDirectory() as d:
            run_inputs(d, offers, self.sources)
            calls = []

            def flaky(url, payload=None, referer=None, timeout=15):
                calls.append(url)
                if len(calls) <= 2:
                    raise TimeoutError("cloudflare 522")
                return {"code": 1, "data": {"list": [
                    {"goods_no": "G9", "name": "GPT Plus 独享月卡", "price": 99,
                     "stock_available_quantity": 5, "stock_available_status": "high"}]}}

            res = self.sw.run_stock_watch(data_dir=d, post_json=flaky,
                                          sleeper=lambda s: None, now_iso=NOW)
            self.assertEqual(res["answered"], 1)
            saved = json.loads((pathlib.Path(d) / "offers.json").read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["stock_qty"], 5)

    def test_retry_deadline_stops_retrying(self):
        calls = []

        def always_fail(url, payload=None, referer=None, timeout=15):
            calls.append(url)
            raise TimeoutError("522")

        with self.assertRaises(TimeoutError):
            self.sw._post_16688_with_retry(always_fail, "https://www.16688.com.cn/shopApi/goods/detail",
                                           lambda s: None, {"goods_no": "G1"}, "ref", 8,
                                           retries=3, retry_deadline_ok=lambda: False)
        self.assertEqual(len(calls), 1)  # 预算闸关着时只试一次，不饿死其他源


if __name__ == "__main__":
    unittest.main()
