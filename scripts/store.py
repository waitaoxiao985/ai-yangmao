"""数据层：枚举、去重、价格历史、stale 规则、JSON 原子读写。"""
import hashlib, json, os, re, tempfile
from datetime import date, datetime, timedelta, timezone

CN_TZ = timezone(timedelta(hours=8))
LINES = ["gemini", "chatgpt", "claude", "antigravity", "cursor", "grok", "midjourney", "api_relay", "other"]
DEAL_TYPES = ["official_trial", "official_discount", "recharge", "card_key",
              "finished_account", "shared_account", "mirror_relay", "promo_code"]
RISK_BY_TYPE = {"official_trial": "low", "official_discount": "low", "recharge": "medium",
                "card_key": "medium", "finished_account": "high", "shared_account": "high",
                "mirror_relay": "high", "promo_code": "low"}
LINE_LABELS = {"gemini": "Gemini", "chatgpt": "ChatGPT", "claude": "Claude",
               "antigravity": "Antigravity", "cursor": "Cursor", "grok": "Grok",
               "midjourney": "Midjourney", "api_relay": "API relay", "other": "其他"}
TYPE_LABELS = {"official_trial": "官方免费试用", "official_discount": "官方优惠/教育/地区价",
               "recharge": "直充", "card_key": "卡密", "finished_account": "成品号",
               "shared_account": "合租", "mirror_relay": "镜像 relay", "promo_code": "促销码"}
RISK_LABELS = {"low": "低风险·官方渠道", "medium": "中风险·依赖商家质保", "high": "高风险·封号/售后/ToS"}
HIGH_RISK_NOTE = "成品号/合租/镜像类存在封号、售后与违反官方条款风险，交易在源站进行，本站不担保。"
DISCLAIMER = ("本站仅聚合公开报价信息并跳转源站交易；不销售、不收款、不代发账号；"
              "与 Google/OpenAI/Anthropic 等官方无关联；价格以源站实时为准；请自行判断风险。")
STALE_DAYS, ARCHIVE_DAYS, HISTORY_CAP = 3, 7, 10

def today_cn(now=None):
    return (now or datetime.now(CN_TZ)).date().isoformat()

def norm_title(t):
    return re.sub(r"\s+", " ", t).strip()

def offer_id(source, url, title):
    return hashlib.sha1(f"{source}|{url}|{norm_title(title)}".encode("utf-8")).hexdigest()[:12]

def price_band(p):
    if p == 0: return "free"
    if p <= 10: return "le10"
    if p <= 50: return "le50"
    if p <= 100: return "le100"
    return "gt100"

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default

def save_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

def upsert_offers(existing, incoming, today):
    by_id = {o["id"]: o for o in existing}
    changes = {"added": [], "price_changed": [], "revived": []}
    for raw in incoming:
        oid = offer_id(raw["source"], raw["source_url"], raw["title"])
        o = by_id.get(oid)
        if o is None:
            o = dict(raw)
            o.update(id=oid, first_seen=today, last_seen=today, status="active",
                     price_history=[{"date": today, "price": raw["price_cny"]}])
            by_id[oid] = o
            changes["added"].append(oid)
        else:
            if o["price_cny"] != raw["price_cny"]:
                hist = o["price_history"]
                if hist and hist[-1]["date"] == today:
                    hist[-1]["price"] = raw["price_cny"]
                else:
                    hist.append({"date": today, "price": raw["price_cny"]})
                o["price_history"] = hist[-HISTORY_CAP:]
                changes["price_changed"].append(oid)
            keep = {k: o[k] for k in ("id", "first_seen", "price_history")}
            o.update(raw); o.update(keep)
            if o.get("unlisted"):
                # 商家接口实锤下架（stock_watch 标记）的商品：聚合页缓存命中不得拉回主列表，
                # 也不误记 revived；只能由 stock_watch 复查确认补货后清除 unlisted 复活
                o["status"] = "archived"
            else:
                if o["status"] != "active":
                    changes["revived"].append(oid)
                o["status"] = "active"
            o["last_seen"] = today
    t = date.fromisoformat(today)
    for o in by_id.values():
        if o.get("unlisted"):
            o["status"] = "archived"
            continue
        age = (t - date.fromisoformat(o["last_seen"])).days
        o["status"] = "archived" if age >= ARCHIVE_DAYS else "stale" if age >= STALE_DAYS else "active"
    for k in changes:
        changes[k] = list(dict.fromkeys(changes[k]))
    return list(by_id.values()), changes
