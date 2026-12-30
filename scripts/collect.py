"""采集核心：限速、robots、适配器注册、单源隔离、CLI。"""
import argparse, os, time, urllib.request, urllib.robotparser
from datetime import datetime
from urllib.parse import urlparse
import store
import adapters
import stockcheck
import linkcheck

# 源站过滤 bot UA，模拟浏览器以抓取公开目录；透明度说明见 README/RUNBOOK 后续补充
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
MIN_INTERVAL = 2.0
_last = [0.0]
ADAPTERS = {}
ADAPTERS.update(adapters.REGISTRY)

def _throttle(sleeper=time.sleep):
    wait = MIN_INTERVAL - (time.monotonic() - _last[0])
    if wait > 0: sleeper(wait)
    _last[0] = time.monotonic()

def fetch(url, timeout=20, sleeper=time.sleep):
    _throttle(sleeper)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")

def robots_allowed(url, fetcher=fetch):
    p = urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.parse(fetcher(f"{p.scheme}://{p.netloc}/robots.txt").splitlines())
    except Exception:
        return True, "robots-unreachable"
    return rp.can_fetch(UA, url), "robots"

def _is_wzyp_url(url):
    host = (urlparse(url or "").netloc or "").lower()
    return host == "wzyp.cn" or host.endswith(".wzyp.cn")


def drop_new_wzyp_offers(existing, incoming):
    """wzyp 止血（2026-12-30）：阿里云 WAF 拦云端 IP，库存无法在云端核验，
    停收 wzyp 新增商品（已有保留、标未核实，靠本机脚本核验）。
    已有商品按 URL 对齐标题/来源继续更新价格，不因标题变化产生重复新条。
    返回 (kept_incoming, dropped_count)。"""
    existing_by_url = {}
    for o in existing:
        if _is_wzyp_url(o.get("source_url")):
            existing_by_url.setdefault(o["source_url"], o)
    kept, dropped = [], 0
    for raw in incoming:
        if not _is_wzyp_url(raw.get("source_url")):
            kept.append(raw)
            continue
        old = existing_by_url.get(raw["source_url"])
        if old is None:
            dropped += 1
            continue
        o = dict(raw)
        o["title"] = old.get("title") or o.get("title")
        o["source"] = old.get("source") or o.get("source")
        kept.append(o)
    return kept, dropped


def run_source(src, fetcher=fetch, sleeper=time.sleep):
    allowed, reason = robots_allowed(src["url"], fetcher)
    if not allowed:
        return {"count": 0, "error": reason, "offers": []}
    try:
        text = fetcher(src["url"])
        offers = ADAPTERS[src["adapter"]](text, src["url"])
        if not offers:
            return {"count": 0, "error": "parse-zero", "offers": []}
        # 富化/校验也在隔离区内：单条畸形报价（缺 deal_type、未知类型、缺
        # title/source_url、价格非数值）只标记本源失败，不中断整轮采集。
        for o in offers:
            o["source"] = src["key"]
            o.setdefault("risk", store.RISK_BY_TYPE[o["deal_type"]])
            for k, v in (("seller", ""), ("warranty", "未注明"), ("duration", "unknown"),
                         ("delivery", ""), ("price_note", ""), ("tags", []), ("notes", "")):
                o.setdefault(k, v)
            o["price_cny"] = float(o["price_cny"])
            if o["line"] not in store.LINES or o["deal_type"] not in store.DEAL_TYPES \
               or any(o[k] in (None, "") for k in ("title", "source_url")):
                raise ValueError(f"invalid offer fields: {o}")
        # 商家端库存核验（默认对 jiayl 开启，也可由 sources.json verify_stock 指定）：
        # 只保留商家端确认有货的商品；若所有候选均因网络异常未能核实（errors == checked），
        # 视为源级暂时故障，保留旧数据且不刷新 last_seen（由 stale 规则兜底标记疑似下架）。
        # source_url 可达性复核（sources.json verify_links 指定）：仅剔除确认 404/410 的死链，
        # 403/超时等「未能核实」保留，避免上游改版或网络波动误清空数据。
        link_report = None
        if src.get("verify_links", False) and offers:
            offers, link_report = linkcheck.filter_live_links(offers, sleeper=sleeper)
            if any(o.get(k) in (None, "") for k in ("title", "source_url")):
                raise ValueError(f"invalid linked offer fields: {o}")
        need_verify = src.get("verify_stock", src["adapter"] == "jiayl")
        if need_verify and offers:
            offers, stock_report = stockcheck.filter_verified_in_stock(offers, sleeper=sleeper)
            for o in offers:
                if o.get("line") not in store.LINES or o.get("deal_type") not in store.DEAL_TYPES \
                   or any(o.get(k) in (None, "") for k in ("title", "source_url")):
                    raise ValueError(f"invalid verified offer fields: {o}")
            if stock_report["checked"] > 0 and stock_report["errors"] == stock_report["checked"]:
                return {"count": 0, "error": "stock-check-unreachable", "offers": [],
                        "stock_report": stock_report, "link_report": link_report}
            return {"count": len(offers), "error": None, "offers": offers,
                    "stock_report": stock_report, "link_report": link_report}
        return {"count": len(offers), "error": None, "offers": offers, "link_report": link_report}
    except Exception as e:
        return {"count": 0, "error": f"{type(e).__name__}: {e}", "offers": []}

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources-only", action="store_true")
    ap.add_argument("--if-stale", action="store_true")
    ap.add_argument("--only", default="", help="仅采集指定来源 key（逗号分隔），用于定向复核/清理")
    ap.add_argument("--data-dir", default="data")
    a = ap.parse_args(argv)
    today = store.today_cn()
    now_iso = datetime.now(store.CN_TZ).isoformat(timespec="seconds")
    meta = store.load_json(os.path.join(a.data_dir, "meta.json"), {})
    if a.if_stale and meta.get("last_collect_date_cn") == today:
        print("skip: already collected today"); return 0
    all_sources = store.load_json(os.path.join(a.data_dir, "sources.json"), {"sources": []})["sources"]
    only_keys = {k.strip() for k in a.only.split(",") if k.strip()}
    sources = list(all_sources)
    if a.sources_only:
        sources = [s for s in sources if s.get("tier") == "fixed"]
    if only_keys:
        sources = [s for s in sources if s.get("key") in only_keys]
    existing = store.load_json(os.path.join(a.data_dir, "offers.json"), [])
    results, incoming = {}, []
    stock_reports = dict(meta.get("stock_reports") or {}) if only_keys else {}
    link_reports = dict(meta.get("link_reports") or {}) if only_keys else {}
    verified_keys = set()
    for s in sources:
        r = run_source(s, fetcher=fetch)  # resolve module-global fetch at call time so tests can patch collect.fetch
        results[s["key"]] = {"count": r["count"], "error": r["error"]}
        if r.get("stock_report") is not None:
            stock_reports[s["key"]] = r["stock_report"]
        if r.get("link_report") is not None:
            link_reports[s["key"]] = r["link_report"]
        incoming += r["offers"]
        if r["error"] is None:
            s["last_success"] = now_iso
            if s.get("verify_stock", s["adapter"] == "jiayl"):
                verified_keys.add(s["key"])
        msg = f"{s['key']}: {r['count']} offers" + (f" ERROR {r['error']}" if r["error"] else "")
        if r.get("stock_report"):
            sr = r["stock_report"]
            msg += f" [stock checked={sr['checked']} kept={sr['kept']} removed={sr['removed']} errors={sr['errors']}]"
        if r.get("link_report"):
            lr = r["link_report"]
            msg += f" [link checked={lr['checked']} kept={lr['kept']} removed={lr['removed']} unverified={len(lr['unverified'])}]"
        print(msg)
    incoming, wzyp_dropped = drop_new_wzyp_offers(existing, incoming)
    if wzyp_dropped:
        print(f"wzyp stop-new: dropped {wzyp_dropped} new wzyp offers (cloud cannot verify stock)")
    merged, changes = store.upsert_offers(existing, incoming, today)
    changes["wzyp_new_dropped"] = wzyp_dropped
    # 确认 404/410 的旧 source_url 即时清退（即使本次是 --only 定向采集/上游已改链接），
    # 避免死链以 active 或归档形式长期留在 offers.json。对已启用 verify_links 的来源
    # 复核既有报价的 URL（去重），兜住历史遗留的失效链接。
    dead_urls = {u for lr in link_reports.values() for u in lr.get("dead_urls", [])}
    link_verified_keys = {s["key"] for s in sources if s.get("verify_links", False)}
    existing_urls = sorted({o.get("source_url") for o in existing
                            if o.get("source") in link_verified_keys and o.get("source_url")})
    if existing_urls:
        statuses = linkcheck.audit_urls(existing_urls)
        new_dead = sorted(u for u, st in statuses.items() if st == "dead")
        if new_dead:
            link_reports["existing_audit"] = {"checked": len(statuses), "dead_urls": new_dead}
        dead_urls.update(new_dead)
    # 已被规范化的旧入口 URL（如 /subscribe、/vibe-code/dashboard）一律视为过期：
    # 同源同标题的规范 URL 报价会替代它，旧 URL 即使返回 403 也不再保留。
    for o in existing:
        u = o.get("source_url")
        if u and linkcheck.normalize_source_url(u) != u:
            dead_urls.add(u)
    if dead_urls:
        merged = [o for o in merged if o.get("source_url") not in dead_urls]
    # 即时清退：已通过实时货源核验的来源，凡本轮未在「确认有货」名单中的旧报价，
    # 立即从数据集中移除（不再以 active 残留 3 天 / 归档留存于 JSON）。
    if verified_keys:
        keep_ids = set()
        for o in incoming:
            if o.get("source") in verified_keys:
                keep_ids.add(store.offer_id(o["source"], o["source_url"], o["title"]))
        pruned = [o["id"] for o in merged
                  if o.get("source") in verified_keys and o.get("id") not in keep_ids]
        if pruned:
            pruned_set = set(pruned)
            merged = [o for o in merged if o.get("id") not in pruned_set]
        changes["pruned"] = pruned
    else:
        changes["pruned"] = []
    store.save_json(os.path.join(a.data_dir, "offers.json"), merged)
    # 保存完整 all_sources（含本轮 --only 未选中的来源及其原 last_success）
    store.save_json(os.path.join(a.data_dir, "sources.json"), {"sources": all_sources})
    sources_meta = dict(meta.get("sources") or {}) if only_keys else {}
    sources_meta.update(results)
    meta.update(last_collect_iso=now_iso, last_collect_date_cn=today,
                sources=sources_meta, last_changes=changes, stock_reports=stock_reports,
                link_reports=link_reports)
    store.save_json(os.path.join(a.data_dir, "meta.json"), meta)
    print(f"total {len(merged)} offers; added {len(changes['added'])}; pruned {len(changes['pruned'])}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
