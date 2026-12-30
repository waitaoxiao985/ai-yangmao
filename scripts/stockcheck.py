"""商家端货源实时核验（纯标准库 urllib，供采集流程调用）。

背景（2026-12-25 全量审计 185 条 jiayl 报价发现）：
  - 比价站 /go/<id> 缓存的跳转目标可能是已被商家删除的商品（16688 返回「商品不存在」），
    即使比价站仍显示「参与排名 / X 小时前核验」；
  - 商家平台库存以商家公开接口为准：
      * 16688（卡网）：POST <origin>/shopApi/goods/detail {"goods_no": ...}
        判定与前端 GoodsPurchasePanel 一致：code == 1 且 data 非空且
        stock_available_status != "out" 且 stock_available_quantity != 0。
      * guitai.cc：GET <origin>/api/v1/public/products/<slug>
        判定：status_code == 0 且 data 非空、is_sold_out 不为 True、stock_status 非售罄、is_active 非 False。

返回约定（verify_offer_stock）：
  in_stock = True   已在商家端确认存在且有货（附 merchant_url / price / stock_note）
  in_stock = False  确认无货源（商品不存在/已下架/缺货售罄/链接不跳转/未支持的商家域名——宁缺毋滥）
  in_stock = None   网络超时、SSL 中断、限流 429、5xx 或返回非 JSON（如 CF 挑战页），属于「未能核实」，
                    不应当作确认无货清空全站；由 collect 在全部候选均未核实时保留旧数据并记 error。
"""
import json
import re
import socket
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 各主机最小请求间隔（秒）：对商家与比价站限速，避免高频连接触发风控/断连。
HOST_MIN_INTERVAL = {"jiayl.cc": 1.0, "16688.com.cn": 1.0, "guitai.cc": 2.5}
_LAST_HIT = {}

M_16688 = re.compile(r"^/goods/([A-Za-z0-9]+)")
M_GUITAI = re.compile(r"^/products/([A-Za-z0-9_-]+)")
M_MELODY_ITEM = re.compile(r"^/item/(\d+)")
MELODY_OUT_STOCK_TEXT = ("已售罄", "缺货", "售罄")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirect)


def default_open_no_redirect(url, timeout=15):
    """请求 url 但不跟随跳转，返回 (status_code, Location 或 None)。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=timeout) as r:
            return r.status, r.headers.get("Location")
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return e.code, e.headers.get("Location")
        if e.code == 404:
            return 404, None
        raise


def default_post_json(url, payload, referer=None, timeout=15):
    p = urlsplit(url)
    origin = f"{p.scheme}://{p.netloc}"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"User-Agent": UA, "Content-Type": "application/json",
                 "Accept": "application/json", "Origin": origin,
                 "Referer": referer or url})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"code": 0, "status_code": 404, "msg": "http 404"}
        raise


def default_get_json(url, referer=None, timeout=15):
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": "application/json",
                      "Referer": referer or url})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"status_code": 404, "msg": "http 404"}
        raise


def _host_key(url):
    host = (urlsplit(url).netloc or "").lower()
    for suffix, interval in HOST_MIN_INTERVAL.items():
        if host == suffix or host.endswith("." + suffix):
            return suffix, interval
    return host, 1.0


def _throttle(url, sleeper):
    key, interval = _host_key(url)
    now = time.monotonic()
    last = _LAST_HIT.get(key)
    if last is not None:
        wait = interval - (now - last)
        if wait > 0:
            sleeper(wait)
    _LAST_HIT[key] = time.monotonic()


def _is_transient_exc(e):
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (429, 500, 502, 503, 504) or e.code >= 500
    return isinstance(e, (urllib.error.URLError, TimeoutError, socket.timeout,
                          ssl.SSLError, ConnectionError, OSError, ValueError))


def _call_with_retry(fn, url, sleeper, retries=2, backoff=2.0, **kw):
    """执行网络请求；瞬时网络/限流/非 JSON 异常重试后仍失败则抛给上层归为「未核实」。"""
    _throttle(url, sleeper)
    attempt = 0
    while True:
        try:
            return fn(url, **kw)
        except Exception as e:
            if not _is_transient_exc(e) or attempt >= retries:
                raise
            attempt += 1
            sleeper(backoff * attempt)


def _to_float(v):
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def _err(msg):
    return {"in_stock": None, "reason": msg, "merchant_url": None,
            "price": None, "stock_note": ""}


def _no(reason, merchant_url=None, stock_note=""):
    return {"in_stock": False, "reason": reason, "merchant_url": merchant_url,
            "price": None, "stock_note": stock_note}


def _check_16688(merchant_url, post_json, sleeper, timeout):
    p = urlsplit(merchant_url)
    m = M_16688.match(p.path)
    if not m:
        return _no("unverified_merchant_url", merchant_url)
    gno = m.group(1)
    api = f"{p.scheme}://{p.netloc}/shopApi/goods/detail"
    try:
        j = _call_with_retry(post_json, api, sleeper, payload={"goods_no": gno},
                             referer=merchant_url, timeout=timeout)
    except Exception:
        return _err("network_error")
    if not isinstance(j, dict):
        return _err("bad_json_response")
    d = j.get("data")
    if j.get("code") != 1 or not isinstance(d, dict) or not d:
        return _no("merchant_not_exists", merchant_url)
    st = str(d.get("stock_available_status") or "")
    qty = d.get("stock_available_quantity")
    qty_is_num = isinstance(qty, (int, float)) and not isinstance(qty, bool)
    # 与 16688 GoodsPurchasePanel 前端「商品已售罄」判断一致，另兜底 qty==0
    if st == "out" or (qty_is_num and qty == 0):
        return _no("merchant_out_of_stock", merchant_url)
    price = _to_float(d.get("price"))
    if qty_is_num and qty > 0:
        note = f"商家现货库存 {int(qty)} 件"
    elif d.get("delivery_method") in (2, 3):
        note = "商家页面可下单（人工发货/不限量库存）"
    else:
        note = "商家页面可下单（库存已核验）"
    return {"in_stock": True, "reason": "ok", "merchant_url": merchant_url,
            "price": price, "stock_note": note}


def _check_guitai(merchant_url, get_json, sleeper, timeout):
    p = urlsplit(merchant_url)
    m = M_GUITAI.match(p.path)
    if not m:
        return _no("unverified_merchant_url", merchant_url)
    slug = m.group(1)
    api = f"{p.scheme}://{p.netloc}/api/v1/public/products/{slug}"
    try:
        j = _call_with_retry(get_json, api, sleeper, referer=merchant_url, timeout=timeout)
    except Exception:
        return _err("network_error")
    if not isinstance(j, dict):
        return _err("bad_json_response")
    d = j.get("data")
    if j.get("status_code") != 0 or not isinstance(d, dict) or not d:
        return _no("merchant_not_exists", merchant_url)
    st = str(d.get("stock_status") or "")
    if d.get("is_sold_out") is True or st in ("out_of_stock", "sold_out", "out"):
        return _no("merchant_out_of_stock", merchant_url)
    if d.get("is_active") is False:
        return _no("merchant_not_exists", merchant_url)
    price = _to_float(d.get("price_amount"))
    note = "商家现货可下单（库存偏低）" if st == "low_stock" else "商家现货可下单"
    return {"in_stock": True, "reason": "ok", "merchant_url": merchant_url,
            "price": price, "stock_note": note}


def _check_melody(merchant_url, get_json, sleeper, timeout, cache):
    """核验 ai-melody.shop 商品详情页对应商品是否在架且有货（同轮目录 API 只拉取一次并缓存）。"""
    p = urlsplit(merchant_url)
    m = M_MELODY_ITEM.match(p.path)
    if not m:
        return _no("unverified_merchant_url", merchant_url)
    iid = m.group(1)
    canonical = f"{p.scheme}://{p.netloc}/item/{iid}"
    cache_key = f"melody_catalog::{p.scheme}://{p.netloc}"
    if cache_key not in cache:
        api = f"{p.scheme}://{p.netloc}/user/api/index/commodity?categoryId=0"
        try:
            j = _call_with_retry(get_json, api, sleeper,
                                 referer=f"{p.scheme}://{p.netloc}/", timeout=timeout)
            if isinstance(j, dict) and j.get("code") == 200 and isinstance(j.get("data"), list):
                cache[cache_key] = {str(x.get("id")): x for x in j["data"]
                                    if isinstance(x, dict) and x.get("id") is not None}
            else:
                cache[cache_key] = "BAD_RESPONSE"
        except Exception:
            cache[cache_key] = "ERROR"
    cat = cache[cache_key]
    if cat == "ERROR":
        return _err("network_error")
    if cat == "BAD_RESPONSE":
        return _err("bad_json_response")
    it = cat.get(iid)
    if it is None:
        return _no("merchant_not_exists", canonical)
    stock = str(it.get("stock") or "").strip()
    if it.get("stock_state") == 0 or it.get("status") == 0 or it.get("hide") == 1 \
            or stock in MELODY_OUT_STOCK_TEXT:
        return _no("merchant_out_of_stock", canonical)
    price = _to_float(it.get("user_price") or it.get("price"))
    note = f"库存:{stock}" if stock else "库存已核验"
    return {"in_stock": True, "reason": "ok", "merchant_url": canonical,
            "price": price, "stock_note": note}


def verify_offer_stock(offer, open_no_redirect=None, post_json=None, get_json=None,
                       sleeper=time.sleep, timeout=15, cache=None):
    """核验单条报价的跳转目标在商家端是否真实存在且有货（不修改入参）。"""
    open_no_redirect = open_no_redirect or default_open_no_redirect
    post_json = post_json or default_post_json
    get_json = get_json or default_get_json
    cache = {} if cache is None else cache

    src = offer.get("source_url") or ""
    if not src.startswith(("http://", "https://")):
        return _no("no_direct_link")
    # ai-melody.shop 商品页本身即商家商品直达地址（/item/<id>），直接查该店商品目录核实库存
    sp = urlsplit(src)
    shost = (sp.netloc or "").lower()
    if (shost == "ai-melody.shop" or shost.endswith(".ai-melody.shop")) and M_MELODY_ITEM.match(sp.path):
        return _check_melody(src, get_json, sleeper, timeout, cache)
    try:
        status, loc = _call_with_retry(open_no_redirect, src, sleeper, timeout=timeout)
    except Exception:
        return _err("network_error")
    if status not in (301, 302, 303, 307, 308) or not loc:
        return _no("no_redirect")

    merchant_url = urljoin(src, loc)
    mp = urlsplit(merchant_url)
    mhost = (mp.netloc or "").lower()
    if not mp.scheme.startswith("http") or not mhost:
        return _no("no_redirect")
    # 302 仍在比价站自身（如同步回列表页）不算有效商品直达链接
    if mhost == "jiayl.cc" or mhost.endswith(".jiayl.cc"):
        return _no("no_redirect", merchant_url)

    if mhost == "16688.com.cn" or mhost.endswith(".16688.com.cn"):
        return _check_16688(merchant_url, post_json, sleeper, timeout)
    if mhost == "guitai.cc" or mhost.endswith(".guitai.cc"):
        return _check_guitai(merchant_url, get_json, sleeper, timeout)
    if mhost == "ai-melody.shop" or mhost.endswith(".ai-melody.shop"):
        return _check_melody(merchant_url, get_json, sleeper, timeout, cache)
    # 其他商家平台暂无公开库存接口可自动核实：宁可不上架，也不展示无货源/未核实商品
    return _no("unverified_merchant_domain", merchant_url)


def _enrich(offer, verdict):
    o = dict(offer)
    if verdict.get("merchant_url"):
        o["source_url"] = verdict["merchant_url"]
    price = verdict.get("price")
    old_price = offer.get("price_cny")
    if isinstance(price, (int, float)) and price > 0:
        o["price_cny"] = round(float(price), 2)
        if isinstance(old_price, (int, float)) and abs(price - old_price) > 1e-6:
            old_note = offer.get("price_note") or ""
            o["price_note"] = (f"商家现价 ¥{price:.2f}" + (f"（比价参考 {old_note}）" if old_note else ""))
    tags = list(offer.get("tags") or [])
    if "现货已核" not in tags:
        tags.append("现货已核")
    o["tags"] = tags
    base_notes = offer.get("notes") or ""
    if base_notes == "类型待人工核对":
        base_notes = ""
    stock_note = verdict.get("stock_note") or ""
    if stock_note:
        base_parts = [p for p in base_notes.split("；") if p and not p.startswith("库存:")]
        base_notes = "；".join(base_parts)
    o["notes"] = "；".join(x for x in (base_notes, stock_note) if x)
    return o


def filter_verified_in_stock(offers, verify_fn=None, sleeper=time.sleep, **kw):
    """逐条调用 verify_offer_stock，只保留商家端确认有货的报价并附带核验信息。

    返回 (kept_offers, report)，report 键：checked / kept / removed / errors / reasons。
    """
    if verify_fn is None:
        verify_fn = verify_offer_stock
    kept = []
    reasons = {}
    report = {"checked": 0, "kept": 0, "removed": 0, "errors": 0, "reasons": reasons}
    cache = {}  # 单轮内共享商家目录缓存（如 ai_melody 目录 API 只请求一次）
    for raw in offers:
        v = verify_fn(raw, sleeper=sleeper, cache=cache, **kw)
        report["checked"] += 1
        st = v.get("in_stock")
        r = v.get("reason", "")
        reasons[r] = reasons.get(r, 0) + 1
        if st is True:
            kept.append(_enrich(raw, v))
            report["kept"] += 1
        elif st is None:
            report["errors"] += 1
        else:
            report["removed"] += 1
    return kept, report
