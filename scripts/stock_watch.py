"""库存与在架巡检器（默认由 GitHub Actions 每 2 小时触发一次，也可本机手动/定时运行）。

原则（与 RUNBOOK / stockcheck 铁律一致）：
- 只把「源站明确答复的缺货/下架/商品不存在/404」判为下架（移入归档 unlisted=True）。
- 网络超时、风控 403、5xx、非 JSON、列表拉取失败一律视为「本轮未核实」(unknown)：
  保留商品原有 status、库存结果与上次成功核验时间 stock_checked_at，绝不误删。
- 源站列表匹配类弱信号未命中（miss）需连续 2 轮未命中才确认下架，首轮只标记待复核。
- 全局安全闸：一轮下来若没有任何一个商品得到源站明确答复（answered == 0），
  判定运行环境网络故障，直接抛错且不写任何数据文件。
"""
import argparse
import collections
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from difflib import SequenceMatcher
from urllib.parse import urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import store
import stockcheck
import collect

CN_TZ = store.CN_TZ
UA = collect.UA
MELODY_OUT_TEXT = ("已售罄", "缺货", "售罄")

LIST_SOURCE_KEYS = ("xychai", "mygpt_plans", "mygpt_gemini", "gpthubs_mirror", "gpthubs_recharge")

M_16688_GOODS = re.compile(r"^/goods/([A-Za-z0-9]+)")
M_16688_SHOP = re.compile(r"^/shop/([A-Za-z0-9]+)")
M_MELODY = re.compile(r"^/item/(\d+)")
M_WZYP_ITEM = re.compile(r"^/item/([A-Za-z0-9_-]+)")
OUT_MSG_RE = re.compile(r"不存在|未上架|已下架|下架|删除|售罄|缺货|停售|已售完|库存不足")


def now_iso_cn():
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def _obs(kind, text="", qty=None, reason="", source="", extra=None):
    return {"kind": kind, "text": text, "qty": qty, "reason": reason,
            "source": source, "extra": extra or {}}


def melody_stock_label(stock_raw):
    s = str(stock_raw or "").strip()
    table = {"充足": "库存充足", "非常多": "库存非常多", "一般": "库存一般", "即将售罄": "即将售罄"}
    if s in table:
        return table[s]
    return f"源站库存：{s}" if s else "源站在售（库存文字未标）"


def obs_melody_item(it):
    source = "商家库存接口（库存等级）"
    if it is None:
        return _obs("out", "已下架", reason="商家目录中已不存在该商品", source=source)
    stock = str(it.get("stock") or "").strip()
    if it.get("stock_state") == 0 or stock in MELODY_OUT_TEXT:
        return _obs("out", "已售罄", reason="商家接口标记库存售罄", source=source)
    if it.get("status") == 0 or it.get("hide") == 1:
        return _obs("out", "已下架", reason="商家接口标记下架或隐藏", source=source)
    return _obs("level", melody_stock_label(stock), reason="ok", source=source)


def obs_16688_data(d, source_label="16688 商品接口"):
    """d 为商品 data 字典（已确认 code==1 且非空）。"""
    if not isinstance(d, dict) or not d:
        return _obs("out", "已下架", reason="商家接口确认商品不存在", source=source_label)
    st = str(d.get("stock_available_status") or "")
    qty = d.get("stock_available_quantity")
    qty_is_num = isinstance(qty, (int, float)) and not isinstance(qty, bool)
    if st == "out" or (qty_is_num and qty == 0):
        return _obs("out", "已售罄", reason="商家接口确认库存售罄", source=source_label)
    if qty_is_num and qty > 0:
        return _obs("exact", f"库存 {int(qty)} 件", qty=int(qty), reason="ok", source=source_label)
    if d.get("delivery_method") in (2, 3):
        return _obs("level", "现货可下单（人工发货）", reason="ok", source=source_label)
    return _obs("level", "商家现货可下单", reason="ok", source=source_label)


def obs_16688_response(j, source_label="16688 商品接口"):
    if j is None or not isinstance(j, dict):
        return _obs("unknown", reason="非 JSON 响应", source=source_label)
    d = j.get("data")
    if j.get("code") != 1 or not isinstance(d, dict) or not d:
        return _obs("out", "已下架", reason="商家接口返回商品不存在/已删除", source=source_label)
    return obs_16688_data(d, source_label)


def obs_wzyp_response(j):
    source = "wzyp 商品接口"
    if j is None or not isinstance(j, dict):
        return _obs("unknown", reason="非 JSON 或请求失败", source=source)
    if j.get("code") == 1 and isinstance(j.get("data"), dict) and j["data"]:
        st = j["data"].get("status")
        if st == 1:
            return _obs("listed", "源站在售·未标库存数", reason="ok", source=source + " status=1")
        return _obs("out", "已下架", reason="源站商品接口 status 非在售", source=source)
    if j.get("code") == 0:
        msg = str(j.get("msg") or "")
        if OUT_MSG_RE.search(msg):
            return _obs("out", "已下架", reason=f"源站接口：{msg}", source=source)
    return _obs("unknown", reason=f"接口返回未确认 code={j.get('code')}", source=source)


def _tokens(s):
    s = (s or "").lower()
    return re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", s)


def title_similarity(a, b):
    a_s, b_s = (a or "").strip().lower(), (b or "").strip().lower()
    if not a_s or not b_s:
        return 0.0
    seq = SequenceMatcher(None, a_s, b_s).ratio()
    ta, tb = set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2}", a_s)), set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2}", b_s))
    jac = len(ta & tb) / len(ta | tb) if (ta or tb) else 0.0
    return 0.5 * seq + 0.5 * jac


def detect_goods_brands(goods_name):
    """从商家商品名提取明确提到的 AI 品牌（兼容防搜标点如 G。rok）。认不出品牌返回空集。"""
    s = re.sub(r"(?<=[A-Za-z])[^A-Za-z0-9\u4e00-\u9fff]+(?=[A-Za-z])", "", goods_name or "").lower()
    brands = set()
    if "grok" in s:
        brands.add("grok")
    if "chatgpt" in s or "openai" in s or "gpt" in s or "codex" in s:
        brands.add("chatgpt")
    if "claude" in s or "克劳德" in s:
        brands.add("claude")
    if "gemini" in s:
        brands.add("gemini")
    if "cursor" in s:
        brands.add("cursor")
    if "antigravity" in s or "反重力" in s:
        brands.add("antigravity")
    if "midjourney" in s:
        brands.add("midjourney")
    return brands


def goods_line_compatible(offer_line, goods_name):
    if not offer_line or offer_line == "other":
        return True
    brands = detect_goods_brands(goods_name)
    if not brands:
        return True
    return offer_line in brands


def match_shop_goods(offer, goods_list):
    """保守匹配店铺内商品：先过品牌防串货，再按「同店同价（±0.01）」候选匹配；同价多个时标题相似度须显著领先。"""
    items = [g for g in (goods_list or [])
             if isinstance(g, dict) and g.get("goods_no")
             and goods_line_compatible(offer.get("line"), g.get("name", ""))]
    try:
        target_p = float(offer.get("price_cny"))
    except (TypeError, ValueError):
        return None
    same_price = []
    for g in items:
        try:
            gp = float(g.get("price"))
        except (TypeError, ValueError):
            continue
        if abs(gp - target_p) < 0.01:
            same_price.append(g)
    if len(same_price) == 1:
        return same_price[0]
    if not same_price:
        return None  # 不跨价乱猜
    scored = sorted(((title_similarity(offer.get("title"), g.get("name")), g) for g in same_price),
                    key=lambda x: x[0], reverse=True)
    best_s, best_g = scored[0]
    second_s = scored[1][0]
    if best_s >= 0.25 and (best_s - second_s) >= 0.1:
        return best_g
    return None


def apply_observation(offer, obs, now_iso, today):
    o = dict(offer)
    kind = obs.get("kind")
    was_archived = o.get("status") == "archived"

    if kind in ("exact", "level", "listed"):
        revive = bool(o.get("unlisted")) or was_archived
        o["status"] = "active"
        if revive:
            o["last_seen"] = today
            o["unlisted"] = False
            o.pop("delist_reason", None)
        o.pop("delist_reason", None)
        o["stock_kind"] = kind
        o["stock_qty"] = int(obs["qty"]) if kind == "exact" and obs.get("qty") is not None else None
        o["stock_text"] = obs.get("text") or "源站在售"
        o["stock_source"] = obs.get("source") or ""
        o["stock_checked_at"] = now_iso
        o["stock_attempt_at"] = now_iso
        o["stock_unverified"] = False
        o["delist_pending"] = False
        o["delist_misses"] = 0
        extra = obs.get("extra") or {}
        for k, v in extra.items():
            o[k] = v
        # id 是已看记录关联键，任何链接升级都绝不改变原 id
        o["id"] = offer["id"]
        return o, ("revived" if revive else "ok")

    if kind == "out" or kind == "miss":
        if kind == "miss":
            misses = int(o.get("delist_misses") or 0) + 1
            o["delist_misses"] = misses
            if misses < 2:
                o["delist_pending"] = True
                o["stock_unverified"] = True
                o["stock_attempt_at"] = now_iso
                return o, "miss_pending"
        # 确认下架 / 缺货
        o["status"] = "archived"
        o["unlisted"] = True
        o["stock_kind"] = "out"
        o["stock_qty"] = None
        o["stock_text"] = obs.get("text") or "已下架"
        o["stock_source"] = obs.get("source") or ""
        o["stock_checked_at"] = now_iso
        o["stock_attempt_at"] = now_iso
        o["stock_unverified"] = False
        o["delist_reason"] = obs.get("reason") or obs.get("text") or "确认下架"
        o["delist_pending"] = False
        o["delist_misses"] = 0
        return o, ("still_out" if was_archived else "delisted")

    # unknown：保留原有 status、stock_kind/qty/text/checked_at，仅记录本次尝试时间
    o["stock_attempt_at"] = now_iso
    o["stock_unverified"] = True
    return o, "unknown"


def _web_get_default(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return None, ""


def _fetch_shop_all_pages(origin, shop_no, post_json, sleeper, referer_url, req_timeout=8, retries=1):
    items, seen_pages = [], []
    api = f"{origin}/shopApi/goods/list"
    for page in (1, 2, 3):
        j = stockcheck._call_with_retry(
            post_json, api, sleeper, retries=retries,
            payload={"shop_no": shop_no, "page": page, "limit": 100},
            referer=referer_url, timeout=req_timeout)
        if not isinstance(j, dict) or j.get("code") != 1 or not isinstance(j.get("data"), dict):
            raise ValueError(f"shop list bad response code={getattr(j, 'get', lambda k: None)('code')}")
        page_items = j["data"].get("list") or []
        if not isinstance(page_items, list) or not page_items:
            break
        signature = tuple(sorted(str(g.get("goods_no")) for g in page_items if isinstance(g, dict)))
        if signature in seen_pages:
            break  # 翻页到头（返回了与前一页完全相同的商品）
        seen_pages.append(signature)
        items.extend(page_items)
        # 若明确给了总数且已拉够则提前停
        total = j["data"].get("total") or j["data"].get("count")
        if isinstance(total, int) and len(items) >= total:
            break
    return items


def _default_list_runner(src, sleeper):
    res = collect.run_source(src, fetcher=collect.fetch, sleeper=sleeper)
    return {"error": res.get("error"), "offers": res.get("offers") or []}


def run_stock_watch(data_dir="data", post_json=stockcheck.default_post_json,
                    get_json=stockcheck.default_get_json, list_runner=None, web_get=None,
                    sleeper=time.sleep, now_iso=None, if_stale_minutes=None, dry_run=False,
                    clock=time.monotonic, budget_seconds=600.0, req_timeout=8, retries=1):
    data_dir = pathlib.Path(data_dir)
    now_iso = now_iso or now_iso_cn()
    today = now_iso[:10]

    offers = store.load_json(data_dir / "offers.json", []) or []
    sources_raw = store.load_json(data_dir / "sources.json", {"sources": []}) or {}
    sources = sources_raw.get("sources", []) if isinstance(sources_raw, dict) else []
    sources_by_key = {s.get("key"): s for s in sources if isinstance(s, dict)}
    meta = store.load_json(data_dir / "meta.json", {}) or {}

    if if_stale_minutes is not None:
        last_s = meta.get("last_stock_watch_iso") or ""
        try:
            last_dt = datetime.fromisoformat(last_s)
            cur_dt = datetime.fromisoformat(now_iso)
            age_min = (cur_dt - last_dt).total_seconds() / 60.0
            if age_min < if_stale_minutes:
                return {"skipped": True, "reason": f"last check {age_min:.0f} min ago < {if_stale_minutes} min"}
        except Exception:
            pass  # 无法解析上次时间则照常执行

    targets = [o for o in offers if o.get("status") != "archived" or o.get("unlisted")]
    if not targets:
        return {"skipped": True, "reason": "no active or unlisted targets"}

    t0 = clock()
    observations = {}
    per_route = collections.defaultdict(lambda: collections.Counter())
    budget_state = {"cutoff": False}

    def budget_ok():
        return (clock() - t0) < budget_seconds

    def over_budget_obs():
        budget_state["cutoff"] = True
        return _obs("unknown", reason="本轮时间预算用尽，未发起新查询，保留上次结果", source="预算保护")

    def assign(o, obs):
        oid = o["id"]
        observations[oid] = obs
        per_route[obs.get("source", "other") or "other"][obs["kind"]] += 1

    # 1) 分桶
    b_detail = []     # 16688 商品详情（含 jiayl 直链与已定位 merchant_goods_no）
    b_melody = []     # ai_melody 目录核验
    b_wzyp = []       # wzyp 商品接口
    b_shops = collections.defaultdict(list)  # 16688 店铺列表 -> 待匹配
    b_lists = collections.defaultdict(list)  # 列表型来源 source key
    b_web = []        # 其他普通外链

    for o in targets:
        src = o.get("source", "")
        url = o.get("source_url") or ""
        p = urlsplit(url)
        host = (p.netloc or "").lower()
        path = p.path or ""
        m_g = M_16688_GOODS.match(path)
        if o.get("merchant_goods_no") or (("16688" in host) and m_g):
            gno = str(o.get("merchant_goods_no")) if o.get("merchant_goods_no") else m_g.group(1)
            origin = f"{p.scheme or 'https'}://{p.netloc or 'www.16688.com.cn'}"
            b_detail.append((o, origin, gno, url or f"{origin}/goods/{gno}"))
            continue
        if src == "ai_melody" or "ai-melody" in host:
            m_m = M_MELODY.match(path)
            if m_m:
                b_melody.append((o, m_m.group(1), f"{p.scheme or 'https'}://{p.netloc or 'ai-melody.shop'}"))
            else:
                assign(o, _obs("unknown", reason="melody 商品 URL 非标准 /item/<id>", source="ai_melody 接口"))
            continue
        if host.endswith("wzyp.cn"):
            m_w = M_WZYP_ITEM.match(path)
            if m_w:
                b_wzyp.append((o, m_w.group(1), url))
            else:
                assign(o, _obs("unknown", reason="wzyp 商品 URL 非标准 /item/<key>", source="wzyp 商品接口"))
            continue
        if "16688" in host and M_16688_SHOP.match(path):
            shop_no = M_16688_SHOP.match(path).group(1)
            origin = f"{p.scheme or 'https'}://{p.netloc}"
            b_shops[(origin, shop_no, url)].append(o)
            continue
        if src in LIST_SOURCE_KEYS and src in sources_by_key:
            b_lists[src].append(o)
            continue
        b_web.append(o)

    # 2) 16688 商品详情核验
    for o, origin, gno, ref in b_detail:
        if not budget_ok():
            assign(o, over_budget_obs())
            continue
        api = f"{origin}/shopApi/goods/detail"
        try:
            j = stockcheck._call_with_retry(post_json, api, sleeper, retries=retries, payload={"goods_no": gno},
                                            referer=ref, timeout=req_timeout)
            obs = obs_16688_response(j)
        except Exception as e:
            obs = _obs("unknown", reason=f"请求异常 {type(e).__name__}", source="16688 商品接口")
        assign(o, obs)

    # 3) ai_melody 目录缓存（一轮最多 1 次请求/源站）
    if b_melody:
        origin = b_melody[0][2]
        cat = None
        if budget_ok():
            try:
                api = f"{origin}/user/api/index/commodity?categoryId=0"
                j = stockcheck._call_with_retry(get_json, api, sleeper, retries=retries, referer=origin + "/", timeout=req_timeout)
                if isinstance(j, dict) and j.get("code") == 200 and isinstance(j.get("data"), list):
                    cat = {str(x.get("id")): x for x in j["data"] if isinstance(x, dict) and x.get("id") is not None}
            except Exception:
                cat = None
        for o, iid, _ in b_melody:
            if cat is None:
                if not budget_ok():
                    assign(o, over_budget_obs())
                else:
                    assign(o, _obs("unknown", reason="商家目录接口未成功响应", source="ai_melody 接口"))
            else:
                assign(o, obs_melody_item(cat.get(iid)))

    # 4) wzyp 商品接口核验
    for o, key, ref in b_wzyp:
        if not budget_ok():
            assign(o, over_budget_obs())
            continue
        api = "https://wzyp.cn/shopApi/Shop/goodsInfo"
        try:
            j = stockcheck._call_with_retry(post_json, api, sleeper, retries=retries, payload={"goods_key": key},
                                            referer=ref, timeout=req_timeout)
            obs = obs_wzyp_response(j)
        except Exception as e:
            obs = _obs("unknown", reason=f"请求异常 {type(e).__name__}", source="wzyp 商品接口")
        assign(o, obs)

    # 5) 16688 店铺列表匹配（升级直达商品链接 + 精确件数）
    for (origin, shop_no, shop_url), group in b_shops.items():
        shop_items = None
        if budget_ok():
            try:
                shop_items = _fetch_shop_all_pages(origin, shop_no, post_json, sleeper, shop_url, req_timeout, retries)
            except Exception:
                shop_items = None
        for o in group:
            if shop_items is None:
                if not budget_ok():
                    assign(o, over_budget_obs())
                else:
                    assign(o, _obs("unknown", reason="店铺商品列表接口未成功响应", source="16688 店铺接口"))
                continue
            matched = match_shop_goods(o, shop_items)
            if matched is None:
                # 跨店聚合链接的店铺内匹配属「未能定位同款」弱信号：只如实标注待核，绝不因此下架商品
                assign(o, _obs("listed", "源站收录在榜·库存待核",
                               reason=f"店铺（{shop_no}）内未能唯一匹配同价同品牌商品，保留展示待核",
                               source="16688 店铺接口（待核）"))
            else:
                base_obs = obs_16688_data(matched, source_label="16688 店铺商品接口")
                gno = str(matched["goods_no"])
                direct_url = f"{origin}/goods/{gno}"
                base_obs["extra"] = {"merchant_goods_no": gno, "source_url": direct_url}
                assign(o, base_obs)

    # 6) 列表型来源重抓列表比对在架
    for skey, group in b_lists.items():
        if not budget_ok():
            for o in group:
                assign(o, over_budget_obs())
            continue
        src = sources_by_key[skey]
        try:
            lr = (list_runner or _default_list_runner)(src, sleeper)
        except Exception as e:
            lr = {"error": f"{type(e).__name__}: {e}", "offers": []}
        incoming = (lr or {}).get("offers") or []
        if (lr or {}).get("error") or not incoming:
            for o in group:
                assign(o, _obs("unknown", reason=f"源站列表拉取失败（{ (lr or {}).get('error') or 'empty' }）",
                               source=f"{skey} 列表"))
            continue
        by_id = {}
        by_title = {}
        for inc in incoming:
            iid = store.offer_id(inc.get("source", skey), inc.get("source_url", ""), inc.get("title", ""))
            by_id[iid] = inc
            by_title[inc.get("title", "")] = inc
        for o in group:
            inc = by_id.get(o["id"]) or by_title.get(o.get("title", ""))
            if inc is None:
                assign(o, _obs("miss", reason="源站列表本轮未收录该商品", source=f"{skey} 列表"))
            elif skey == "gpthubs_mirror":
                m_num = re.search(r"库存\s*(\d+)", str(inc.get("notes") or ""))
                if m_num:
                    qn = int(m_num.group(1))
                    if qn > 0:
                        assign(o, _obs("exact", f"库存 {qn} 件", qty=qn, reason="ok", source="源站库存数字"))
                    else:
                        assign(o, _obs("out", "已售罄", reason="源站镜像卡库存为 0", source="源站库存数字"))
                else:
                    assign(o, _obs("listed", "源站在售·未标库存数", reason="ok", source=f"{skey} 列表在架"))
            else:
                assign(o, _obs("listed", "源站在售·未标库存数", reason="ok", source=f"{skey} 列表在架"))

    # 7) 普通外链可达性核验
    getter = web_get or (lambda u: _web_get_default(u, timeout=req_timeout))
    for o in b_web:
        if not budget_ok():
            assign(o, over_budget_obs())
            continue
        try:
            code, _body = getter(o.get("source_url") or "")
        except Exception:
            code = None
        if code in (404, 410):
            assign(o, _obs("out", "已下架", reason=f"源站链接返回 HTTP {code} 失效", source="外链可达性"))
        elif isinstance(code, int) and 200 <= code < 400:
            assign(o, _obs("listed", "源站可达·未标库存数", reason="ok", source="外链可达性"))
        else:
            assign(o, _obs("unknown", reason=f"外链未核实（状态 {code}）", source="外链可达性"))

    answered = sum(1 for obs in observations.values() if obs.get("kind") != "unknown")
    unknown = sum(1 for obs in observations.values() if obs.get("kind") == "unknown")
    if answered == 0:
        raise RuntimeError(f"stock watch aborted: 0 answered observations out of {len(targets)} targets; data untouched")

    # 8) 应用到 offers（按 id 定位，原位置替换；非 targets 原样保留）
    updated = []
    events = collections.Counter()
    by_id_orig = {o["id"]: o for o in targets}
    for orig in offers:
        oid = orig["id"]
        if oid in by_id_orig and oid in observations:
            new_o, ev = apply_observation(by_id_orig[oid], observations[oid], now_iso, today)
            events[ev] += 1
            updated.append(new_o)
        else:
            updated.append(orig)

    by_kind = collections.Counter(o.get("stock_kind") or "unverified" for o in updated if o.get("status") != "archived")
    summary = {
        "checked_at": now_iso,
        "total_offers": len(updated),
        "targets": len(targets),
        "answered": answered,
        "unknown": unknown,
        "active_by_stock_kind": dict(by_kind),
        "events": dict(events),
        "per_source_route": {k: dict(v) for k, v in per_route.items()},
        "duration_seconds": round(clock() - t0, 1),
        "budget_cutoff": bool(budget_state["cutoff"]),
        "dry_run": bool(dry_run),
    }

    if not dry_run:
        meta["last_stock_watch_iso"] = now_iso
        meta["stock_watch_summary"] = summary
        store.save_json(str(data_dir / "offers.json"), updated)
        store.save_json(str(data_dir / "meta.json"), meta)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="库存与在架巡检（纯标准库 + lxml 复用 collect）")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--dry-run", action="store_true", help="只跑核验并打印汇总 JSON，不写磁盘")
    ap.add_argument("--if-stale-minutes", type=float, default=None,
                    help="看门狗模式：距上次巡检不足指定分钟则直接跳过（用于本机主跑+云端兜底）")
    a = ap.parse_args(argv)
    res = run_stock_watch(data_dir=a.data_dir, dry_run=a.dry_run, if_stale_minutes=a.if_stale_minutes)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
