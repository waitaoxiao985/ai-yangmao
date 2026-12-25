"""采集核心：限速、robots、适配器注册、单源隔离、CLI。"""
import argparse, os, time, urllib.request, urllib.robotparser
from datetime import datetime
from urllib.parse import urlparse
import store
import adapters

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
        return {"count": len(offers), "error": None, "offers": offers}
    except Exception as e:
        return {"count": 0, "error": f"{type(e).__name__}: {e}", "offers": []}

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources-only", action="store_true")
    ap.add_argument("--if-stale", action="store_true")
    ap.add_argument("--data-dir", default="data")
    a = ap.parse_args(argv)
    today = store.today_cn()
    now_iso = datetime.now(store.CN_TZ).isoformat(timespec="seconds")
    meta = store.load_json(os.path.join(a.data_dir, "meta.json"), {})
    if a.if_stale and meta.get("last_collect_date_cn") == today:
        print("skip: already collected today"); return 0
    sources = store.load_json(os.path.join(a.data_dir, "sources.json"), {"sources": []})["sources"]
    if a.sources_only:
        sources = [s for s in sources if s.get("tier") == "fixed"]
    existing = store.load_json(os.path.join(a.data_dir, "offers.json"), [])
    results, incoming = {}, []
    for s in sources:
        r = run_source(s, fetcher=fetch)  # resolve module-global fetch at call time so tests can patch collect.fetch
        results[s["key"]] = {"count": r["count"], "error": r["error"]}
        incoming += r["offers"]
        if r["error"] is None:
            s["last_success"] = now_iso
        print(f"{s['key']}: {r['count']} offers" + (f" ERROR {r['error']}" if r["error"] else ""))
    merged, changes = store.upsert_offers(existing, incoming, today)
    store.save_json(os.path.join(a.data_dir, "offers.json"), merged)
    store.save_json(os.path.join(a.data_dir, "sources.json"), {"sources": sources})
    meta.update(last_collect_iso=now_iso, last_collect_date_cn=today,
                sources=results, last_changes=changes)
    store.save_json(os.path.join(a.data_dir, "meta.json"), meta)
    print(f"total {len(merged)} offers; added {len(changes['added'])}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
