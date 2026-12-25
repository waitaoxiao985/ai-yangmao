"""静态站点生成器：纯 Python 标准库，无第三方依赖。

读取 data/{offers,sources,meta}.json，生成 site/ 下的静态页面：
index.html、c/<line>.html、c/<type>.html（仅有非归档 offer 的枚举）、
sources.html、updates.html、about.html，并复制 assets/ 与全量 data/offers.json。
首屏仅服务端渲染 PAGE_SIZE 条非归档卡片，其余由前端「查看更多」增量追加。
DISCLAIMER / HIGH_RISK_NOTE / 各标签与 scripts/store.py 逐字一致。
"""
import html
import json
import pathlib
import re
import shutil

import store

ASSETS_DIR = pathlib.Path(__file__).resolve().parent / "assets"
EMPTY_TEXT = "暂无收录的报价。采集恢复后这里会自动更新；可以先看看来源列表与关于页。"
SITE_DESCRIPTION = "AI 订阅羊毛与优惠比价聚合站：每日自动采集 Gemini、ChatGPT、Claude 等公开低价报价，风险分级、库存核验、免注册直达源站。"
KIND_LABELS = {"comparison": "比价站", "shop": "卡网/商店", "login_walled": "登录墙"}
PAGE_SIZE = 30
BAND_OPTIONS = [("free", "免费"), ("le10", "≤¥10"), ("le50", "≤¥50"),
                ("le100", "≤¥100"), ("gt100", ">¥100")]
SORT_OPTIONS = [("updated", "最近更新"), ("price_asc", "价格从低到高"),
                ("price_desc", "价格从高到低"), ("free_first", "免费优先")]

THEME_BOOTSTRAP = (
    '<script>(function(){try{var m=localStorage.getItem("aym_theme")||"auto";'
    'if(m!=="light"&&m!=="dark"&&m!=="auto")m="auto";'
    'var dark=m==="dark"||(m==="auto"&&window.matchMedia&&'
    'window.matchMedia("(prefers-color-scheme: dark)").matches);'
    'var r=document.documentElement;r.setAttribute("data-theme",dark?"dark":"light");'
    'r.setAttribute("data-theme-mode",m);}catch(e){}})();</script>\n'
)

LOGO_SVG = (
    '<svg class="brand-ico" viewBox="0 0 32 32" width="30" height="30" aria-hidden="true">'
    '<rect x="1" y="1" width="30" height="30" rx="9" fill="currentColor"/>'
    '<path d="M9 16.5l6.8-6.8a2 2 0 0 1 1.4-.6H22a2 2 0 0 1 2 2v4.8a2 2 0 0 1-.6 1.4L16.5 24a2 2 0 0 1-2.8 0l-4.7-4.7a2 2 0 0 1 0-2.8z" fill="none" stroke="#fff" stroke-width="2" stroke-linejoin="round"/>'
    '<circle cx="19.5" cy="12.5" r="1.4" fill="#fff"/></svg>'
)
EXT_SVG = (
    '<svg class="ico" viewBox="0 0 20 20" width="14" height="14" fill="none" '
    'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true"><path d="M7 13L13 7M8 7h5v5"/></svg>'
)
SEARCH_SVG = (
    '<svg class="ico search-ico" viewBox="0 0 20 20" width="18" height="18" fill="none" '
    'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">'
    '<circle cx="9" cy="9" r="5.5"/><path d="M13.2 13.2L17 17"/></svg>'
)
STAR_SVG = (
    '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M10 2.8l2.2 4.5 4.9.7-3.5 3.5.8 4.9L10 14.1l-4.4 2.3.8-4.9-3.5-3.5 4.9-.7L10 2.8z"/></svg>'
)
COPY_SVG = (
    '<svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="6.5" y="6.5" width="10" height="10" rx="2"/><path d="M13.5 6.5V4.8a2 2 0 0 0-2-2H4.8a2 2 0 0 0-2 2v6.7a2 2 0 0 0 2 2h1.7"/></svg>'
)
CHEV_SVG = (
    '<svg class="chev" viewBox="0 0 20 20" width="16" height="16" fill="none" '
    'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true"><path d="M5.5 7.5L10 12l4.5-4.5"/></svg>'
)
GRID_SVG = (
    '<svg viewBox="0 0 20 20" width="17" height="17" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="3" y="3" width="5.5" height="5.5" rx="1.2"/><rect x="11.5" y="3" width="5.5" height="5.5" rx="1.2"/>'
    '<rect x="3" y="11.5" width="5.5" height="5.5" rx="1.2"/><rect x="11.5" y="11.5" width="5.5" height="5.5" rx="1.2"/></svg>'
)
LIST_SVG = (
    '<svg viewBox="0 0 20 20" width="17" height="17" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linecap="round" aria-hidden="true">'
    '<path d="M7.5 5h9M7.5 10h9M7.5 15h9"/><circle cx="3.8" cy="5" r="0.9" fill="currentColor"/>'
    '<circle cx="3.8" cy="10" r="0.9" fill="currentColor"/><circle cx="3.8" cy="15" r="0.9" fill="currentColor"/></svg>'
)
SUN_SVG = (
    '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linecap="round" aria-hidden="true">'
    '<circle cx="10" cy="10" r="3.5"/><path d="M10 2v2M10 16v2M2 10h2M16 10h2M4.3 4.3l1.4 1.4M14.3 14.3l1.4 1.4M15.7 4.3l-1.4 1.4M5.7 14.3l-1.4 1.4"/></svg>'
)
AUTO_SVG = (
    '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="3" y="4" width="14" height="10" rx="2"/><path d="M7 17h6"/></svg>'
)
MOON_SVG = (
    '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M16 11.5A6.5 6.5 0 0 1 8.5 4a6.5 6.5 0 1 0 7.5 7.5z"/></svg>'
)


def esc(s):
    """与前端 app.js 的 esc 同口径：& < > " ' 全部转义。"""
    return html.escape(str(s if s is not None else ""), quote=True)


def safe_url(u):
    """仅允许 http/https（与 app.js safeUrl 同口径），其余 scheme 一律置空。"""
    s = str(u if u is not None else "").strip()
    return s if re.match(r"^https?://", s, re.IGNORECASE) else ""


def price_text(p):
    return "免费" if p == 0 else f"¥{float(p):.2f}"


def link(url, text):
    """安全外链：http/https 才生成 <a>，否则输出纯文本。"""
    u = safe_url(url)
    if u:
        return f'<a href="{esc(u)}" target="_blank" rel="noopener noreferrer">{esc(text)}</a>'
    return esc(text)


def sort_updated(offers):
    """与 filter.js sortOffers('updated') 一致：last_seen 降序，同日期价格升序。"""
    by_price = sorted(offers, key=lambda o: o.get("price_cny", 0))
    return sorted(by_price, key=lambda o: o.get("last_seen", ""), reverse=True)


def clean_notes(n):
    """展示层备注清洗（不改数据源）：去裸链接尾巴，粘连多价格的质保串诚实指向源站。"""
    s = str(n or "").strip()
    s = re.sub(r"\s*(?:·\s*)?详情\s*https?://\S+\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*https?://\S+", "", s, flags=re.I).strip(" ·；;")
    if s.startswith("质保最低"):
        return "质保分档报价详见源站说明"
    return s


def stock_card_meta(o):
    """纯字段推导库存行 (cls, main_text, sub_text, title)，与 app.js stockCardMeta 逐字同口径。"""
    kind = o.get("stock_kind") or ""
    ts = o.get("stock_checked_at") or ""
    fmt_ts = f"{ts[5:10]} {ts[11:16]}" if len(ts) >= 16 and "-" in ts else ""
    title_raw = " · ".join(x for x in (o.get("stock_source") or "", ts) if x)
    if kind == "out":
        cls, main = "stock-out", (o.get("stock_text") or "已下架")
    elif not kind:
        cls, main = "stock-listed", "库存尚未核验"
    elif kind == "exact":
        qty = o.get("stock_qty")
        low = isinstance(qty, (int, float)) and qty <= 10
        cls = "stock-low" if low else "stock-exact"
        main = o.get("stock_text") or "源站在售"
    elif kind == "level":
        cls = "stock-low" if o.get("stock_text") == "即将售罄" else "stock-level"
        main = o.get("stock_text") or "源站在售"
    else:
        cls, main = "stock-listed", (o.get("stock_text") or "源站在售")
    if not kind and o.get("stock_attempt_at"):
        main, sub = "库存暂未核实", "网络原因下轮重试"
    elif not kind and not fmt_ts:
        sub = "每 2 小时巡检"
    elif o.get("stock_unverified"):
        sub = f"上次核验 {fmt_ts}" if fmt_ts else "上次核验时间未标"
    else:
        sub = f"核验 {fmt_ts}" if fmt_ts else "每 2 小时巡检"
    return cls, main, sub, title_raw


def stock_row_html(o):
    cls, main, sub, title_raw = stock_card_meta(o)
    return (f'<div class="stock-row {cls}" title="{esc(title_raw)}">'
            f'<span class="stock-main">{esc(main)}</span><span class="stock-sub">{esc(sub)}</span></div>')


def _pos_num(p):
    try:
        f = float(p)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")) or f <= 0:
        return None
    return round(f, 2)


def _money2(p):
    return f"¥{float(p):.2f}"


def price_flag_html(o):
    """纯字段推导价格旗标：源站实时价与挂牌不一致优先提示现价，其次提示源站近期涨/降价。"""
    orig = _pos_num(o.get("price_cny"))
    lp = _pos_num(o.get("live_price"))
    pp = _pos_num(o.get("price_prev"))
    if lp is not None and orig is not None and round(abs(lp - orig), 2) >= 0.01:
        title = f"源站当前售价 {_money2(lp)}，列表挂牌 {_money2(orig)}"
        return f'<span class="price-flag price-diff" title="{esc(title)}">现价 {_money2(lp)}</span>'
    if lp is not None and pp is not None and lp != pp:
        if lp < pp:
            cls, label, title = "price-drop", "源站降价", f"源站价 {_money2(pp)} 降至 {_money2(lp)}"
        else:
            cls, label, title = "price-rise", "源站涨价", f"源站价 {_money2(pp)} 涨至 {_money2(lp)}"
        return f'<span class="price-flag {cls}" title="{esc(title)}">{esc(label)}</span>'
    return ""


PULSE_KIND_LABELS = {"drop": "降价", "rise": "涨价", "delisted": "下架",
                     "restocked": "补货", "low_stock": "库存紧张"}


def pulse_bar_html(meta):
    """首页巡检动态情报条（原生 <details>，无 JS 也可展开；无事件时不渲染）。"""
    recent = (meta or {}).get("stock_watch_recent") if isinstance(meta, dict) else None
    if not isinstance(recent, list) or not recent:
        return ""
    items = [r for r in recent if isinstance(r, dict) and (r.get("title") or r.get("text"))][:6]
    if not items:
        return ""
    first = items[0]
    first_title = str(first.get("title") or "").strip()
    first_text = str(first.get("text") or "").strip()
    summary_txt = f"{first_title} {first_text}".strip() if first_title else first_text
    summary = (
        '<summary><span class="pulse-dot"></span>'
        f'<span class="pulse-title">巡检动态：{esc(summary_txt)}</span>'
        f'<span class="pulse-meta">最近 {len(recent)} 条动态 · 点击展开</span></summary>'
    )
    lis = []
    for r in items:
        k = str(r.get("kind") or "")
        k_cls = k if k in PULSE_KIND_LABELS else "other"
        k_lab = PULSE_KIND_LABELS.get(k, "动态")
        ts = str(r.get("ts") or "")
        t_short = f"{ts[5:10]} {ts[11:16]}" if len(ts) >= 16 else ts
        lis.append(
            '<li>'
            f'<span class="pulse-time">{esc(t_short)}</span>'
            f'<span class="pulse-tag {esc(k_cls)}">{esc(k_lab)}</span>'
            f'<span class="pulse-item-title">{esc(r.get("title") or "")}</span>'
            f'<span class="pulse-item-text">{esc(r.get("text") or "")}</span>'
            '</li>'
        )
    return f'<div class="shell pulse-wrap"><details class="pulse-bar">{summary}<ul class="pulse-list">{"".join(lis)}</ul></details></div>'


def browse_url_for(o):
    """代理 store.browse_url_for，供构建期与测试统一调用。"""
    return store.browse_url_for(o)


def card_html(o, source_names=None):
    """服务端卡片：与 app.js card(o) 逐字符同构（无换行、同字段顺序、同转义口径）。"""
    source_names = source_names or {}
    cls = "card"
    if o.get("status") == "stale":
        cls += " stale"
    if o.get("status") == "archived":
        cls += " archived"
    risk = o.get("risk", "")
    badges = [
        f'<span class="badge line">{esc(store.LINE_LABELS.get(o.get("line"), o.get("line", "")))}</span>',
        f'<span class="badge type">{esc(store.TYPE_LABELS.get(o.get("deal_type"), o.get("deal_type", "")))}</span>',
        f'<span class="badge risk {esc(risk)}">{esc(store.RISK_LABELS.get(risk, risk))}</span>',
    ]
    if o.get("status") == "stale":
        badges.append('<span class="badge stale">疑似下架</span>')
    if o.get("status") == "archived":
        badges.append('<span class="badge archived">已归档</span>')
    pn = (o.get("price_note") or "") or ("最低档价" if o.get("source") == "aiapiprice" else "")
    pn_html = f' <span class="price-note">{esc(pn)}</span>' if pn else ""
    pcls = "price free" if o.get("price_cny", 0) == 0 else "price"
    dur = o.get("duration") or ""
    if dur == "unknown":
        dur = ""
    meta_rows = [
        ("卖家", o.get("seller") or "—"),
        ("质保", o.get("warranty") or "未注明"),
        ("时长", dur or "未注明"),
        ("交付", o.get("delivery") or "—"),
    ]
    meta_html = "".join(
        f'<li><span class="mk">{k}</span><span class="mv">{esc(v)}</span></li>' for k, v in meta_rows
    )
    delist_reason = o.get("delist_reason") or ""
    delist_html = f'<p class="delist-reason">下架原因：{esc(delist_reason)}</p>' if delist_reason else ""
    bu = safe_url(o.get("browse_url"))
    browse_html = f'<a class="src-browse" href="{esc(bu)}" target="_blank" rel="noopener noreferrer">定位套餐</a>' if bu else ""
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in (o.get("tags") or []))
    tags_html = f'<p class="tags">{tags}</p>' if tags else ""
    notes = clean_notes(o.get("notes"))
    notes_html = f'<p class="notes muted">{esc(notes)}</p>' if notes else ""
    note = f'<p class="risk-note">{esc(store.HIGH_RISK_NOTE)}</p>' if risk == "high" else ""
    url = safe_url(o.get("source_url"))
    src = o.get("source", "")
    src_name = source_names.get(src, src)
    cta = (f'<a class="btn-go" href="{esc(url)}" target="_blank" rel="noopener noreferrer">去源站{EXT_SVG}</a>'
           if url else '<span class="btn-go disabled">暂无链接</span>')
    flag_html = price_flag_html(o)
    copy_btn = (
        f'<button type="button" class="btn-copy" data-copy-btn aria-label="复制商品标题" '
        f'title="复制商品标题，去源站后粘贴搜索">{COPY_SVG}</button>'
    )
    return (
        f'<article class="{cls}" data-id="{esc(o.get("id", ""))}">'
        f'<div class="card-top"><div class="badges">{"".join(badges)}</div>'
        f'<div class="top-actions"><span class="badge seen-badge" hidden>已看过</span>'
        f'<button type="button" class="fav-btn" data-fav-btn aria-pressed="false" aria-label="收藏此报价" title="收藏此报价">{STAR_SVG}</button>'
        '</div></div>'
        f'<h3 class="title">{link(o.get("source_url"), o.get("title", ""))}</h3>'
        f'<div class="price-line"><p class="{pcls}">{esc(price_text(o.get("price_cny", 0)))}{pn_html}</p>{flag_html}</div>'
        f'{stock_row_html(o)}{delist_html}'
        f'<ul class="meta">{meta_html}</ul>'
        f'{tags_html}{notes_html}{note}'
        '<div class="card-foot">'
        f'<span class="src"><span class="src-name">来源：{link(o.get("source_url"), src_name)}</span>{browse_html}</span>'
        f'<div class="foot-right">{copy_btn}{cta}</div>'
        '</div></article>'
    )


def select_html(sid, options, selected="", all_label="全部", label=""):
    opts = []
    if all_label is not None:
        opts.append(f'<option value="">{esc(all_label)}</option>')
    for val, text in options:
        sel = " selected" if val == selected else ""
        opts.append(f'<option value="{esc(val)}"{sel}>{esc(text)}</option>')
    aria = f' aria-label="{esc(label)}"' if label else ""
    return f'<select id="{sid}"{aria}>{"".join(opts)}</select>'


def theme_switch_html():
    btn = (
        '<button type="button" class="theme-btn" data-theme-choice="{k}" aria-pressed="{pressed}" '
        'title="{title}">{svg}<span>{label}</span></button>'
    )
    return (
        '<div class="theme-switch" role="group" aria-label="外观主题">'
        + btn.format(k="light", pressed="false", title="浅色模式", svg=SUN_SVG, label="浅色")
        + btn.format(k="auto", pressed="true", title="跟随系统", svg=AUTO_SVG, label="自动")
        + btn.format(k="dark", pressed="false", title="深色模式", svg=MOON_SVG, label="深色")
        + '</div>'
    )


def bento_tiles_html(visible):
    n_le10 = sum(1 for o in visible if (o.get("price_cny") or 0) <= 10)
    n_ver = sum(1 for o in visible if "现货已核" in (o.get("tags") or []))
    n_le50 = sum(1 for o in visible if (o.get("price_cny") or 0) <= 50)
    return (
        '<div class="bento-tiles" aria-label="快捷筛选专区">'
        '<button type="button" class="quick-tile qt-mint" data-quick-band="le10" aria-pressed="false">'
        '<span class="qt-head"><span class="qt-label">10 元以内</span><span class="qt-tag">低价捡漏</span></span>'
        '<span class="qt-value"><span class="qt-num" data-tile-count="le10">' + str(n_le10) + '</span><span class="qt-unit">个报价</span></span>'
        '<span class="qt-hint">小额试用与短期卡，再点一次取消筛选</span></button>'
        '<button type="button" class="quick-tile qt-blue" data-quick-verified="1" aria-pressed="false">'
        '<span class="qt-head"><span class="qt-label">现货已核</span><span class="qt-tag">库存核验</span></span>'
        '<span class="qt-value"><span class="qt-num" data-tile-count="verified">' + str(n_ver) + '</span><span class="qt-unit">个报价</span></span>'
        '<span class="qt-hint">已核验源站在售，减少白跑与缺货</span></button>'
        '<button type="button" class="quick-tile qt-violet" data-quick-band="le50" aria-pressed="false">'
        '<span class="qt-head"><span class="qt-label">50 元以内</span><span class="qt-tag">主流价位</span></span>'
        '<span class="qt-value"><span class="qt-num" data-tile-count="le50">' + str(n_le50) + '</span><span class="qt-unit">个报价</span></span>'
        '<span class="qt-hint">月付主流预算带，一键只看实惠档</span></button>'
        '</div>'
    )


def filters_html(line="", deal_type="", pool=None, prefix=""):
    """Bento 筛选面板：所有控件同容器、有文字标签；分类页隐藏已锁定维度并给兄弟分类导航。"""
    pool = pool or []
    active_pool = [o for o in pool if o.get("status") != "archived"]
    line_opts = [(k, store.LINE_LABELS[k]) for k in store.LINES]
    type_opts = [(k, store.TYPE_LABELS[k]) for k in store.DEAL_TYPES]
    risk_opts = [(k, store.RISK_LABELS[k]) for k in ("low", "medium", "high")]

    line_hidden = " hidden" if line else ""
    type_hidden = " hidden" if deal_type else ""
    crumb = ""
    if line or deal_type:
        label = store.LINE_LABELS.get(line, line) if line else store.TYPE_LABELS.get(deal_type, deal_type)
        crumb = (
            '<div class="cat-crumb"><span class="crumb-label">当前分类</span>'
            f'<strong>{esc(label)}</strong>'
            f'<a href="{prefix}index.html">浏览全站报价</a></div>'
        )

    chips = ['<div class="line-chips" role="group" aria-label="产品线筛选">']
    if not line and not prefix and not deal_type:
        # 首页：内联筛选按钮（不跳页、不产生 href="c/..."）
        chips.append('<button type="button" class="chip active" data-line-chip="" aria-pressed="true">全部</button>')
        for k in store.LINES:
            n = sum(1 for o in active_pool if o.get("line") == k)
            if not n:
                continue
            chips.append(
                f'<button type="button" class="chip" data-line-chip="{esc(k)}" aria-pressed="false">'
                f'{esc(store.LINE_LABELS[k])}<span class="chip-n" data-chip-count="{esc(k)}">{n}</span></button>'
            )
    else:
        # 分类页：兄弟分类跳转链接（仅非空分类）
        base_pool = [o for o in active_pool if not deal_type or o.get("deal_type") == deal_type]
        chips.append(f'<a class="chip" href="{prefix}index.html">全站报价</a>')
        for k in store.LINES:
            n = sum(1 for o in base_pool if o.get("line") == k)
            if not n:
                continue
            cls = "chip active" if k == line else "chip"
            cur = ' aria-current="true"' if k == line else ""
            chips.append(
                f'<a class="{cls}" href="{prefix}c/{esc(k)}.html"{cur}>'
                f'{esc(store.LINE_LABELS[k])}<span class="chip-n">{n}</span></a>'
            )
    chips.append('</div>')

    sort_pills = ['<div class="sort-pills" role="group" aria-label="排序方式">']
    for key, text in SORT_OPTIONS:
        act = " active" if key == "updated" else ""
        pressed = "true" if key == "updated" else "false"
        sort_pills.append(
            f'<button type="button" class="sort-pill{act}" data-sort="{esc(key)}" aria-pressed="{pressed}">{esc(text)}</button>'
        )
    sort_pills.append('</div>')

    return (
        '<section class="filter-panel" aria-label="筛选与排序">'
        '<div class="filters">'
        + crumb
        + '<div class="filter-row filter-row-main">'
        + f'<div class="search-box">{SEARCH_SVG}<input type="search" id="q" placeholder="搜索标题、卖家、标签（如 Gemini）" aria-label="搜索报价"></div>'
        + "".join(sort_pills)
        + f'<div class="view-switch" role="group" aria-label="布局切换">'
          f'<button type="button" class="view-btn active" data-view="grid" aria-pressed="true" aria-label="网格视图" title="网格视图">{GRID_SVG}</button>'
          f'<button type="button" class="view-btn" data-view="list" aria-pressed="false" aria-label="列表视图" title="列表视图">{LIST_SVG}</button>'
          '</div>'
        + '<div class="sr-only"><label for="sort">排序</label>'
        + select_html("sort", SORT_OPTIONS, "updated", all_label=None, label="排序")
        + '</div></div>'
        + '<div class="filter-row filter-row-selects">'
        + f'<div class="field" data-field="line"{line_hidden}><label for="line">产品线</label><div class="sel-wrap">{select_html("line", line_opts, line, "全部产品线")}{CHEV_SVG}</div></div>'
        + f'<div class="field" data-field="type"{type_hidden}><label for="type">羊毛类型</label><div class="sel-wrap">{select_html("type", type_opts, deal_type, "全部类型")}{CHEV_SVG}</div></div>'
        + f'<div class="field" data-field="risk"><label for="risk">风险等级</label><div class="sel-wrap">{select_html("risk", risk_opts, "", "全部风险")}{CHEV_SVG}</div></div>'
        + f'<div class="field" data-field="band"><label for="band">价格区间</label><div class="sel-wrap">{select_html("band", BAND_OPTIONS, "", "全部价格")}{CHEV_SVG}</div></div>'
        + '<label class="chk archived-chk"><input type="checkbox" id="archived"><span>显示归档/已下架</span></label>'
        + '</div>'
        + "".join(chips)
        + '</div></section>'
    )


def list_body(offers, source_names, line="", deal_type="", all_offers=None, prefix="", is_home=False, stock_watch_iso="", meta=None):
    pool = all_offers if all_offers is not None else offers
    visible = sort_updated([o for o in offers if o.get("status") != "archived"])
    first_page = visible[:PAGE_SIZE]
    total = len(visible)
    shown = len(first_page)
    has_more = total > shown
    cards = "".join(card_html(o, source_names) for o in first_page)
    inner = cards if cards else f'<p class="empty">{esc(EMPTY_TEXT)}</p>'

    if line:
        heading = f'{store.LINE_LABELS.get(line, line)} 优惠报价'
        sub = f'当前分类共收录 {total} 个非归档报价，按最近复核时间排序。'
        head_html = (
            f'<div class="page-head"><div class="shell"><h1>{esc(heading)}</h1>'
            f'<p class="page-sub">{esc(sub)}</p></div></div>'
        )
    elif deal_type:
        heading = f'{store.TYPE_LABELS.get(deal_type, deal_type)} 优惠报价'
        sub = f'当前分类共收录 {total} 个非归档报价，按最近复核时间排序。'
        head_html = (
            f'<div class="page-head"><div class="shell"><h1>{esc(heading)}</h1>'
            f'<p class="page-sub">{esc(sub)}</p></div></div>'
        )
    elif is_home:
        head_html = (
            '<div class="hero-strip"><div class="shell hero-inner">'
            '<div class="hero-copy"><h1>AI 订阅优惠，一站看清</h1>'
            '<p class="hero-sub">聚合公开低价渠道，标清风险与库存核验状态，交易跳转源站完成。</p></div>'
            f'<div class="hero-meta"><span class="meta-pill">在售 {total} 条</span>'
            f'<a class="meta-link" href="#categories">按分类浏览</a></div>'
            '</div></div>'
        )
    else:
        head_html = ""

    bar_hidden = "" if has_more else " hidden"
    more_text = f'查看更多（每次 {PAGE_SIZE} 条）' if has_more else '已全部加载'

    names_json = json.dumps(source_names or {}, ensure_ascii=False).replace("<", "\\u003c")
    return (
        head_html
        + '<div class="shell list-shell">'
        + (bento_tiles_html(visible) if is_home else '')
        + filters_html(line, deal_type, pool=pool, prefix=prefix)
        + (pulse_bar_html(meta) if is_home else '')
        + '<div class="results-bar">'
        + '<div class="count-box">'
        + f'<p id="count" class="count" aria-live="polite">共 {total} 条，显示 {shown} 条</p>'
        + f'<span id="stock-freshness" class="stock-freshness">{esc("库存最近巡检 " + stock_watch_iso[5:16].replace("T", " ") if len(stock_watch_iso) >= 16 else "库存状态每 2 小时巡检")}</span>'
        + '</div>'
        + '<div class="results-tools">'
        + '<button type="button" id="share-view" class="btn-ghost" title="复制当前筛选条件的链接，朋友打开看到相同结果">分享筛选</button>'
        + '<label class="chk chk-fav"><input type="checkbox" id="fav-only"><span>只看收藏</span></label>'
        + '<label class="chk chk-seen"><input type="checkbox" id="hide-seen"><span>隐藏已看</span></label>'
        + '<button type="button" id="clear-seen" class="btn-ghost" disabled>清除已看</button>'
        + '<button type="button" id="reset-filters" class="btn-ghost" hidden>重置筛选</button>'
        + '</div></div>'
        + f'<main id="list">{inner}</main>'
        + f'<div class="load-more-bar" id="load-more-bar"{bar_hidden}>'
        + f'<p class="load-status" id="load-status">已显示 {shown} / {total} 条</p>'
        + f'<button type="button" id="load-more" class="btn-load"{"" if has_more else " disabled"}>{more_text}</button>'
        + '</div>'
        + '</div>'
        + f'<script id="source-names" type="application/json">{names_json}</script>'
    )


def categories_section(offers):
    """首页分类索引：列出全部已发出的分类页（产品线/羊毛类型，含计数）。"""
    active = [o for o in offers if o.get("status") != "archived"]
    lines = [(k, store.LINE_LABELS[k], sum(1 for o in active if o.get("line") == k))
             for k in store.LINES]
    types = [(k, store.TYPE_LABELS[k], sum(1 for o in active if o.get("deal_type") == k))
             for k in store.DEAL_TYPES]
    lines = [(k, lab, n) for k, lab, n in lines if n]
    types = [(k, lab, n) for k, lab, n in types if n]
    parts = ['<div class="shell section-wrap"><section id="categories" class="categories">',
             '<div class="section-head"><h2>分类索引</h2><p class="muted">固定链接可收藏，分享直达对应产品线或羊毛类型</p></div>']
    if not lines and not types:
        parts.append('<p class="empty">暂无分类：还没有收录任何报价。</p>')
    else:
        for heading, items in (("产品线", lines), ("羊毛类型", types)):
            if not items:
                continue
            parts.append(f'<h3 class="cat-group-title">{esc(heading)}</h3><ul class="cat-list">')
            for k, lab, n in items:
                parts.append(f'<li><a href="c/{esc(k)}.html">{esc(lab)}（{n}）</a></li>')
            parts.append('</ul>')
    parts.append('</section></div>')
    return "".join(parts)


def _wrap_tables(html_str):
    return html_str.replace('<table class="tbl">', '<div class="table-wrap"><table class="tbl">').replace(
        '</table>', '</table></div>')


def updates_body(offers, meta, source_names=None):
    source_names = source_names or {}
    by_id = {o.get("id"): o for o in offers}
    changes = meta.get("last_changes", {}) if isinstance(meta, dict) else {}
    sections = [("added", "新增"), ("price_changed", "价格变化"), ("revived", "复活")]
    parts = ['<main class="shell page-main prose">', '<div class="page-title"><h1>最近更新</h1>',
             '<p class="muted">每日采集的新增/价格变动与每 2 小时库存巡检记录的下架、补货与价格库存异动</p></div>']
    any_row = False
    for key, label in sections:
        ids = changes.get(key, []) or []
        rows_html = []
        for oid in ids:
            o = by_id.get(oid)
            if o is None:
                continue  # 已被后续清理移除的旧 id 直接跳过，不输出裸哈希
            rows_html.append(
                '<tr>'
                f'<td>{link(o.get("source_url"), o.get("title", ""))}</td>'
                f'<td>{esc(store.LINE_LABELS.get(o.get("line"), o.get("line", "")))}</td>'
                f'<td class="num">{esc(price_text(o.get("price_cny", 0)))}</td>'
                f'<td class="num">{esc(o.get("last_seen", ""))}</td>'
                '</tr>'
            )
        if rows_html:
            any_row = True
            parts.append(f'<section class="info-card"><h2>{esc(label)}</h2>')
            parts.append('<div class="table-wrap"><table class="tbl"><thead><tr>'
                         '<th>标题</th><th>产品线</th><th>价格</th><th>最近复核</th>'
                         '</tr></thead><tbody>')
            parts.extend(rows_html)
            parts.append('</tbody></table></div></section>')

    # 每 2 小时库存巡检记录的事件（下架/补货/价格异动/库存告急）
    recent = meta.get("stock_watch_recent") if isinstance(meta, dict) else None
    if isinstance(recent, list) and recent:
        rrows = []
        for r in recent[:30]:
            if not isinstance(r, dict):
                continue
            k = str(r.get("kind") or "")
            k_lab = PULSE_KIND_LABELS.get(k, "动态")
            ts = str(r.get("ts") or "")
            t_short = f"{ts[5:10]} {ts[11:16]}" if len(ts) >= 16 else ts
            rrows.append(
                '<tr>'
                f'<td class="num">{esc(t_short)}</td>'
                f'<td>{esc(k_lab)}</td>'
                f'<td>{esc(r.get("title") or "")}</td>'
                f'<td>{esc(r.get("text") or "")}</td>'
                '</tr>'
            )
        if rrows:
            any_row = True
            parts.append('<section class="info-card"><h2>库存巡检动态（每 2 小时）</h2>')
            parts.append('<div class="table-wrap"><table class="tbl"><thead><tr>'
                         '<th>时间</th><th>类型</th><th>商品</th><th>说明</th>'
                         '</tr></thead><tbody>')
            parts.extend(rrows)
            parts.append('</tbody></table></div></section>')

    stale = sort_updated([o for o in offers if o.get("status") == "stale"])
    if stale:
        any_row = True
        parts.append('<section class="info-card"><h2>疑似下架</h2>')
        parts.append('<div class="table-wrap"><table class="tbl"><thead><tr>'
                     '<th>标题</th><th>来源</th><th>最近复核</th>'
                     '</tr></thead><tbody>')
        for o in stale:
            src = o.get("source", "")
            parts.append(
                '<tr>'
                f'<td>{link(o.get("source_url"), o.get("title", ""))}</td>'
                f'<td>{esc(source_names.get(src, src))}</td>'
                f'<td class="num">{esc(o.get("last_seen", ""))}</td>'
                '</tr>'
            )
        parts.append('</tbody></table></div></section>')
    if not any_row:
        parts.append('<div class="info-card"><p class="empty">暂无更新记录：近期采集与库存巡检均未发现新增、价格或上下架变动。</p></div>')
    parts.append('</main>')
    return "".join(parts)


def sources_body(sources):
    parts = ['<main class="shell page-main prose">', '<div class="page-title"><h1>数据来源</h1>',
             '<p class="muted">本站聚合的公开比价站、卡网商店与登录墙来源列表</p></div>',
             '<div class="info-card">']
    if not sources:
        parts.append('<p class="empty">暂无来源。</p>')
    else:
        parts.append('<div class="table-wrap"><table class="tbl"><thead><tr>'
                     '<th>名称</th><th>类型</th><th>层级</th><th>最近成功抓取</th><th>备注</th>'
                     '</tr></thead><tbody>')
        for s in sources:
            kind = s.get("kind", "")
            parts.append(
                '<tr>'
                f'<td>{link(s.get("url"), s.get("name") or s.get("key", ""))}</td>'
                f'<td>{esc(KIND_LABELS.get(kind, kind))}</td>'
                f'<td>{esc(s.get("tier", ""))}</td>'
                f'<td class="num">{esc(s.get("last_success") or "—")}</td>'
                f'<td>{esc(s.get("note", ""))}</td>'
                '</tr>'
            )
        parts.append('</tbody></table></div>')
    parts.append('</div></main>')
    return "".join(parts)


def about_body():
    risks = "".join(f'<li><span class="risk-dot {k}"></span><strong>{esc(v)}</strong>：{esc(store.RISK_LABELS[k])}</li>'
                    for k, v in (("low", "低"), ("medium", "中"), ("high", "高")))
    line_items = "".join(f'<li><code>{esc(k)}</code><span>{esc(store.LINE_LABELS[k])}</span></li>' for k in store.LINES)
    type_items = "".join(f'<li><code>{esc(k)}</code><span>{esc(store.TYPE_LABELS[k])}</span></li>' for k in store.DEAL_TYPES)
    risk_items = "".join(f'<li><code>{esc(k)}</code><span>{esc(store.RISK_LABELS[k])}</span></li>'
                         for k in ("low", "medium", "high"))
    band_items = "".join(f'<li><code>{esc(k)}</code><span>{esc(lab)}</span></li>' for k, lab in BAND_OPTIONS)
    return (
        '<main class="shell page-main"><div class="prose">'
        '<div class="page-title"><h1>关于本站</h1><p class="muted">看懂报价口径、风险徽章与采集规则，再决定要不要去源站下单</p></div>'
        '<section class="info-card">'
        '<p>本站是一个静态的 AI 优惠信息聚合页：只收集公开报价，点击后跳转源站交易。'
        '无需注册、无账号体系；不销售、不收款、不代发账号。</p>'
        f'<p class="risk-note">{esc(store.HIGH_RISK_NOTE)}</p>'
        '</section>'
        '<section class="info-card"><h2>风险徽章说明</h2>'
        f'<ul class="risk-list">{risks}</ul></section>'
        '<section class="info-card"><h2>分类口径</h2>'
        '<p>产品线（产品线标签 / <code>line</code>）：</p>'
        f'<ul class="kv-list">{line_items}</ul>'
        '<p>羊毛类型（<code>deal_type</code>）：</p>'
        f'<ul class="kv-list">{type_items}</ul>'
        '<p>风险等级（<code>risk</code>）：</p>'
        f'<ul class="kv-list">{risk_items}</ul>'
        '<p>价格区间（<code>band</code>）：</p>'
        f'<ul class="kv-list">{band_items}</ul></section>'
        '<section class="info-card"><h2>使用小贴士</h2>'
        '<ul class="tips-list">'
        '<li>点过的卡片会自动在本浏览器标记「已看过」并变淡，方便接着挑没看过的；可勾选「隐藏已看」或点「清除已看」。</li>'
        '<li>已看记录只保存在你自己的浏览器本地，不上传服务器；换设备或清理浏览器缓存后会重置。</li>'
        '<li>支持按「价格从低到高 / 从高到低 / 免费优先」一键排序，也可以用「查看更多」每次追加 30 条。按键盘 / 可快速聚焦搜索框，搜索支持「卡密、直充、成品号、合租」等类型词。</li>'
        '<li>卡片右上星标可收藏心仪报价（本地保存），勾选「只看收藏」集中对比；「分享筛选」可复制带当前筛选条件的链接；卡片复制按钮一键复制商品标题，去共享入口页后粘贴搜索直达套餐。</li>'
        '<li>巡检会核对源站实时售价与上次价格：与挂牌价不一致时价格旁亮「现价 ¥xx」，源站近期降价/涨价时亮对应标签。</li>'
        '<li>库存与在架每 2 小时自动巡检：公开件数的写「库存 N 件」（绿色，≤10 件琥珀色提醒）；源站给库存等级的写「库存充足 / 即将售罄」等（蓝色/琥珀色）；源站不公开件数的写「源站在售·未标库存数」（灰色）。</li>'
        '<li>源站明确下架/缺货的商品会立即移入「归档/已下架」并注明原因与核验时间，补货后自动恢复；网络波动未能核实的保留上次结果并标「上次核验」。</li>'
        '<li>右上角可切换浅色、深色或跟随系统主题；卡片右上角可切换网格与紧凑列表布局。</li>'
        '</ul></section>'
        '<section class="info-card"><h2>采集礼仪</h2>'
        '<p>采集仅访问公开页面，遵守 robots.txt，请求限速≥2s，不登录、不绕过付费墙；'
        '单个来源失败只影响该来源，不影响整站更新。</p>'
        '<p>采集使用模拟浏览器 User-Agent 以通过源站 bot 过滤；仅抓取公开页面，遵守 robots.txt，不登录、不绕付费墙。</p>'
        f'<p>超过 {store.STALE_DAYS} 天未复核的报价标记为“疑似下架”，超过 {store.ARCHIVE_DAYS} 天未复核自动归档（可在列表勾选「显示归档」查看）。</p>'
        '</section>'
        f'<section class="info-card"><h2>免责声明</h2><p>{esc(store.DISCLAIMER)}</p></section>'
        '</div></main>'
    )


def page(title, body, prefix="", body_attrs="", meta=None, active=""):
    cat_href = "#categories" if active == "home" else f"{prefix}index.html#categories"
    collect_ts = (meta or {}).get("last_collect_iso") or "尚未采集"
    attrs = (" " + body_attrs.strip()) if body_attrs and body_attrs.strip() else ""
    links = [
        ("home", f"{prefix}index.html", "首页"),
        ("sources", f"{prefix}sources.html", "来源"),
        ("updates", f"{prefix}updates.html", "更新"),
        ("about", f"{prefix}about.html", "关于"),
        ("cat", cat_href, "分类索引"),
    ]
    nav_parts = []
    for k, href, text in links:
        cur = ' class="nav-active" aria-current="page"' if k == active else ""
        nav_parts.append(f'<a href="{esc(href)}"{cur}>{esc(text)}</a>')
    nav = "".join(nav_parts)
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{esc(title)}</title>\n'
        f'<meta name="description" content="{esc(SITE_DESCRIPTION)}">\n'
        f'<meta property="og:title" content="{esc(title)}">\n'
        f'<meta property="og:description" content="{esc(SITE_DESCRIPTION)}">\n'
        '<meta property="og:site_name" content="AI 羊毛站">\n'
        '<meta property="og:type" content="website">\n'
        + THEME_BOOTSTRAP
        + f'<link rel="stylesheet" href="{prefix}assets/style.css">\n'
        '</head>\n'
        f'<body data-prefix="{esc(prefix)}"{attrs}>\n'
        '<header class="site-header"><div class="shell header-inner">'
        f'<a class="brand" href="{prefix}index.html">{LOGO_SVG}<span class="brand-name">AI 羊毛站</span></a>'
        f'<nav class="site-nav" aria-label="主导航">{nav}</nav>'
        + theme_switch_html()
        + '</div></header>\n'
        f'{body}\n'
        '<footer class="site-footer"><div class="shell footer-inner">'
        f'<p class="disclaimer">{esc(store.DISCLAIMER)}</p>\n'
        f'<p>数据规则：{store.STALE_DAYS} 天未复核标记“疑似下架”，'
        f'{store.ARCHIVE_DAYS} 天未复核自动归档；价格历史最多保留 {store.HISTORY_CAP} 条。'
        '库存与在架每 2 小时巡检一次；「已看过」标记仅存储在你的浏览器本地。</p>\n'
        f'<p class="foot-ts">数据更新于 {esc(collect_ts)}</p>\n'
        '</div></footer>\n'
        '<div id="toast" class="toast" role="status" aria-live="polite" hidden></div>\n'
        '<button type="button" id="back-top" class="back-top" aria-label="回到顶部" title="回到顶部" hidden>'
        '<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5-5 5 5"/></svg></button>\n'
        f'<script type="module" src="{prefix}assets/app.js"></script>\n'
        '</body>\n</html>\n'
    )


def build(data_dir="data", out_dir="site"):
    data_dir = pathlib.Path(data_dir)
    out_dir = pathlib.Path(out_dir)
    if (out_dir / "c").is_dir():
        shutil.rmtree(out_dir / "c")
    if (out_dir / "assets").is_dir():
        shutil.rmtree(out_dir / "assets")
    (out_dir / "c").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets").mkdir(parents=True, exist_ok=True)

    raw_offers = store.load_json(data_dir / "offers.json", []) or []
    offers = []
    for o in raw_offers:
        c = dict(o)
        if not c.get("browse_url"):
            bu = store.browse_url_for(c)
            if bu:
                c["browse_url"] = bu
        offers.append(c)
    sources_raw = store.load_json(data_dir / "sources.json", {"sources": []}) or {}
    sources = sources_raw.get("sources", []) if isinstance(sources_raw, dict) else []
    meta = store.load_json(data_dir / "meta.json", {}) or {}
    source_names = {s.get("key"): s.get("name", s.get("key", "")) for s in sources}
    for s in sources:
        k = s.get("key", "")
        if k not in source_names or not source_names[k]:
            source_names[k] = k

    stock_watch_iso = meta.get("last_stock_watch_iso") or ""
    written = []
    idx_body = list_body(offers, source_names, all_offers=offers, prefix="", is_home=True, stock_watch_iso=stock_watch_iso, meta=meta) + categories_section(offers)
    (out_dir / "index.html").write_text(
        page("AI 羊毛站 · 公开报价聚合", idx_body, prefix="", meta=meta, active="home"),
        encoding="utf-8")
    written.append("index.html")

    for dim, values in (("line", store.LINES), ("type", store.DEAL_TYPES)):
        field_key = "line" if dim == "line" else "deal_type"
        for val in values:
            subset = [o for o in offers if o.get(field_key) == val]
            if not any(o.get("status") != "archived" for o in subset):
                continue
            kw = {"line": val} if dim == "line" else {"deal_type": val}
            lab = store.LINE_LABELS[val] if dim == "line" else store.TYPE_LABELS[val]
            body = list_body(subset, source_names, all_offers=offers, prefix="../", stock_watch_iso=stock_watch_iso, **kw)
            rel = f"c/{val}.html"
            attrs = f'data-{dim}="{val}"'
            (out_dir / rel).write_text(
                page(f"{lab} - AI 羊毛站", body, prefix="../", body_attrs=attrs, meta=meta),
                encoding="utf-8")
            written.append(rel)

    (out_dir / "sources.html").write_text(
        page("数据来源 - AI 羊毛站", sources_body(sources), meta=meta, active="sources"), encoding="utf-8")
    written.append("sources.html")
    (out_dir / "updates.html").write_text(
        page("最近更新 - AI 羊毛站", updates_body(offers, meta, source_names), meta=meta, active="updates"), encoding="utf-8")
    written.append("updates.html")
    (out_dir / "about.html").write_text(
        page("关于本站 - AI 羊毛站", about_body(), meta=meta, active="about"), encoding="utf-8")
    written.append("about.html")

    for name in ("style.css", "app.js", "filter.js"):
        shutil.copy2(ASSETS_DIR / name, out_dir / "assets" / name)
    store.save_json(str(out_dir / "data" / "offers.json"), offers)
    return written


if __name__ == "__main__":
    build()
