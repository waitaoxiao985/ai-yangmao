"""五源适配器：把真实抓取的公开页面解析为 raw offer list（字段见 Task 2）。

每个函数签名 fn(text, base) -> list[dict]。text 为 collect.fetch 抓到的文档，
base 为源站 URL（用于 urljoin 绝对化链接）。只解析公开目录，不登录、不绕过付费墙。

现实可达性（2026-12-25 实测，详见 task-4-report.md）：
  jiayl      200，公开比价页，189 条 Gemini Pro 成品号报价 → 正常解析。
  ai_melody  首页为 JS 壳；公开目录经 /user/api/index/commodity?categoryId=0 提供（含价格）→ 解析该 JSON。
  parity     robots.txt 对 * 全站 Disallow: / → 不采集，返回 []（live 记 robots 失败）。
  suzhe      /store 与首页均 Cloudflare 403 挑战 → 无公开目录，返回 []（live 记 403 失败）。
  hh8        TLS 握手被切断（UNEXPECTED_EOF，直连/代理均失败）→ 无公开内容，返回 []（live 记 URLError）。
"""
import re, html, json, urllib.parse

# ---- 公共 helpers（Task 4 brief Step 5，逐字）----
def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
def price_cny(s):
    m = re.search(r"(\d+(?:\.\d+)?)", (s or "").replace(",", ""))
    return float(m.group(1)) if m else None
def abs_url(base, href): return urllib.parse.urljoin(base, href or "")

# ---- jiayl 选择器（依据 tests/fixtures/jiayl.html，2026-12-25 抓取，200，590429 bytes）----
# 证据片段：每条报价以商家链接开头 `<a href="/merchants/16688"><b>小北Ai</b></a>`；
#   标题 `<p class="otl" title="【自营】反重力已封禁Gemini pro …">`；
#   价格 `<div class="pr"><span class="pr-n">¥38.50</span></div>`（精选行嵌套
#   `<span class="pr-n">¥<span class="pr-v">48.40</span></span><small></small>`）；
#   时长 `<span class="t t-br">3 个月</span>` / `未写时长`；
#   状态 `<span class="t t-mute">缺货</span>` / `<span class="t t-high">超过有效期未核验</span>`；
#   购买跳转 `<a class="pp cta" href="/go/2498" …>`；
#   站点自分类 `data-fav-name="小北Ai · Gemini Pro · 成品号"`（卖家·产品·类型）。
# 锚点：¥38.50 / 小北Ai / 交付"商家提供成品账号"（页头 facts `<b>商家提供成品账号</b>`）。
JIAYL_ROW_SPLIT = r'(?=<a href="/merchants/)'
JIAYL_SELLER    = r'<b>([^<]*)</b>'
JIAYL_TITLE     = r'<p class="otl" title="([^"]*)"'
JIAYL_PRICE     = r'class="pr-n">(.*?)</span>'          # 取到第一个 </span>，去标签后兼容嵌套 pr-v
JIAYL_DURATION  = r'<span class="t t-br">([^<]*)</span>'
JIAYL_STATUS    = r'<span class="t t-(?:mute|high)">([^<]*)</span>'
JIAYL_GOLINK    = r'href="(/go/\d+)"'
JIAYL_FAVNAME   = r'data-fav-name="([^"]*)"'
JIAYL_COMP      = r'<span class="comp">(.*?)</span>'
JIAYL_DELIVERY  = "商家提供成品账号"                      # 页头 facts 交付方式（成品号页通用）

# ---- ai_melody 选择器（依据 tests/fixtures/ai_melody.html = 公开目录 API JSON）----
# 首页 https://ai-melody.shop/ 是 JS 壳（表格"正在加载商品列表…"），真实公开目录由
#   /user/api/index/commodity?categoryId=0 返回：{"code":200,"data":[{…}]}。
# 证据片段：{"id":46,"name":"Claude pro【官方直充｜月卡…】","price":"142.00","user_price":"142.00",
#   "category":{"id":14,"name":"Claude"},"tags":"官方充值","delivery_way":0,"stock":"一般",…}；
#   {"id":513,"name":"🔥Gemini正规充值pro1个月成品账号…","price":"92.00","category":{"name":"谷歌会员"},…}。
AI_MELODY_LIST_KEY = "data"

# 范围合规（控制器 fix-round-2，见 task-4-report.md CORRECTION）：跳过周边/养号类非 AI 订阅条目。
# 接码/扫码/kyc/验证码/代注册 便利批量注册账号；邮箱/周边/实物 属非订阅周边 —— 均超出「AI 订阅羊毛」范围。
# 命中 title 或 tags 即跳过；仅保留 AI 订阅/卡密/直充/账号类商品。
AI_MELODY_SKIP = re.compile(r"接码|扫码|kyc|KYC|验证码|代注册|邮箱|周边|实物")

# 收录口径=AI 相关商品（控制器 round-3 范围裁定）：非 AI 商品（YouTube 卡密、Office、Canva、网盘会员等）
# 即便 line=other 也超出范围。保留条件：猜测 line 属下列 AI 产品线，或 title 命中 AI_TITLE_KEYWORDS（忽略大小写）。
AI_LINES = {"gemini", "chatgpt", "claude", "antigravity", "cursor", "grok", "midjourney", "api_relay"}
AI_TITLE_KEYWORDS = ("AI", "人工智能", "大模型", "GPT", "Gemini", "Claude", "Copilot", "Midjourney",
                     "Sora", "Runway", "Pika", "Kling", "可灵", "CapCut", "剪映", "muse", "Suno",
                     "Udio", "ElevenLabs", "Stable Diffusion", "Comfy", "LoRA", "绘画", "视频生成",
                     "语音合成", "Antigravity", "Cursor", "Grok")

def _ai_related(title, line):
    if line in AI_LINES:
        return True
    t = (title or "").lower()
    for kw in AI_TITLE_KEYWORDS:
        k = kw.lower()
        if k == "ai":
            if re.search(r"\bai\b", t):  # “AI”按整词匹配，避免 Gmail/email 等误命中
                return True
        elif k in t:
            return True
    return False

# 产品/类目 → line（store.LINES）。名称中的明确产品词优先，其次类目。
def _line_from_name(name, cat=""):
    n = (name or "").lower()
    if "gemini" in n: return "gemini"
    if "claude" in n: return "claude"
    if "chatgpt" in n or "gpt" in n or "codex" in n: return "chatgpt"
    if "grok" in n: return "grok"
    if "cursor" in n: return "cursor"
    if "midjourney" in n: return "midjourney"
    if "antigravity" in n or "反重力" in (name or ""): return "antigravity"
    c = (cat or "").lower()
    if "claude" in c: return "claude"
    if "gpt" in c or "chatgpt" in c: return "chatgpt"
    if "谷歌会员" in (cat or "") or "gemini" in c: return "gemini"
    if "grok" in c: return "grok"
    if "cursor" in c: return "cursor"
    if "midjourney" in c: return "midjourney"
    return "other"

# 类型词 → deal_type（store.DEAL_TYPES）。成品号优先于直充（收到的是成品账号）。
def _deal_from_text(name, tags=""):
    s = (name or "") + " " + (tags or "")
    if any(k in s for k in ("合租", "共享", "车位")): return "shared_account"
    if any(k in s for k in ("成品账号", "成品号", "普号", "母号")): return "finished_account"
    if any(k in s for k in ("CDK", "cdk", "卡密", "兑换码", "激活码")): return "card_key"
    if any(k in s for k in ("官方充值", "直充", "代充值", "代开通", "代充", "充值")): return "recharge"
    if any(k in s for k in ("邮箱", "Gmail", "gmail")): return "finished_account"
    return "card_key"   # 卡密自助站兜底（周边/接码/认证类服务按卡密自助交付归类）

# jiayl 站点自分类（data-fav-name 第 3 段）→ deal_type
_JIAYL_TYPE_DEAL = {"成品号": "finished_account", "直充": "recharge", "共享席位": "shared_account",
                    "合租": "shared_account", "兑换码": "card_key", "卡密": "card_key"}


def jiayl(text, base):
    """价引力比价页：按商家链接切块，逐条抽取真实报价（全部为 Gemini Pro 成品号）。"""
    offers = []
    chunks = [c for c in re.split(JIAYL_ROW_SPLIT, text or "") if c.startswith('<a href="/merchants/')]
    for c in chunks:
        title_m = re.search(JIAYL_TITLE, c)
        price_m = re.search(JIAYL_PRICE, c, re.S)
        if not title_m or not price_m:
            continue
        title = clean(html.unescape(title_m.group(1)))
        price = price_cny(re.sub(r"<[^>]+>", "", price_m.group(1)))
        if not title or price is None:
            continue
        seller_m = re.search(JIAYL_SELLER, c)
        seller = clean(html.unescape(seller_m.group(1))) if seller_m else ""
        # 站点自分类：卖家 · 产品 · 类型
        line, deal = "gemini", "finished_account"
        fav_m = re.search(JIAYL_FAVNAME, c)
        if fav_m:
            parts = [p.strip() for p in html.unescape(fav_m.group(1)).split("·")]
            if len(parts) >= 2:
                line = _line_from_name(parts[1])
            if len(parts) >= 3:
                deal = _JIAYL_TYPE_DEAL.get(parts[2], "finished_account")
        # 收录口径：仅保留 AI 相关商品（本页全部为 Gemini 成品号，此为防御性过滤）。
        if not _ai_related(title, line):
            continue
        dur_m = re.search(JIAYL_DURATION, c)
        duration = clean(dur_m.group(1)) if dur_m else "unknown"
        if duration in ("未写时长", ""):
            duration = "unknown"
        status_m = re.search(JIAYL_STATUS, c)
        status = clean(status_m.group(1)) if status_m else ""
        go_m = re.search(JIAYL_GOLINK, c)
        source_url = abs_url(base, go_m.group(1)) if go_m else base
        comp_m = re.search(JIAYL_COMP, c, re.S)
        price_note = clean(comp_m.group(1)) if comp_m else ""
        o = dict(title=title, line=line, deal_type=deal, price_cny=price,
                 source_url=source_url, seller=seller, duration=duration,
                 delivery=JIAYL_DELIVERY, price_note=price_note)
        if status:
            o["notes"] = status
            if "缺货" in status:
                o["tags"] = ["缺货"]
        offers.append(o)
    return offers


def ai_melody(text, base):
    """April-Melody-AI：解析公开目录 API JSON（categoryId=0）；跳过接码/kyc/邮箱等周边（AI_MELODY_SKIP）。"""
    try:
        payload = json.loads(text)
    except (ValueError, TypeError):
        return []
    if not isinstance(payload, dict) or payload.get("code") != 200:
        return []
    items = payload.get(AI_MELODY_LIST_KEY) or []
    split = urllib.parse.urlsplit(base)
    origin = f"{split.scheme}://{split.netloc}"
    offers = []
    for it in items:
        if not isinstance(it, dict):
            continue
        title = clean(it.get("name", ""))
        price = price_cny(str(it.get("user_price") or it.get("price") or ""))
        if not title or price is None:
            continue
        cat = (it.get("category") or {}).get("name", "")
        tags = it.get("tags", "") or ""
        # 范围合规：跳过周边/养号类非订阅条目（接码/kyc/邮箱 等，见 AI_MELODY_SKIP）。
        if AI_MELODY_SKIP.search(title) or AI_MELODY_SKIP.search(tags):
            continue
        line = _line_from_name(it.get("name", ""), cat)
        # 收录口径：跳过非 AI 商品（YouTube/Office/Canva 等，见 AI_TITLE_KEYWORDS）。
        if not _ai_related(title, line):
            continue
        deal = _deal_from_text(it.get("name", ""), tags)
        tag_list = it.get("tags_list") or ([t.strip() for t in tags.split(",") if t.strip()] if tags else [])
        o = dict(title=title, line=line, deal_type=deal, price_cny=price,
                 source_url=f"{origin}/#commodity-{it.get('id')}",
                 tags=tag_list)
        stock = clean(str(it.get("stock") or ""))
        if stock:
            o["notes"] = f"库存:{stock}"
        offers.append(o)
    return offers


def parity(text, base):
    """Parity 目录：robots.txt 对 * 全站 Disallow: /（见 tests/fixtures/parity.html）。

    遵守 robots，不抓取其目录页；无公开可采目录 → 返回 []。live collect 会因
    robots_allowed=False 记本源失败（error="robots"）。不猜选择器、不伪造报价。
    """
    return []


def suzhe(text, base):
    """苏哲AI：/store 与首页均返回 Cloudflare 403 挑战（见 tests/fixtures/suzhe.html）。

    无公开目录可达（不登录、不绕过挑战）→ 返回 []。live collect 抓取 /store 得
    HTTPError 403，记本源失败（隔离）。若日后出现公开目录 URL，再据实补选择器。
    """
    return []


def hh8_public(text, base):
    """hh8：登录墙源，且当前 TLS 握手被切断（UNEXPECTED_EOF，直连/代理均失败）。

    无公开内容可解析（见 tests/fixtures/hh8.html 的抓取失败说明）→ 返回 []。
    live collect 抓取得 URLError，记本源失败（隔离）。仅公开部分原则不变。
    """
    return []


REGISTRY = {"jiayl": jiayl, "parity": parity, "ai_melody": ai_melody,
            "suzhe": suzhe, "hh8_public": hh8_public}
