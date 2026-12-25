"""五源适配器：lxml.html 解析公开目录/报价列表。

逐字 vs 站点专用（控制器 Round 4 校正，勿再笼统称“逐字”）：
  * 逐字（brief Step 5 公共助手，lxml.html）：abs_url / parse_price / guess_line / guess_type / make_offer。
    所有报价构造一律经 make_offer（内部调 guess_line/guess_type）；默认类型带 notes="类型待人工核对"。
  * 站点专用（非逐字，依真实 fixture 校准的内部文本工具）：clean、JIAYL_* 正则选择器、
    ai_melody 公开目录 JSON 解析、AI_MELODY_SKIP/AI_TITLE_KEYWORDS 范围过滤、JIAYL_PERIPHERAL 防御。

现实可达性（2026-12-25 实测，详见 task-4-report.md）：
  jiayl      200，公开比价页，189 条 Gemini Pro 成品号报价 → 正常解析。
  ai_melody  首页为 JS 壳；公开目录经 /user/api/index/commodity?categoryId=0 提供（含价格）→ 解析该 JSON。
  parity     robots.txt 对 * 全站 Disallow: / → 不采集，返回 []（live 记 robots 失败）。
  suzhe      /store 与首页 / 均 Cloudflare 403 挑战（2026-12-25 探测）→ 无公开目录，返回 []。
  hh8        TLS 握手被切断（UNEXPECTED_EOF，直连/代理均失败）→ 无公开内容，返回 []。
"""
import re
import html
import json
from urllib.parse import urljoin, urlsplit
from lxml import html as LH
import store

# ============== 公共助手（brief Step 5 逐字为基础；Round 5 控制器授权扩展见各注释） ==============
def abs_url(base, href):
    return urljoin(base, href or "")

def parse_price(text):
    m = re.search(r"(\d+(?:\.\d+)?)", (text or "").replace(",", ""))
    return (float(m.group(1)) if m else 0.0), ("" if m else "价格见源站")

def guess_line(title):
    t = title.lower()
    # Round 5 授权扩展（超出逐字 brief）：中文别名 反重力→antigravity、别名 gpt→chatgpt。
    for key, kw in (("gemini", "gemini"), ("chatgpt", "chatgpt"), ("chatgpt", "gpt"), ("claude", "claude"),
                    ("antigravity", "antigravity"), ("antigravity", "反重力"), ("cursor", "cursor"), ("grok", "grok"),
                    ("midjourney", "midjourney"), ("api_relay", "api")):
        if kw in t: return key
    return "other"

def guess_type(text):
    t = (text or "").lower()
    # Round 5 授权扩展：finished_account 增「母号」（团队版/企业版母号归成品账号）。
    for key, kws in (("finished_account", ("成品号", "成品", "独享号", "母号")),
                     ("shared_account", ("合租", "共享")),
                     ("mirror_relay", ("镜像", "relay", "中转")),
                     ("recharge", ("直充", "代充", "充值")),
                     ("card_key", ("卡密", "卡券", "兑换码")),
                     ("official_trial", ("免费试用", "试用", "免费")),
                     ("official_discount", ("教育", "学生", "优惠", "地区价")),
                     ("promo_code", ("促销码", "优惠码"))):
        if any(k in t for k in kws): return key
    # Round 5 授权扩展：团队版/企业版 与 号/母号 组合归 finished_account（仅在上列未命中时）。
    if ("团队版" in t or "企业版" in t) and "号" in t:
        return "finished_account"
    return None

def make_offer(title, price, price_note, url, kind, default_line=None, **kw):
    dt = guess_type(title + " " + kw.get("delivery", ""))
    defaulted = dt is None
    if defaulted:
        dt = "card_key" if kind == "shop" else "finished_account"
    line = guess_line(title)
    # Round 5 授权扩展：标题判为 other 且提供页面语境 default_line 时，用语境线（修复误归 other）。
    if line == "other" and default_line:
        line = default_line
    o = dict(title=store.norm_title(title), line=line, deal_type=dt,
             price_cny=price, price_note=price_note, source_url=url,
             notes="类型待人工核对" if defaulted else "")
    o.update(kw)
    return o
# =================== 公共助手逐字结束 ===================

# ---- 站点专用内部文本工具（非逐字）----
def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

# ---- jiayl 选择器（依据 tests/fixtures/jiayl.html，2026-12-25 抓取，200，590442 bytes）----
# 证据：每条报价以商家链接开头 `<a href="/merchants/16688"><b>小北Ai</b></a>`；标题 `<p class="otl" title="…">`；
#   价格 `<div class="pr"><span class="pr-n">¥38.50</span></div>`（精选行嵌套 `<span class="pr-v">48.40</span>`）；
#   时长 `<span class="t t-br">3 个月</span>`/`未写时长`；状态 `<span class="t t-mute">缺货</span>`/`t-high 超过有效期未核验`；
#   购买跳转 `<a … href="/go/2498">`；页头 facts `<b>商家提供成品账号</b>`。锚点 ¥38.50 / 小北Ai。
JIAYL_ROW_SPLIT = r'(?=<a href="/merchants/)'
JIAYL_SELLER    = r'<b>([^<]*)</b>'
JIAYL_TITLE     = r'<p class="otl" title="([^"]*)"'
JIAYL_PRICE     = r'class="pr-n">(.*?)</span>'          # 取首个 </span>，去标签后兼容嵌套 pr-v
JIAYL_DURATION  = r'<span class="t t-br">([^<]*)</span>'
JIAYL_STATUS    = r'<span class="t t-(?:mute|high)">([^<]*)</span>'
JIAYL_GOLINK    = r'href="(/go/\d+)"'
JIAYL_COMP      = r'<span class="comp">(.*?)</span>'
JIAYL_DELIVERY  = "商家提供成品账号"                      # 页头 facts 交付事实（lxml 提取，兜底常量）

# jiayl 防御（Round 4 Minor1）：仅当“标题本身是周边服务”才跳过（接码/扫码服务/kyc/代注册/邮箱售卖）。
# 标题 merely 提及 扫码验证/邮箱 是账号交付属性（AI 账号），保留——故不用宽泛的 AI_MELODY_SKIP。
JIAYL_PERIPHERAL = re.compile(r"接码|扫码服务|kyc|KYC|代注册|邮箱售卖")

# ---- ai_melody 选择器（依据 tests/fixtures/ai_melody.html = 公开目录 API JSON）----
# 首页 https://ai-melody.shop/ 是 JS 壳（表格"正在加载商品列表…"），真实公开目录由
#   /user/api/index/commodity?categoryId=0 返回 {"code":200,"data":[{…}]}。
# 证据：{"id":46,"name":"Claude pro【官方直充｜月卡…】","price":"142.00","category":{"name":"Claude"},"tags":"官方充值",…}。
AI_MELODY_LIST_KEY = "data"

# 范围合规（Round 2）：跳过周边/养号类非 AI 订阅条目（接码/扫码/kyc/验证码/代注册 便利批量注册；邮箱/周边/实物 非订阅周边）。
AI_MELODY_SKIP = re.compile(r"接码|扫码|kyc|KYC|验证码|代注册|邮箱|周边|实物")

# 收录口径=AI 相关商品（Round 3）：非 AI（YouTube/Office/Canva/网盘会员等）即便 line=other 也超范围。
# 保留条件：line∈AI_LINES 或 title 命中 AI_TITLE_KEYWORDS（忽略大小写；"AI" 按整词避免 Gmail/email 误命中）。
AI_LINES = {"gemini", "chatgpt", "claude", "antigravity", "cursor", "grok", "midjourney", "api_relay"}
AI_TITLE_KEYWORDS = ("AI", "人工智能", "大模型", "GPT", "Gemini", "Claude", "Copilot", "Midjourney",
                     "Sora", "Runway", "Pika", "Kling", "可灵", "CapCut", "剪映", "muse", "Suno",
                     "Udio", "ElevenLabs", "Stable Diffusion", "Comfy", "LoRA", "绘画", "视频生成",
                     "语音合成", "Antigravity", "反重力", "Cursor", "Grok")  # Round 5 增「反重力」（GPT 已含）

def _ai_related(title, line):
    if line in AI_LINES:
        return True
    t = (title or "").lower()
    for kw in AI_TITLE_KEYWORDS:
        k = kw.lower()
        if k == "ai":
            if re.search(r"\bai\b", t):
                return True
        elif k in t:
            return True
    return False


def _jiayl_default_line(base):
    # Round 5：页面语境线（URL slug）——gemini-pro→gemini 等；覆盖标题判 other 的误归（修复 18 条）。
    path = urlsplit(base).path.lower()
    for kw, line in (("gemini", "gemini"), ("antigravity", "antigravity"),
                     ("claude", "claude"), ("chatgpt", "chatgpt")):
        if kw in path:
            return line
    return None


def jiayl(text, base):
    """价引力比价页（comparison）：lxml 解析 + 校准正则逐条抽取，经 make_offer 构造。"""
    doc = LH.fromstring(text or "")
    # lxml 提取页头交付事实（brief Step 5 doc=LH.fromstring）；兜底常量。
    delivery_page = JIAYL_DELIVERY
    for b in doc.xpath("//b/text()"):
        if "成品账号" in b:
            delivery_page = b
            break
    offers = []
    default_line = _jiayl_default_line(base)  # Round 5 页面语境线
    # 站点专用抽取：按商家链接切块（内部文本工具，非 brief 逐字）。
    chunks = [c for c in re.split(JIAYL_ROW_SPLIT, text or "") if c.startswith('<a href="/merchants/')]
    for c in chunks:
        title_m = re.search(JIAYL_TITLE, c)
        price_m = re.search(JIAYL_PRICE, c, re.S)
        if not title_m or not price_m:
            continue
        title = clean(html.unescape(title_m.group(1)))
        if not title or JIAYL_PERIPHERAL.search(title):
            continue
        price, price_note = parse_price(re.sub(r"<[^>]+>", "", price_m.group(1)))
        seller_m = re.search(JIAYL_SELLER, c)
        seller = clean(html.unescape(seller_m.group(1))) if seller_m else ""
        dur_m = re.search(JIAYL_DURATION, c)
        duration = clean(dur_m.group(1)) if dur_m else "unknown"
        if duration in ("未写时长", ""):
            duration = "unknown"
        status_m = re.search(JIAYL_STATUS, c)
        status = clean(status_m.group(1)) if status_m else ""
        go_m = re.search(JIAYL_GOLINK, c)
        url = abs_url(base, go_m.group(1)) if go_m else base
        comp_m = re.search(JIAYL_COMP, c, re.S)
        if comp_m:
            comp = clean(comp_m.group(1))
            if comp:
                price_note = (price_note + " " + comp).strip()
        # 不传 delivery 给 make_offer：jiayl 行内无逐条交付文本，类型由标题判定（保留 official_trial/默认类型）。
        o = make_offer(title, price, price_note, url, "comparison", default_line=default_line,
                       seller=seller, duration=duration)
        o["delivery"] = delivery_page  # 页面级交付事实（make_offer 已按标题定型，此处置字段不影响类型）
        if status:
            o["notes"] = (o["notes"] + " " + status).strip()
            tags = list(o.get("tags") or [])
            if "缺货" in status and "缺货" not in tags:
                tags.append("缺货")
            if status not in tags:
                tags.append(status)
            o["tags"] = tags
        offers.append(o)
    return offers


def ai_melody(text, base):
    """April-Melody-AI（shop）：解析公开目录 API JSON；周边/AI 口径过滤后经 make_offer 构造。"""
    try:
        payload = json.loads(text)
    except (ValueError, TypeError):
        return []
    if not isinstance(payload, dict) or payload.get("code") != 200:
        return []
    items = payload.get(AI_MELODY_LIST_KEY) or []
    split = urlsplit(base)
    origin = f"{split.scheme}://{split.netloc}"
    offers = []
    for it in items:
        if not isinstance(it, dict):
            continue
        title = clean(it.get("name", ""))
        if not title:
            continue
        tags = it.get("tags", "") or ""
        if AI_MELODY_SKIP.search(title) or AI_MELODY_SKIP.search(tags):
            continue
        if not _ai_related(title, guess_line(title)):
            continue
        price, price_note = parse_price(str(it.get("user_price") or it.get("price") or ""))
        url = f"{origin}/#commodity-{it.get('id')}"
        tag_list = it.get("tags_list") or ([t.strip() for t in tags.split(",") if t.strip()] if tags else [])
        o = make_offer(title, price, price_note, url, "shop", tags=tag_list)
        stock = clean(str(it.get("stock") or ""))
        if stock:
            o["notes"] = (o["notes"] + " 库存:" + stock).strip()
        offers.append(o)
    return offers


def parity(text, base):
    """Parity 目录：robots.txt 对 * 全站 Disallow: /（见 tests/fixtures/parity.html）。

    遵守 robots，不抓取其目录页；无公开可采目录 → 返回 []。live collect 因 robots_allowed=False
    记本源失败（error="robots"）。不猜选择器、不伪造报价。
    """
    return []


def suzhe(text, base):
    """苏哲AI：探测路径 /store 与首页 / 均 Cloudflare 403 挑战（2026-12-25，见 tests/fixtures/suzhe.html）。

    无公开目录可达（不登录、不绕过挑战）→ 返回 []。live collect 抓 /store 得 HTTPError 403，
    记本源失败（隔离）。若日后出现公开目录 URL，再据实补选择器。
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
