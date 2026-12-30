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
import math
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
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

M_16688_GOODS = re.compile(r"^/goods/([A-Za-z0-9_-]+)")
M_16688_SHOP = re.compile(r"^/shop/([A-Za-z0-9_-]+)")
M_MELODY = re.compile(r"^/item/(\d+)")
M_WZYP_ITEM = re.compile(r"^/item/([A-Za-z0-9_-]+)")
OUT_MSG_RE = re.compile(r"不存在|未上架|已下架|下架|删除|售罄|缺货|停售|已售完|库存不足")


def now_iso_cn():
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def _pos_price(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 2) if (math.isfinite(f) and f > 0) else None


def _obs(kind, text="", qty=None, reason="", source="", extra=None, live_price=None):
    return {"kind": kind, "text": text, "qty": qty, "reason": reason,
            "source": source, "extra": extra or {}, "live_price": live_price}


# 国内商家/发卡接口直连优先（绕过易波动的全局 HTTP_PROXY），直连网络异常时再回退系统默认（含代理）
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _raw_direct_post(url, payload=None, referer=None, timeout=6):
    p = urllib.parse.urlsplit(url)
    origin = f"{p.scheme}://{p.netloc}"
    req = urllib.request.Request(
        url, data=json.dumps(payload or {}).encode("utf-8"), method="POST",
        headers={"User-Agent": UA, "Content-Type": "application/json",
                 "Accept": "application/json", "Origin": origin,
                 "Referer": referer or url})
    try:
        with _DIRECT_OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"code": 0, "status_code": 404, "msg": "http 404"}
        raise


def _raw_direct_get(url, referer=None, timeout=6):
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": "application/json",
                      "Referer": referer or url})
    with _DIRECT_OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def direct_first_post_json(url, payload=None, referer=None, timeout=8, _direct=None, _fallback=None):
    d_fn = _direct or _raw_direct_post
    f_fn = _fallback or stockcheck.default_post_json
    try:
        return d_fn(url, payload=payload, referer=referer, timeout=min(timeout, 6))
    except Exception:
        return f_fn(url, payload=payload, referer=referer, timeout=timeout)


def direct_first_get_json(url, referer=None, timeout=8, _direct=None, _fallback=None):
    d_fn = _direct or _raw_direct_get
    f_fn = _fallback or stockcheck.default_get_json
    try:
        return d_fn(url, referer=referer, timeout=min(timeout, 6))
    except Exception:
        return f_fn(url, referer=referer, timeout=timeout)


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
    lp = _pos_price(it.get("user_price") or it.get("price"))
    stock = str(it.get("stock") or "").strip()
    if it.get("stock_state") == 0 or stock in MELODY_OUT_TEXT:
        return _obs("out", "已售罄", reason="商家接口标记库存售罄", source=source)
    if it.get("status") == 0 or it.get("hide") == 1:
        return _obs("out", "已下架", reason="商家接口标记下架或隐藏", source=source)
    return _obs("level", melody_stock_label(stock), reason="ok", source=source, live_price=lp)


def obs_16688_data(d, source_label="16688 商品接口"):
    """d 为商品 data 字典（已确认 code==1 且非空）。"""
    if not isinstance(d, dict) or not d:
        return _obs("out", "已下架", reason="商家接口确认商品不存在", source=source_label)
    st = str(d.get("stock_available_status") or "")
    qty = d.get("stock_available_quantity")
    qty_is_num = isinstance(qty, (int, float)) and not isinstance(qty, bool)
    lp = _pos_price(d.get("price"))
    if st == "out" or (qty_is_num and qty == 0):
        return _obs("out", "已售罄", reason="商家接口确认库存售罄", source=source_label)
    if qty_is_num and qty > 0:
        return _obs("exact", f"库存 {int(qty)} 件", qty=int(qty), reason="ok", source=source_label, live_price=lp)
    if d.get("delivery_method") in (2, 3):
        return _obs("level", "现货可下单（人工发货）", reason="ok", source=source_label, live_price=lp)
    return _obs("level", "商家现货可下单", reason="ok", source=source_label, live_price=lp)


def obs_16688_response(j, source_label="16688 商品接口"):
    if j is None or not isinstance(j, dict):
        return _obs("unknown", reason="非 JSON 响应", source=source_label)
    d = j.get("data")
    if j.get("code") == 1 and isinstance(d, dict) and d:
        return obs_16688_data(d, source_label)
    # 仅 HTTP 404 或 msg 明确命中「不存在/未上架/已下架/售罄/缺货」才判确认下架；
    # 500 服务器繁忙、403 操作频繁等接口风控/异常一律 unknown，绝不误杀。
    msg = str(j.get("msg") or "")
    if j.get("status_code") == 404 or OUT_MSG_RE.search(msg):
        return _obs("out", "已下架", reason=f"商家接口：{msg or 'HTTP 404 商品不存在'}", source=source_label)
    return _obs("unknown", reason=f"商家接口异常未核实 code={j.get('code')} msg={msg[:30]}", source=source_label)


WZ_MISMATCH_WORDS = ("源码", "工具链", "协议机")


def _wzyp_mismatch_reason(offer_title, goods_name):
    title = offer_title or ""
    name = goods_name or ""
    if not name:
        return ""
    hit = [w for w in WZ_MISMATCH_WORDS if w in name]
    if hit and not any(w in title for w in WZ_MISMATCH_WORDS):
        return f"链接实售「{name[:26]}」与标题不符（疑似{hit[0]}类非订阅商品）"
    mt = set(re.findall(r"(\d+)\s*[xX](?![0-9])", title))
    mg = set(re.findall(r"(\d+)\s*[xX](?![0-9])", name))
    if mt and mg and not (mt & mg):
        return f"链接实售「{name[:26]}」档位倍率与标题不符"
    return ""


def obs_wzyp_response(j, offer=None):
    source = "wzyp 商品接口"
    if j is None or not isinstance(j, dict):
        return _obs("unknown", reason="非 JSON 或请求失败", source=source)
    if j.get("code") == 1 and isinstance(j.get("data"), dict) and j["data"]:
        d = j["data"]
        st = d.get("status")
        lp = _pos_price(d.get("real_price")) or _pos_price(d.get("price"))
        if st == 1:
            if offer is not None:
                m_reason = _wzyp_mismatch_reason(offer.get("title"), d.get("name"))
                if m_reason:
                    return _obs("mismatch", "链接商品不符", reason=m_reason, source=source + " 货不对板检测", live_price=lp)
            return _obs("listed", "源站在售·未标库存数", reason="ok", source=source + " status=1", live_price=lp)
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
    bu = store.browse_url_for(o)
    if bu:
        o["browse_url"] = bu
    else:
        o.pop("browse_url", None)
    if not o.get("duration") or o.get("duration") == "unknown":
        dur = store.infer_duration(o.get("title"), o.get("notes"))
        if dur:
            o["duration"] = dur
    raw_title = o.get("title") or ""
    if any(w in raw_title for w in ("拼车", "车位", "家庭组")) and o.get("deal_type") in ("recharge", "finished_account"):
        o["deal_type"] = "shared_account"
        o["risk"] = store.RISK_BY_TYPE["shared_account"]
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
        lp = _pos_price(obs.get("live_price"))
        if lp is not None:
            old_lp = _pos_price(o.get("live_price"))
            if old_lp is not None and old_lp != lp:
                o["price_prev"] = old_lp  # 记住最近一次变动前的源站实时价（未变动时保留）
            o["live_price"] = lp
            o["live_price_at"] = now_iso
        extra = obs.get("extra") or {}
        for k, v in extra.items():
            o[k] = v
        # id 是已看记录关联键，任何链接升级都绝不改变原 id
        o["id"] = offer["id"]
        return o, ("revived" if revive else "ok")

    if kind in ("out", "mismatch") or kind == "miss":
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
    # （不伪造 stock_kind，未核实项由前端展示「库存暂未核实」）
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


# 16688 接口偶发 Cloudflare 522（2026-12-30 实测成功率约四成，重试可救回大半）：
# 商品详情与店铺列表单独多重试几次、间隔拉长；retry_deadline_ok 防止重试吃光整轮预算饿死其他源。
RETRIES_16688 = 3
BACKOFF_16688 = 3.0


def _post_16688_with_retry(post_json, api, sleeper, payload, referer, timeout,
                           retries=RETRIES_16688, retry_deadline_ok=None):
    attempt = 0
    while True:
        try:
            j = stockcheck._call_with_retry(post_json, api, sleeper, retries=0,
                                            payload=payload, referer=referer, timeout=timeout)
        except Exception as e:
            if not stockcheck._is_transient_exc(e) or attempt >= retries:
                raise
            if retry_deadline_ok is not None and not retry_deadline_ok():
                raise
            attempt += 1
            sleeper(BACKOFF_16688 * attempt)
            continue
        code = j.get("code") if isinstance(j, dict) else None
        if isinstance(code, int) and (code == 429 or code >= 500) and attempt < retries:
            if retry_deadline_ok is not None and not retry_deadline_ok():
                return j
            attempt += 1
            sleeper(BACKOFF_16688 * attempt)
            continue
        return j


def _fetch_shop_all_pages(origin, shop_no, post_json, sleeper, referer_url, req_timeout=8,
                          retries=RETRIES_16688, retry_deadline_ok=None):
    items, seen_pages = [], []
    api = f"{origin}/shopApi/goods/list"
    for page in (1, 2, 3):
        j = _post_16688_with_retry(
            post_json, api, sleeper,
            payload={"shop_no": shop_no, "page": page, "limit": 100},
            referer=referer_url, timeout=req_timeout,
            retries=retries, retry_deadline_ok=retry_deadline_ok)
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


import contextlib
import hashlib
import tempfile


@contextlib.contextmanager
def _data_file_lock(data_dir):
    """跨进程互斥锁（Windows msvcrt / POSIX fcntl），保护读-改-写合并区段。"""
    digest = hashlib.sha1(str(pathlib.Path(data_dir).resolve()).encode("utf-8")).hexdigest()[:12]
    lock_path = os.path.join(tempfile.gettempdir(), f"ai_yangmao_sw_{digest}.lock")
    f = open(lock_path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            f.write(b"\0")
            f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    finally:
        f.close()


def _default_list_runner(src, sleeper):
    res = collect.run_source(src, fetcher=collect.fetch, sleeper=sleeper)
    return {"error": res.get("error"), "offers": res.get("offers") or []}


def run_stock_watch(data_dir="data", post_json=None,
                    get_json=None, list_runner=None, web_get=None,
                    sleeper=time.sleep, now_iso=None, if_stale_minutes=None, dry_run=False,
                    clock=time.monotonic, budget_seconds=600.0, req_timeout=8, retries=1,
                    retries_16688=RETRIES_16688):
    if post_json is None:
        post_json = direct_first_post_json
    if get_json is None:
        get_json = direct_first_get_json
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
            j = _post_16688_with_retry(post_json, api, sleeper, payload={"goods_no": gno},
                                       referer=ref, timeout=req_timeout, retries=retries_16688,
                                       retry_deadline_ok=lambda: (clock() - t0) < budget_seconds * 0.6)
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

    # 4) wzyp 商品接口核验（含域名级连续网络失败熔断保护 + 货不对板检测）
    wzyp_net_errs = 0
    wzyp_fused = False
    for o, key, ref in b_wzyp:
        if wzyp_fused:
            assign(o, _obs("unknown", reason="wzyp 域名连续超时触发熔断保护，本轮跳过剩余查询", source="wzyp 熔断保护"))
            continue
        if not budget_ok():
            assign(o, over_budget_obs())
            continue
        api = "https://wzyp.cn/shopApi/Shop/goodsInfo"
        net_failed = False
        try:
            j = stockcheck._call_with_retry(post_json, api, sleeper, retries=retries, payload={"goods_key": key},
                                            referer=ref, timeout=req_timeout)
        except Exception:
            j = None
            net_failed = True
        obs = obs_wzyp_response(j, offer=o)
        if net_failed:
            wzyp_net_errs += 1
            if wzyp_net_errs >= 4:
                wzyp_fused = True
        else:
            wzyp_net_errs = 0
        assign(o, obs)

    # 5) 16688 店铺列表匹配（升级直达商品链接 + 精确件数）
    for (origin, shop_no, shop_url), group in b_shops.items():
        shop_items = None
        if budget_ok():
            try:
                shop_items = _fetch_shop_all_pages(origin, shop_no, post_json, sleeper, shop_url, req_timeout,
                                                   retries_16688,
                                                   retry_deadline_ok=lambda: (clock() - t0) < budget_seconds * 0.75)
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
                # 弱信号「未能唯一匹配」走 unknown 分支：绝不复活已下架商品，也不覆盖旧库存结果
                assign(o, _obs("unknown",
                               reason=f"店铺（{shop_no}）内未能唯一匹配同价同品牌商品，未确认当前库存",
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

    def apply_to_base(base_offers):
        """把 observations 按 id 合并到给定的最新 offers 列表（保留并发写入的新价格/新增商品）。"""
        upd, ev_c, r_ev = [], collections.Counter(), []
        by_id_t = {o["id"]: o for o in targets}

        def push_ev(kind, title, text):
            r_ev.append({"ts": now_iso, "kind": kind, "title": title, "text": text})

        for orig in base_offers:
            oid = orig.get("id")
            if oid in by_id_t and oid in observations:
                prev_o = orig  # 基于磁盘最新记录合并，而非开跑前的旧快照
                new_o, ev = apply_observation(prev_o, observations[oid], now_iso, today)
                ev_c[ev] += 1
                upd.append(new_o)
                if ev == "delisted":
                    push_ev("delisted", new_o["title"], new_o.get("stock_text") or "已下架")
                elif ev == "revived":
                    push_ev("restocked", new_o["title"], f"补货上架 · {new_o.get('stock_text') or '在售'}")
                else:
                    prev_lp = _pos_price(prev_o.get("live_price"))
                    new_lp = _pos_price(new_o.get("live_price"))
                    if prev_lp is not None and new_lp is not None and prev_lp != new_lp:
                        if new_lp < prev_lp:
                            push_ev("drop", new_o["title"], f"源站降价 ¥{prev_lp:.2f} → ¥{new_lp:.2f}")
                        else:
                            push_ev("rise", new_o["title"], f"源站涨价 ¥{prev_lp:.2f} → ¥{new_lp:.2f}")
                    qty = new_o.get("stock_qty")
                    prev_qty = prev_o.get("stock_qty")
                    already_low = (prev_o.get("stock_kind") == "exact" and isinstance(prev_qty, (int, float)) and prev_qty <= 5)
                    if (new_o.get("stock_kind") == "exact" and isinstance(qty, (int, float))
                            and 0 < qty <= 5 and not already_low):
                        push_ev("low_stock", new_o["title"], f"库存告急 · {new_o.get('stock_text')}")
            else:
                upd.append(orig)
        bk = collections.Counter(o.get("stock_kind") or "unverified" for o in upd if o.get("status") != "archived")
        return upd, ev_c, r_ev, bk

    if dry_run:
        upd_d, ev_d, _r_d, bk_d = apply_to_base(offers)
        return {
            "checked_at": now_iso, "total_offers": len(upd_d), "targets": len(targets),
            "answered": answered, "unknown": unknown, "active_by_stock_kind": dict(bk_d),
            "events": dict(ev_d), "per_source_route": {k: dict(v) for k, v in per_route.items()},
            "duration_seconds": round(clock() - t0, 1), "budget_cutoff": bool(budget_state["cutoff"]),
            "dry_run": True,
        }

    # 8) 跨进程文件锁内：重读磁盘最新 offers/meta，只合并本次库存/下架观测字段后原子写回
    with _data_file_lock(data_dir):
        fresh_offers = store.load_json(data_dir / "offers.json", []) or []
        fresh_meta = store.load_json(data_dir / "meta.json", {}) or {}
        updated, events, round_events, by_kind = apply_to_base(fresh_offers)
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
            "dry_run": False,
        }
        prev_recent = fresh_meta.get("stock_watch_recent")
        if not isinstance(prev_recent, list):
            prev_recent = []
        fresh_meta["last_stock_watch_iso"] = now_iso
        fresh_meta["stock_watch_summary"] = summary
        fresh_meta["stock_watch_recent"] = (round_events + prev_recent)[:30]
        store.save_json(str(data_dir / "offers.json"), updated)
        store.save_json(str(data_dir / "meta.json"), fresh_meta)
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
