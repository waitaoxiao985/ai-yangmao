"""source_url 可达性复核（保守口径，纯标准库 urllib）。

背景（2026-12-25）：XYAI /pricing 的「去入口站购买」仍指向迁移前的旧路径
https://new.xychatai.com/subscribe（实测 HTTP 404），而入口站已是哈希路由 SPA
https://new.xychatai.com/pastel/#/subscribe；29 条报价因此带死链上架。
本模块提供两层防护：
  1. normalize_source_url：把已知旧的入口路径规范到仍有效的 canonical 地址；
  2. check_link / filter_live_links：采集后按 URL 去重做轻量可达性校验，
     仅对 HTTP 404/410 判「确认失效」并剔除；403/429/5xx/超时/连接异常等一律
     「未能核实」保留（与 stockcheck 一致：宁缺毋滥，也不因网络波动错杀旧数据）。
"""
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
DEAD_CODES = {404, 410}
HOST_MIN_INTERVAL = 0.2
_LAST_HIT = {}

# /pastel/ 为入口站 SPA 的基路径，内部路由走 hash（/pastel/#/<route>）。
# 上游 /pricing 的 x-plan-buy 仍写旧路径，按已知路由集合规范化。
XYCHAI_SPA_PREFIX = "https://new.xychatai.com/pastel/#"
XYCHAI_SPA_ROUTES = frozenset({"/subscribe", "/vibe-code/dashboard"})


def normalize_source_url(url):
    """把已知失效的旧入口 URL 规范到有效 SPA 哈希路由（幂等）。"""
    p = urlsplit(url or "")
    if p.netloc == "new.xychatai.com" and p.path in XYCHAI_SPA_ROUTES and not p.fragment:
        return XYCHAI_SPA_PREFIX + p.path
    return url


def check_link(url, opener=None, timeout=12):
    """返回 'ok' / 'dead' / 'unverified'；只读少量响应体，不下载整页。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        op = opener or urllib.request.build_opener()
        with op.open(req, timeout=timeout) as r:
            r.read(1)
            return "ok" if 200 <= r.status < 400 else "unverified"
    except urllib.error.HTTPError as e:
        return "dead" if e.code in DEAD_CODES else "unverified"
    except Exception:
        return "unverified"


def filter_live_links(offers, checker=check_link, sleeper=time.sleep,
                      min_interval=HOST_MIN_INTERVAL):
    """规范化 URL 并剔除确认失效的报价；返回 (kept, report)。

    同一 URL 在一轮内只检查一次；仅 'dead'（404/410）剔除，'unverified' 保留。
    """
    normalized = [dict(o, source_url=normalize_source_url(o.get("source_url"))) for o in offers]
    statuses = audit_urls([o["source_url"] for o in normalized],
                          checker=checker, sleeper=sleeper, min_interval=min_interval)
    dead_urls = sorted(u for u, st in statuses.items() if st == "dead")
    unverified = sorted(u for u, st in statuses.items() if st == "unverified")
    kept = [o for o in normalized if statuses[o["source_url"]] != "dead"]
    return kept, {"checked": len(statuses), "kept": len(kept),
                  "removed": len(normalized) - len(kept),
                  "dead_urls": dead_urls, "unverified": unverified}


def audit_urls(urls, checker=check_link, sleeper=time.sleep,
               min_interval=HOST_MIN_INTERVAL):
    """按 URL 去重复核可达性，返回 {url: 'ok'|'dead'|'unverified'}。"""
    statuses = {}
    for u in urls:
        if not u or u in statuses:
            continue
        host = urlsplit(u).netloc
        wait = min_interval - (time.monotonic() - _LAST_HIT.get(host, 0.0))
        if wait > 0:
            sleeper(wait)
        _LAST_HIT[host] = time.monotonic()
        statuses[u] = checker(u)
    return statuses
