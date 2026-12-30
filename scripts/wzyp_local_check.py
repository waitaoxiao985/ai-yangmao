"""wzyp 本机库存核验（在国内电脑上跑，纯标准库，无需 lxml）。

背景：wzyp.cn 有阿里云 WAF，云端出口 IP 被判机器人，库存接口返回验证码挑战页，
云端巡检查不到。国内电脑直连可查（2026-12-25 本机实测）。本脚本只做正常公开
商品接口查询，不绕 WAF / 验证码；连续失败即停且不写数据。

用法（仓库根目录，一条命令跑完并推送）：
    python scripts/wzyp_local_check.py --push
只核验不推送：
    python scripts/wzyp_local_check.py
先看会查哪些、不发请求不写文件：
    python scripts/wzyp_local_check.py --dry-run
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import store

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
API = "https://wzyp.cn/shopApi/Shop/goodsInfo"
M_ITEM = re.compile(r"^/item/([A-Za-z0-9_-]+)")
OUT_MSG_RE = re.compile(r"不存在|未上架|已下架|下架|删除|售罄|缺货|停售|已售完|库存不足")
MISMATCH_WORDS = ("源码", "工具链", "协议机")
# 直连优先且不走系统代理：代理出口若在海外，照样会被 WAF 拦，等于白跑。
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def default_post(url, payload, referer, timeout=10):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"User-Agent": UA, "Content-Type": "application/json",
                 "Accept": "application/json", "Origin": "https://wzyp.cn",
                 "Referer": referer})
    try:
        with _DIRECT_OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"code": 0, "status_code": 404, "msg": "http 404"}
        raise


def _mismatch_reason(offer_title, goods_name):
    title, name = offer_title or "", goods_name or ""
    if not name:
        return ""
    hit = [w for w in MISMATCH_WORDS if w in name]
    if hit and not any(w in title for w in MISMATCH_WORDS):
        return f"链接实售「{name[:26]}」与标题不符（疑似{hit[0]}类非订阅商品）"
    mt = set(re.findall(r"(\d+)\s*[xX](?![0-9])", title))
    mg = set(re.findall(r"(\d+)\s*[xX](?![0-9])", name))
    if mt and mg and not (mt & mg):
        return f"链接实售「{name[:26]}」档位倍率与标题不符"
    return ""


def observe(j, offer):
    """与 stock_watch.obs_wzyp_response 同口径：只认源站明确答复，异常一律 unknown。"""
    source = "wzyp 商品接口（本机核验）"
    if not isinstance(j, dict):
        return {"kind": "unknown", "reason": "非 JSON 或请求失败", "source": source}
    if j.get("code") == 1 and isinstance(j.get("data"), dict) and j["data"]:
        d = j["data"]
        lp = None
        for v in (d.get("real_price"), d.get("price")):
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if f > 0:
                lp = round(f, 2)
                break
        if d.get("status") == 1:
            reason = _mismatch_reason(offer.get("title"), d.get("name"))
            if reason:
                return {"kind": "mismatch", "text": "链接商品不符", "reason": reason,
                        "source": source, "live_price": lp}
            return {"kind": "listed", "text": "源站在售·未标库存数", "reason": "ok",
                    "source": source, "live_price": lp}
        return {"kind": "out", "text": "已下架", "reason": "源站商品接口 status 非在售",
                "source": source}
    if j.get("code") == 0:
        msg = str(j.get("msg") or "")
        if j.get("status_code") == 404 or OUT_MSG_RE.search(msg):
            return {"kind": "out", "text": "已下架", "reason": f"源站接口：{msg or 'HTTP 404'}",
                    "source": source}
    return {"kind": "unknown", "reason": f"接口返回未确认 code={j.get('code')}", "source": source}


def apply_observation(offer, obs, now_iso, today):
    o = dict(offer)
    kind = obs["kind"]
    if kind == "listed":
        was_archived = o.get("status") == "archived"
        o["status"] = "active"
        if o.get("unlisted") or was_archived:
            o["last_seen"] = today
        o["unlisted"] = False
        o.pop("delist_reason", None)
        o["stock_kind"] = "listed"
        o["stock_qty"] = None
        o["stock_text"] = obs.get("text") or "源站在售"
        o["stock_source"] = obs.get("source") or ""
        o["stock_checked_at"] = now_iso
        o["stock_attempt_at"] = now_iso
        o["stock_unverified"] = False
        o["delist_pending"] = False
        o["delist_misses"] = 0
        lp = obs.get("live_price")
        if lp:
            old = o.get("live_price")
            if isinstance(old, (int, float)) and old > 0 and old != lp:
                o["price_prev"] = old
            o["live_price"] = lp
            o["live_price_at"] = now_iso
        return o, ("revived" if was_archived else "ok")
    if kind in ("out", "mismatch"):
        was_archived = o.get("status") == "archived"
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
    o["stock_attempt_at"] = now_iso
    o["stock_unverified"] = True
    return o, "unknown"


def wzyp_targets(offers):
    out = []
    for o in offers:
        url = o.get("source_url") or ""
        p = urlsplit(url)
        if (p.netloc or "").lower().endswith("wzyp.cn"):
            m = M_ITEM.match(p.path or "")
            if m:
                out.append((o, m.group(1), url))
    return out


def run(data_dir="data", post=None, sleeper=time.sleep, interval=1.0, retries=2,
        dry_run=False, limit=None, now_iso=None, log=print):
    post = post or default_post
    data_dir = pathlib.Path(data_dir)
    now_iso = now_iso or datetime.now(store.CN_TZ).isoformat(timespec="seconds")
    today = now_iso[:10]
    offers = store.load_json(data_dir / "offers.json", []) or []
    targets = wzyp_targets(offers)
    if limit:
        targets = targets[:limit]
    log(f"wzyp 本机核验：共 {len(targets)} 条")
    if dry_run:
        for o, key, _ in targets:
            log(f"  [dry-run] {key} {o.get('title', '')[:40]}")
        return {"targets": len(targets), "dry_run": True}

    observations = {}
    net_errs = 0
    for i, (o, key, ref) in enumerate(targets, 1):
        if i > 1 and interval > 0:
            sleeper(interval)
        j, failed = None, False
        for attempt in range(retries + 1):
            try:
                j = post(API, {"goods_key": key}, ref)
                failed = False
                break
            except Exception:
                failed = True
                if attempt < retries:
                    sleeper(2.0 * (attempt + 1))
        obs = observe(j, o)
        if failed or obs["kind"] == "unknown":
            net_errs += 1
            if net_errs >= 4 and not any(v["kind"] != "unknown" for v in observations.values()):
                log("连续 4 条查不到且一条都没成功：本机直连也被拦或网络不通，已停止、没写任何数据。")
                log("确认没开代理/VPN、浏览器能打开 wzyp.cn 后再跑。")
                return {"targets": len(targets), "aborted": True, "answered": 0}
        else:
            net_errs = 0
        observations[o["id"]] = obs
        log(f"  [{i}/{len(targets)}] {obs['kind']} {o.get('title', '')[:40]}")

    answered = sum(1 for v in observations.values() if v["kind"] != "unknown")
    if answered == 0:
        log("一条都没核实到，已停止、没写任何数据。")
        return {"targets": len(targets), "aborted": True, "answered": 0}

    # 写回前重读磁盘最新数据，只合并本次 wzyp 观测，避免覆盖并发更新
    fresh = store.load_json(data_dir / "offers.json", []) or []
    meta = store.load_json(data_dir / "meta.json", {}) or {}
    events = {}
    updated = []
    for orig in fresh:
        obs = observations.get(orig.get("id"))
        if obs is None:
            updated.append(orig)
            continue
        new_o, ev = apply_observation(orig, obs, now_iso, today)
        events[ev] = events.get(ev, 0) + 1
        updated.append(new_o)
    summary = {"checked_at": now_iso, "targets": len(targets), "answered": answered,
               "unknown": len(targets) - answered, "events": events}
    meta["last_wzyp_local_check_iso"] = now_iso
    meta["wzyp_local_check_summary"] = summary
    store.save_json(str(data_dir / "offers.json"), updated)
    store.save_json(str(data_dir / "meta.json"), meta)
    log(f"完成：核实到 {answered}/{len(targets)}，结果 {events}")
    return summary


def git_push(repo_root, log=print):
    def git(*args):
        log("+ git " + " ".join(args))
        r = subprocess.run(["git", *args], cwd=repo_root, text=True,
                           capture_output=True, encoding="utf-8", errors="replace")
        if r.stdout.strip():
            log(r.stdout.strip())
        if r.returncode != 0:
            if r.stderr.strip():
                log(r.stderr.strip())
            raise SystemExit(f"git {' '.join(args)} 失败（退出码 {r.returncode}），已停止，未强推。")
        return r.stdout
    git("add", "data/offers.json", "data/meta.json")
    r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_root)
    if r.returncode == 0:
        log("数据没变化，不用提交。")
        return
    today = datetime.now(store.CN_TZ).date().isoformat()
    git("commit", "-m", f"chore: wzyp local stock check {today}")
    git("-c", "core.editor=true", "pull", "--rebase", "origin", "main")
    git("push", "origin", "main")
    log("已推送，站点几分钟内更新。")


def main(argv=None):
    ap = argparse.ArgumentParser(description="wzyp 本机库存核验（国内电脑直连跑）")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--dry-run", action="store_true", help="只列出要查的商品，不发请求不写文件")
    ap.add_argument("--limit", type=int, default=None, help="只查前 N 条（试跑用）")
    ap.add_argument("--interval", type=float, default=1.0, help="每条间隔秒数，默认 1")
    ap.add_argument("--push", action="store_true", help="核验完自动 commit 并 push（只提交 data 两个文件）")
    a = ap.parse_args(argv)
    if a.push and not a.dry_run:
        # 先同步远端，避免基于旧数据核验、推送时冲突
        r = subprocess.run(["git", "-c", "core.editor=true", "pull", "--rebase", "origin", "main"],
                           text=True, capture_output=True, encoding="utf-8", errors="replace")
        print((r.stdout or "").strip())
        if r.returncode != 0:
            print((r.stderr or "").strip())
            print("git pull 失败，先处理冲突再跑，已停止。")
            return 2
    res = run(data_dir=a.data_dir, interval=a.interval, dry_run=a.dry_run, limit=a.limit)
    if res.get("aborted"):
        return 2
    if a.push and not a.dry_run:
        git_push(pathlib.Path.cwd())
    elif not a.dry_run:
        print("数据已写到 data/。推送：git add data/offers.json data/meta.json 后 commit + pull --rebase + push，"
              "或下次直接加 --push 一条命令搞定。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
