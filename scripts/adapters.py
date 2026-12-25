"""五源适配器：lxml.html 解析公开目录/报价列表。

逐字 vs 站点专用（控制器 Round 4 校正，勿再笼统称“逐字”）：
  * 逐字（brief Step 5 公共助手，lxml.html）：abs_url / parse_price / guess_line / guess_type / make_offer。
    所有报价构造一律经 make_offer（内部调 guess_line/guess_type）；默认类型带 notes="类型待人工核对"。
  * 站点专用（非逐字，依真实 fixture 校准的内部文本工具）：clean、JIAYL_* 正则选择器、
    ai_melody 公开目录 JSON 解析、AI_MELODY_SKIP/AI_TITLE_KEYWORDS 范围过滤、JIAYL_PERIPHERAL 防御。

现实可达性（2026-12-25 实测，详见 task-4-report.md）：
  jiayl      200，公开比价页；仅采集 #obl 参与排名的报价并逐条核验商家端库存，
             排除 #exl「不参与排名的报价」（缺货/超期未核验/费用未知/更贵重复 SKU）。
  ai_melody  异次元发卡：公开目录 API /user/api/index/commodity?categoryId=0 提供价格与库存；
             商品真实详情页为 /item/<id>（剔除已售罄/停售/隐藏项）。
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
import linkcheck

# ============== 公共助手（brief Step 5 逐字为基础；Round 5 控制器授权扩展见各注释） ==============
def abs_url(base, href):
    return urljoin(base, href or "")

def parse_price(text):
    m = re.search(r"(\d+(?:\.\d+)?)", (text or "").replace(",", ""))
    return (float(m.group(1)) if m else 0.0), ("" if m else "价格见源站")

def guess_line(title):
    t = title.lower()
    # Round 5 授权扩展（超出逐字 brief）：中文别名 反重力→antigravity、别名 gpt→chatgpt。
    # Task 9 brief 批准扩展（沿用 Round 5 antigravity/gpt 先例）：codex→chatgpt（Codex 属 OpenAI）。
    for key, kw in (("gemini", "gemini"), ("gemini", "google ai"), ("chatgpt", "chatgpt"), ("chatgpt", "gpt"), ("chatgpt", "codex"),
                    ("claude", "claude"), ("antigravity", "antigravity"), ("antigravity", "反重力"),
                    ("cursor", "cursor"), ("grok", "grok"), ("midjourney", "midjourney"), ("api_relay", "api")):
        if kw in t: return key
    return "other"

def guess_type(text):
    t = (text or "").lower()
    # Round 5 授权扩展：finished_account 增「母号」（团队版/企业版母号归成品账号）。
    for key, kws in (("finished_account", ("成品号", "成品", "独享号", "母号")),
                     ("shared_account", ("合租", "共享", "拼车", "车位", "家庭组")),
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

# ---- jiayl 选择器（lxml DOM，2026-12-25 按线上 DOM 重构）----
# 页面结构：#obl 为「参与排名」报价列表（div.ofr，赞助推广行为 div.ofr.spo 且链接 /advertise）；
#   #exl（位于 <details class="ex">「不参与排名的报价」折叠块内）为 div.exr，含 缺货 / 超过有效期未核验 /
#   费用未知 / 仅限新客 / 同店同档更贵的 SKU——一律不得收录。
# 行内字段：标题 p.otl[@title]；价格 span.pr-v（到手价数字）+ span.comp（标价/手续费说明）；
#   时长 span.t-br（「未写时长」归 unknown）；标签 span.t-mute/t-high（如「新店」）；
#   商家链接 a[href^="/merchants/"] b；购买直达链接 a[href^="/go/"]（缺 /go/ 链接的行不上架）。
JIAYL_DELIVERY = "商家提供成品账号"
JIAYL_BAD_STATUS = ("缺货", "售罄", "补货", "超过有效期", "未核验", "费用未知", "仅限新客", "同店同档更贵")
JIAYL_GOLINK_RE = r"/go/\d+"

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


def _span_texts(el, cls_name):
    return [clean(s.text_content()) for s in el.xpath(
        './/span[contains(concat(" ", normalize-space(@class), " "), " '
        + cls_name + ' ")]') if clean(s.text_content())]


def jiayl(text, base):
    """价引力比价页：仅抽取 #obl 参与排名、带 /go/ 购买链接、无排除状态标签的报价。

    商家端「商品是否存在 / 是否有货」由 scripts/stockcheck.py 在采集阶段逐条核验；
    纯解析层保证不混入 #exl 排除区、赞助位、缺货/超期未核验/费用未知行，且 source_url 绝不回退为分类页 URL。
    """
    if not (text or "").strip():
        return []
    try:
        doc = LH.fromstring(text)
    except Exception:
        return []
    offers = []
    default_line = _jiayl_default_line(base)
    for obl in doc.xpath('//*[@id="obl"]'):
        for el in obl.xpath('.//div[contains(concat(" ", normalize-space(@class), " "), " ofr ")]'):
            cls_tokens = (el.get("class") or "").split()
            if "spo" in cls_tokens or el.xpath('.//a[contains(@href, "/advertise")]'):
                continue
            go_hrefs = [h.strip() for h in el.xpath('.//a[starts-with(@href, "/go/")]/@href')
                        if re.fullmatch(JIAYL_GOLINK_RE, h.strip())]
            if not go_hrefs:
                continue  # 无直达商品链接（如「补货提醒」按钮），不上架

            # 状态/标签徽章（排除时长 t-br）与按钮文案检查
            badge_texts = []
            for s in el.xpath('.//span[contains(concat(" ", normalize-space(@class), " "), " t-mute ")'
                              ' or contains(concat(" ", normalize-space(@class), " "), " t-high ")'
                              ' or contains(concat(" ", normalize-space(@class), " "), " t-warn ")]'):
                t = clean(s.text_content())
                if t:
                    badge_texts.append(t)
            cta_texts = [clean(a.text_content()) for a in el.xpath('.//a[starts-with(@href, "/go/")]')]
            check_blob = " ".join(badge_texts + cta_texts)
            if any(bad in check_blob for bad in JIAYL_BAD_STATUS):
                continue

            titles = el.xpath('.//p[contains(concat(" ", normalize-space(@class), " "), " otl ")]/@title')
            if not titles:
                titles = [p.text_content() for p in el.xpath(
                    './/p[contains(concat(" ", normalize-space(@class), " "), " otl ")]')]
            title = clean(html.unescape(titles[0])) if titles else ""
            if not title or JIAYL_PERIPHERAL.search(title):
                continue

            prv = _span_texts(el, "pr-v")
            if prv:
                price, price_note = parse_price(" ".join(prv))
            else:
                prn = [clean(n.text_content()) for n in el.xpath(
                    './/span[contains(concat(" ", normalize-space(@class), " "), " pr-n ")]')]
                price, price_note = parse_price(" ".join(prn))
            if price <= 0 or price_note == "价格见源站":
                continue  # 价格/费用不明不上架
            comp = " ".join(_span_texts(el, "comp"))
            if comp:
                price_note = comp

            sellers = [clean(t) for t in el.xpath('.//a[contains(@href, "/merchants/")]//b/text()') if clean(t)]
            if not sellers:
                sellers = [clean(b.text_content()) for b in el.xpath('.//b') if clean(b.text_content())]
            seller = sellers[0] if sellers else ""

            durs = [d for d in _span_texts(el, "t-br") if d != "未写时长"]
            duration = durs[0] if durs else "unknown"

            url = abs_url(base, go_hrefs[0])
            o = make_offer(title, price, price_note, url, "comparison", default_line=default_line,
                           seller=seller, duration=duration)
            o["delivery"] = JIAYL_DELIVERY
            keep_tags = list(dict.fromkeys(badge_texts))
            if keep_tags:
                o["tags"] = keep_tags
                o["notes"] = " ".join(keep_tags)
            offers.append(o)
    return offers


AI_MELODY_OUT_STOCK_TEXT = ("已售罄", "缺货", "售罄")


def _melody_deal_type(title, tag_str):
    """按 异次元发卡 标题与 tags 判断交付类型（优先级：成品 > 卡密/CDK > 直充 > 账号/普号）。"""
    tl = (title or "").lower()
    ts = (tag_str or "").lower()
    if any(k in (title or "") for k in ("成品号", "成品", "独享号", "母号")) or "成品" in ts:
        return "finished_account", "商家提供成品账号"
    if re.search(r"cdk|卡密|卡券|兑换码", tl):
        return "card_key", "卡密/CDK 自助交付"
    if any(k in (title or "") for k in ("直充", "代充", "充值", "代开通", "官方订阅")) or "充值" in ts:
        return "recharge", "商家直充/代充"
    if any(k in (title or "") for k in ("账号", "普号")) or "账号" in ts:
        return "finished_account", "商家提供成品账号"
    guessed = guess_type(title + " " + (tag_str or ""))
    if guessed:
        return guessed, "见商品页说明"
    return "card_key", "见商品页说明"


def ai_melody(text, base):
    """April-Melody-AI（异次元发卡 shop）：公开目录 API 解析，剔除缺货/停售/隐藏项并生成真实 /item/<id> 链接。

    注意：源站商品页 URL 是 https://<host>/item/<id>（服务端渲染 200、title 与商品一致），
    绝不使用旧版猜测的 #commodity-<id> 哈希（点击只会落在首页而非该商品）。
    stock_state=0 或 stock='已售罄'、status=0（停售）、hide=1（隐藏）、无 id 的商品不上架。
    """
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
        iid = it.get("id")
        if iid in (None, ""):
            continue
        # 缺货 / 停售 / 隐藏 一律不上架（兼容测试 fixture 中未显式给出 stock_state 的项）
        stock = clean(str(it.get("stock") or ""))
        if it.get("stock_state") == 0 or it.get("status") == 0 or it.get("hide") == 1 \
                or stock in AI_MELODY_OUT_STOCK_TEXT:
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
        if price <= 0:
            continue
        url = f"{origin}/item/{iid}"
        tag_list = it.get("tags_list") or ([t.strip() for t in tags.split(",") if t.strip()] if tags else [])
        tag_str = " ".join(tag_list) if tag_list else str(tags)
        dt, delivery = _melody_deal_type(title, tag_str)
        o = make_offer(title, price, price_note, url, "shop", tags=tag_list)
        o["deal_type"] = dt
        o["delivery"] = delivery
        # 不展示内部开发备注「类型待人工核对」，只展示真实的库存状态
        o["notes"] = f"库存:{stock}" if stock else ""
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


# ============== Task 9 Discovery Wave：4 个纯解析适配器（无网络、无副作用；空/畸形→[]） ==============
# aiapiprice 周边/非 AI 品类黑名单（brief：邮箱/接码/Apple ID/社交/虚拟卡/KYC/指纹/IP/Telegram/学生资料等；fix M3 补扫码/代注册）。
# 不用 _ai_related 白名单：aiapiprice 周边行带 AI 品牌名（Claude KYC、OpenAI 接码）会被白名单误留，
# 且 Kiro/Notion 等 AI 工具不在 AI_TITLE_KEYWORDS 会被白名单误剔——故按 brief 用周边黑名单。
# CapCut/剪映（项目 AI_TITLE_KEYWORDS 既定 AI 相关）、中转站额度(API relay)、多模态创作(生成式 AI)、短时号(AI 账号) 保留。
AI_APIPRICE_SKIP = re.compile(
    r"邮箱|接码|验证码|Apple\s*ID|社交|社媒|虚拟卡|KYC|真人认证|人脸|指纹|Telegram|飞机|学生资料|IP\s*代理|扫码|代注册", re.I)

def aiapiprice(text, base_url):
    """AI API Price /channels：SSR 比价表，每品类最低实付价一条。纯解析、无网络。
    title=品类名；price+库存标记取「最低价」列；seller/url 取「最低渠道」列外部店铺链接（仅 http/https）。
    质保最低价是另一条报价 → warranty 留空，仅 notes 透明标注「质保最低」列文本 + 品类详情 abs_url。
    跳过非 AI/周边品类、缺货行、无外部店铺链接行、最低价无数字行（显式 ¥0 保留）。deal_type 经 make_offer→guess_type；risk 由 store.RISK_BY_TYPE 派生。"""
    if not (text or "").strip():
        return []
    try:
        doc = LH.fromstring(text)
    except Exception:
        return []
    offers = []
    for r in doc.xpath("//table//tr"):
        c = r.xpath("./td")
        if len(c) < 9:
            continue
        title = clean(c[0].text_content())
        if not title or AI_APIPRICE_SKIP.search(title):
            continue
        min_text = clean(c[2].text_content())
        stock_text = clean(c[4].text_content())
        if re.search(r"缺货|无货|售罄|库存\s*0", min_text + stock_text):
            continue
        ext = [a for a in c[6].xpath(".//a[@href]") if (a.get("href") or "").startswith(("http://", "https://"))]
        if not ext:
            continue
        url = ext[0].get("href")
        seller = clean(ext[0].text_content())
        price, pnote = parse_price(min_text)
        # Task 9 fix M4：最低价列无数字（pnote=「价格见源站」）→ 跳过该行，不落 price=0.0 污染免费档；
        # 显式 ¥0（pnote 为空）保留。不编造价格。
        if pnote:
            continue
        cat = c[0].xpath(".//a[@href]")
        cat_url = abs_url(base_url, cat[0].get("href")) if cat else base_url
        wmin = clean(c[3].text_content())
        notes = f"质保最低 {wmin} · 详情 {cat_url}"
        tags = ["现货"] if ("有货" in min_text or "有货" in stock_text) else []
        offers.append(make_offer(title, price, pnote, url, "comparison",
                                 seller=seller, tags=tags, notes=notes, warranty=""))
    return offers


def gpthubs(text, base_url):
    """GPTHubs /mirror（镜像卡 article.mp-pass）与 /recharge（shop-compare 比较表）。纯解析、无网络。
    deal_type 按 base_url path（brief 二选一之路径判定）：含 /mirror → mirror_relay，否则 recharge。
    mirror：库存 N 张 → 库存 0 跳过、tags[现货]、notes「库存 N 件·源站口径」；排除页内 Plus 交叉推销。
    recharge：比较表中有购买链接且价格可解析的行（Pro500「客服报价」无链接跳过）；无库存数据不编造现货。"""
    if not (text or "").strip():
        return []
    try:
        doc = LH.fromstring(text)
    except Exception:
        return []
    offers = []
    if "/mirror" in urlsplit(base_url).path:
        for art in doc.xpath("//article[contains(@class,'mp-pass')]"):
            buy = art.xpath(".//a[starts-with(@href,'/buy/')]")
            if not buy:
                continue
            title = ""
            lid = art.get("aria-labelledby")
            if lid:
                tel = doc.xpath(f"//*[@id='{lid}']")
                if tel:
                    title = clean(tel[0].text_content())
            if not title:
                h = art.xpath(".//h1|.//h2|.//h3|.//h4")
                title = clean(h[0].text_content()) if h else ""
            if not title:
                continue
            pe = art.xpath(".//strong[contains(text(),'¥') or contains(text(),'￥')]")
            price, pnote = parse_price(clean(pe[0].text_content()) if pe else "")
            se = art.xpath(".//span[contains(text(),'库存')]")
            stock_n = None
            if se:
                m = re.search(r"库存\s*(\d+)", clean(se[0].text_content()))
                if m:
                    stock_n = int(m.group(1))
            if stock_n == 0:
                continue
            url = abs_url(base_url, buy[0].get("href"))
            tags = ["现货"] if stock_n else []
            notes = f"库存 {stock_n} 件·源站口径" if stock_n is not None else "源站口径"
            offers.append(make_offer(title, price, pnote, url, "shop",
                                     deal_type="mirror_relay", tags=tags, notes=notes))
    else:
        for tr in doc.xpath("//table[contains(@class,'shop-compare')]//tr"):
            cells = tr.xpath("./th|./td")
            if len(cells) < 3:
                continue
            buy = cells[0].xpath(".//a[starts-with(@href,'/buy/')]")
            if not buy:
                continue
            name = clean(cells[0].text_content())
            price, pnote = parse_price(clean(cells[2].text_content()))
            if not name or pnote:
                continue
            url = abs_url(base_url, buy[0].get("href"))
            way = clean(cells[3].text_content()) if len(cells) > 3 else ""
            notes = f"{way}·源站口径" if way else "源站口径"
            offers.append(make_offer(f"ChatGPT {name} 代充", price, pnote, url, "shop",
                                     deal_type="recharge", tags=[], notes=notes))
    return offers


def mygpt(text, base_url):
    """MY-GPT /plans（catalog-card：Go/Plus/Pro 三档 + Codex 额度入口）与 /gemini（gm-plan 三档）。
    纯解析、无网络。deal_type=recharge；warranty=「充值失败全额退款」（站方明示，gemini 页作「没开通成功全额退款」）；
    notes「直充本人账号·不动密码·无自动续费」。套餐卡为按钮无独立链接 → url=页面 url；
    Codex 额度入口有 /codex-credits 链接 → url=该链接，价格「¥98 起」为起始价（多档在源站 /codex-credits）。"""
    if not (text or "").strip():
        return []
    try:
        doc = LH.fromstring(text)
    except Exception:
        return []
    offers = []
    for art in doc.xpath("//article[contains(@class,'catalog-card') or contains(@class,'gm-plan')]"):
        h2 = art.xpath(".//h2")
        if not h2:
            continue
        base_title = clean(h2[0].text_content())
        if not base_title:
            continue
        tiers = art.xpath(".//fieldset[contains(@class,'tier-picker')]//label")
        if tiers:
            for lab in tiers:
                ne = lab.xpath(".//span[not(@class)]")
                tier = clean(ne[0].text_content()) if ne else ""
                se = lab.xpath(".//strong[contains(text(),'¥') or contains(text(),'￥')]")
                price, pnote = parse_price(clean(se[0].text_content()) if se else "")
                offers.append(make_offer(f"{base_title} {tier}".strip(), price, pnote, base_url, "shop",
                                         deal_type="recharge", tags=[], warranty="充值失败全额退款",
                                         notes="直充本人账号·不动密码·无自动续费"))
        else:
            se = art.xpath(".//div[contains(@class,'catalog-price') or contains(@class,'gm-price')]"
                           "//strong[contains(text(),'¥') or contains(text(),'￥')]")
            if not se:
                se = art.xpath(".//strong[contains(text(),'¥') or contains(text(),'￥')]")
            price, pnote = parse_price(clean(se[0].text_content()) if se else "")
            offers.append(make_offer(base_title, price, pnote, base_url, "shop",
                                     deal_type="recharge", tags=[], warranty="充值失败全额退款",
                                     notes="直充本人账号·不动密码·无自动续费"))
    for a in doc.xpath("//a[contains(@class,'plans-destination-credits')]"):
        h2 = a.xpath(".//h2")
        if not h2:
            continue
        p = a.xpath(".//p")
        ptxt = clean(p[0].text_content()) if p else ""
        m = re.search(r"[¥￥]\s*(\d+(?:\.\d+)?)", ptxt)  # 「¥98 起」取 ¥ 后价格，非点数 250/500…
        price, pnote = (float(m.group(1)), "") if m else parse_price(ptxt)
        offers.append(make_offer(clean(h2[0].text_content()), price, pnote, abs_url(base_url, a.get("href")),
                                 "shop", deal_type="recharge", tags=[], warranty="充值失败全额退款",
                                 notes="直充本人账号·不动密码·无自动续费 · ¥98 起，多档见源站"))
    return offers


def xychai(text, base_url):
    """XYAI /pricing：每 (档位 x-plan-title, 卡型 x-period) 一条。纯解析、无网络。
    title=f"XYAI {档位} {卡型}"；deal_type=mirror_relay（镜像，risk high 由 store.RISK_BY_TYPE 派生）；
    url=「去入口站购买」abs（允许重复 url，不同标题→不同 id）。无库存数据 → 不编造现货标签；
    上游旧入口路径（如 /subscribe）经 linkcheck.normalize_source_url 规范到 /pastel/# 哈希路由；
     notes「额度/规则以入口站为准；售后按问题时长补偿，不保整号」。"""
    if not (text or "").strip():
        return []
    try:
        doc = LH.fromstring(text)
    except Exception:
        return []
    offers = []
    for art in doc.xpath("//article[contains(@class,'x-plan')]"):
        te = art.xpath(".//*[contains(@class,'x-plan-title')]")
        buy = art.xpath(".//a[contains(@class,'x-plan-buy')]")
        if not te or not buy:
            continue
        tier = clean(te[0].text_content())
        url = linkcheck.normalize_source_url(abs_url(base_url, buy[0].get("href")))
        for li in art.xpath(".//li[.//*[contains(@class,'x-period')]]"):
            pe = li.xpath(".//*[contains(@class,'x-period')]")
            xe = li.xpath(".//*[contains(@class,'x-price')]")
            if not pe or not xe:
                continue
            price, pnote = parse_price(clean(xe[0].text_content()))
            title = f"XYAI {tier} {clean(pe[0].text_content())}"
            offers.append(make_offer(title, price, pnote, url, "shop", deal_type="mirror_relay", tags=[],
                                     notes="额度/规则以入口站为准；售后按问题时长补偿，不保整号"))
    return offers

REGISTRY = {"jiayl": jiayl, "parity": parity, "ai_melody": ai_melody,
            "suzhe": suzhe, "hh8_public": hh8_public,
            "aiapiprice": aiapiprice, "gpthubs": gpthubs, "mygpt": mygpt, "xychai": xychai}
