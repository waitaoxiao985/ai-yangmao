"""静态站点生成器：纯 Python 标准库，无第三方依赖。

读取 data/{offers,sources,meta}.json，生成 site/ 下的静态页面：
index.html、c/<line>.html、c/<type>.html（仅有非归档 offer 的枚举）、
sources.html、updates.html、about.html，并复制 assets/ 与全量 data/offers.json。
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
KIND_LABELS = {"comparison": "比价站", "shop": "卡网/商店", "login_walled": "登录墙"}
BAND_OPTIONS = [("free", "免费"), ("le10", "≤¥10"), ("le50", "≤¥50"),
                ("le100", "≤¥100"), ("gt100", ">¥100")]
SORT_OPTIONS = [("updated", "最近更新"), ("price_asc", "价格从低到高"),
                ("price_desc", "价格从高到低")]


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


def card_html(o, source_names=None):
    """服务端卡片，结构与 app.js card() 对齐。"""
    source_names = source_names or {}
    cls = "card"
    if o.get("status") == "stale":
        cls += " stale"
    if o.get("status") == "archived":
        cls += " archived"
    badges = [
        f'<span class="badge line">{esc(store.LINE_LABELS.get(o.get("line"), o.get("line", "")))}</span>',
        f'<span class="badge type">{esc(store.TYPE_LABELS.get(o.get("deal_type"), o.get("deal_type", "")))}</span>',
        f'<span class="badge risk {esc(o.get("risk", ""))}">{esc(store.RISK_LABELS.get(o.get("risk"), o.get("risk", "")))}</span>',
    ]
    if o.get("status") == "stale":
        badges.append('<span class="badge stale">疑似下架</span>')
    if o.get("status") == "archived":
        badges.append('<span class="badge archived">已归档</span>')
    note = (f'<p class="risk-note">{esc(store.HIGH_RISK_NOTE)}</p>'
            if o.get("risk") == "high" else "")
    pn = o.get("price_note") or ""
    pn_html = f' <span class="price-note">{esc(pn)}</span>' if pn else ""
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in o.get("tags", []))
    tags_html = f'<p class="tags">{tags}</p>' if tags else ""
    notes = o.get("notes") or ""
    notes_html = f'<p class="notes muted">{esc(notes)}</p>' if notes else ""
    src = o.get("source", "")
    src_name = source_names.get(src, src)
    return (
        f'<article class="{cls}">'
        f'<div class="badges">{"".join(badges)}</div>'
        f'{note}'
        f'<h3 class="title">{link(o.get("source_url"), o.get("title", ""))}</h3>'
        f'<p class="price">{esc(price_text(o.get("price_cny", 0)))}{pn_html}</p>'
        '<ul class="meta">'
        f'<li>卖家：{esc(o.get("seller") or "—")}</li>'
        f'<li>质保：{esc(o.get("warranty") or "未注明")}</li>'
        f'<li>时效：{esc(o.get("duration") or "unknown")}</li>'
        f'<li>交付：{esc(o.get("delivery") or "—")}</li>'
        '</ul>'
        f'{tags_html}'
        f'{notes_html}'
        '<div class="card-foot">'
        f'<span>来源：{link(o.get("source_url"), src_name)}</span>'
        f'<span class="muted">更新 {esc(o.get("last_seen", ""))}</span>'
        '</div></article>'
    )


def select_html(sid, options, selected="", all_label="全部"):
    opts = []
    if all_label is not None:
        opts.append(f'<option value="">{esc(all_label)}</option>')
    for val, label in options:
        sel = " selected" if val == selected else ""
        opts.append(f'<option value="{esc(val)}"{sel}>{esc(label)}</option>')
    return f'<select id="{sid}">{"".join(opts)}</select>'


def filters_html(line="", deal_type=""):
    """所有筛选控件必须在同一个容器里（app.js 给 #q 的父元素加 sticky）。"""
    line_opts = [(k, store.LINE_LABELS[k]) for k in store.LINES]
    type_opts = [(k, store.TYPE_LABELS[k]) for k in store.DEAL_TYPES]
    risk_opts = [(k, store.RISK_LABELS[k]) for k in ("low", "medium", "high")]
    return (
        '<div class="filters">'
        '<input type="search" id="q" placeholder="搜索标题/卖家/标签…">'
        + select_html("line", line_opts, line)
        + select_html("type", type_opts, deal_type)
        + select_html("risk", risk_opts)
        + select_html("band", BAND_OPTIONS)
        + select_html("sort", SORT_OPTIONS, "updated", all_label=None)
        + '<label class="chk"><input type="checkbox" id="archived"> 显示归档</label>'
        '</div>'
    )


def page(title, body, prefix="", body_attrs="", meta=None):
    cat_href = "#categories" if not prefix else f"{prefix}index.html#categories"
    collect_ts = (meta or {}).get("last_collect_iso") or "尚未采集"
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{esc(title)}</title>\n'
        f'<link rel="stylesheet" href="{prefix}assets/style.css">\n'
        '</head>\n'
        f'<body{body_attrs}>\n'
        '<header>\n'
        f'<h1><a href="{prefix}index.html">AI 羊毛站</a></h1>\n'
        '<nav>'
        f'<a href="{prefix}index.html">首页</a>'
        f'<a href="{prefix}sources.html">来源</a>'
        f'<a href="{prefix}updates.html">更新</a>'
        f'<a href="{prefix}about.html">关于</a>'
        f'<a href="{cat_href}">分类索引</a>'
        '</nav>\n</header>\n'
        f'{body}\n'
        '<footer>\n'
        f'<p>{esc(store.DISCLAIMER)}</p>\n'
        f'<p>数据规则：{store.STALE_DAYS} 天未复核标记“疑似下架”，'
        f'{store.ARCHIVE_DAYS} 天未复核自动归档；价格历史最多保留 {store.HISTORY_CAP} 条。</p>\n'
        f'<p>数据更新于 {esc(collect_ts)}</p>\n'
        '</footer>\n'
        f'<script type="module" src="{prefix}assets/app.js"></script>\n'
        '</body>\n</html>\n'
    )


def list_body(offers, source_names, line="", deal_type=""):
    visible = sort_updated([o for o in offers if o.get("status") != "archived"])
    cards = "".join(card_html(o, source_names) for o in visible)
    inner = cards if cards else f'<p class="empty">{esc(EMPTY_TEXT)}</p>'
    return (
        filters_html(line, deal_type)
        + f'<p id="count">共 {len(visible)} 条</p>'
        + f'<main id="list">{inner}</main>'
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
    parts = ['<section id="categories" class="categories">', '<h2>分类索引</h2>']
    if not lines and not types:
        parts.append('<p class="empty">暂无分类：还没有收录任何报价。</p>')
    else:
        for heading, items in (("产品线", lines), ("羊毛类型", types)):
            if not items:
                continue
            parts.append(f'<h3>{esc(heading)}</h3><ul class="cat-list">')
            for k, lab, n in items:
                parts.append(f'<li><a href="c/{esc(k)}.html">{esc(lab)}（{n}）</a></li>')
            parts.append('</ul>')
    parts.append('</section>')
    return "".join(parts)


def updates_body(offers, meta, source_names=None):
    source_names = source_names or {}
    by_id = {o.get("id"): o for o in offers}
    changes = meta.get("last_changes", {}) if isinstance(meta, dict) else {}
    sections = [("added", "新增"), ("price_changed", "价格变化"), ("revived", "复活")]
    parts = ['<main>', '<h2>最近更新</h2>']
    any_row = False
    for key, label in sections:
        ids = changes.get(key, []) or []
        if not ids:
            continue
        any_row = True
        parts.append(f'<h3>{esc(label)}</h3>')
        parts.append('<table class="tbl"><thead><tr>'
                     '<th>标题</th><th>产品线</th><th>价格</th><th>最近复核</th>'
                     '</tr></thead><tbody>')
        for oid in ids:
            o = by_id.get(oid)
            if o is None:
                parts.append(f'<tr><td>{esc(oid)}</td>'
                             '<td colspan="3" class="muted">（未找到对应 offer）</td></tr>')
                continue
            parts.append(
                '<tr>'
                f'<td>{link(o.get("source_url"), o.get("title", ""))}</td>'
                f'<td>{esc(store.LINE_LABELS.get(o.get("line"), o.get("line", "")))}</td>'
                f'<td>{esc(price_text(o.get("price_cny", 0)))}</td>'
                f'<td>{esc(o.get("last_seen", ""))}</td>'
                '</tr>'
            )
        parts.append('</tbody></table>')
    stale = sort_updated([o for o in offers if o.get("status") == "stale"])
    if stale:
        any_row = True
        parts.append('<h3>疑似下架</h3>')
        parts.append('<table class="tbl"><thead><tr>'
                     '<th>标题</th><th>来源</th><th>最近复核</th>'
                     '</tr></thead><tbody>')
        for o in stale:
            src = o.get("source", "")
            parts.append(
                '<tr>'
                f'<td>{link(o.get("source_url"), o.get("title", ""))}</td>'
                f'<td>{esc(source_names.get(src, src))}</td>'
                f'<td>{esc(o.get("last_seen", ""))}</td>'
                '</tr>'
            )
        parts.append('</tbody></table>')
    if not any_row:
        parts.append(f'<p class="empty">暂无更新记录。</p>')
    parts.append('</main>')
    return "".join(parts)


def sources_body(sources):
    parts = ['<main>', '<h2>数据来源</h2>']
    if not sources:
        parts.append('<p class="empty">暂无来源。</p>')
    else:
        parts.append('<table class="tbl"><thead><tr>'
                     '<th>名称</th><th>类型</th><th>层级</th><th>最近成功抓取</th><th>备注</th>'
                     '</tr></thead><tbody>')
        for s in sources:
            kind = s.get("kind", "")
            parts.append(
                '<tr>'
                f'<td>{link(s.get("url"), s.get("name") or s.get("key", ""))}</td>'
                f'<td>{esc(KIND_LABELS.get(kind, kind))}</td>'
                f'<td>{esc(s.get("tier", ""))}</td>'
                f'<td>{esc(s.get("last_success") or "—")}</td>'
                f'<td>{esc(s.get("note", ""))}</td>'
                '</tr>'
            )
        parts.append('</tbody></table>')
    parts.append('</main>')
    return "".join(parts)


def about_body():
    risks = "".join(f'<li><strong>{esc(v)}</strong>：{esc(store.RISK_LABELS[k])}</li>'
                    for k, v in (("low", "低"), ("medium", "中"), ("high", "高")))
    line_items = "".join(f'<li>{esc(k)}：{esc(store.LINE_LABELS[k])}</li>' for k in store.LINES)
    type_items = "".join(f'<li>{esc(k)}：{esc(store.TYPE_LABELS[k])}</li>' for k in store.DEAL_TYPES)
    risk_items = "".join(f'<li>{esc(k)}：{esc(store.RISK_LABELS[k])}</li>'
                         for k in ("low", "medium", "high"))
    band_items = "".join(f'<li>{esc(k)}：{esc(lab)}</li>' for k, lab in BAND_OPTIONS)
    return (
        '<main>'
        '<h2>关于本站</h2>'
        '<p>本站是一个静态的 AI 优惠信息聚合页：只收集公开报价，点击后跳转源站交易。'
        '无需注册、无账号体系；不销售、不收款、不代发账号。</p>'
        f'<p class="risk-note">{esc(store.HIGH_RISK_NOTE)}</p>'
        '<h3>风险徽章说明</h3>'
        f'<ul>{risks}</ul>'
        '<h3>分类口径</h3>'
        '<p>每条 offer 按四个维度归类：</p>'
        '<h4>产品线（line）</h4>'
        f'<ul>{line_items}</ul>'
        '<h4>羊毛类型（deal_type）</h4>'
        f'<ul>{type_items}</ul>'
        '<h4>风险（risk）</h4>'
        f'<ul>{risk_items}</ul>'
        '<h4>价格区间（price band）</h4>'
        f'<ul>{band_items}</ul>'
        '<h3>采集礼仪</h3>'
        '<p>采集仅访问公开页面，遵守 robots.txt，请求限速≥2s，不登录、不绕过付费墙；'
        '单个来源失败只影响该来源，不影响整站更新。</p>'
        '<p>采集使用模拟浏览器 User-Agent 以通过源站 bot 过滤；仅抓取公开页面，遵守 robots.txt，不登录、不绕付费墙。</p>'
        '<h3>数据规则</h3>'
        f'<p>每日复核来源；{store.STALE_DAYS} 天未复核的 offer 标记“疑似下架”，'
        f'{store.ARCHIVE_DAYS} 天未复核自动归档（可勾选“显示归档”查看）。'
        f'每条 offer 最多保留最近 {store.HISTORY_CAP} 次价格记录。</p>'
        f'<p>{esc(store.DISCLAIMER)}</p>'
        '</main>'
    )


def build(data_dir="data", out_dir="site"):
    data_dir = pathlib.Path(data_dir)
    out_dir = pathlib.Path(out_dir)
    offers = store.load_json(data_dir / "offers.json", [])
    sources_doc = store.load_json(data_dir / "sources.json", {"sources": []})
    sources = sources_doc.get("sources", []) if isinstance(sources_doc, dict) else []
    meta = store.load_json(data_dir / "meta.json", {})
    source_names = {s.get("key"): s.get("name") or s.get("key", "") for s in sources}

    out_dir.mkdir(parents=True, exist_ok=True)
    pages = {}

    def emit(rel, content):
        p = out_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        pages[rel] = str(p)

    # 首页（空数据时输出友好空态，不报错）
    emit("index.html", page("AI 羊毛站 · 公开报价聚合",
                            list_body(offers, source_names) + categories_section(offers),
                            meta=meta))

    # 分类页：仅为存在非归档 offer 的枚举生成
    active = [o for o in offers if o.get("status") != "archived"]
    for line in store.LINES:
        subset = [o for o in active if o.get("line") == line]
        if subset:
            label = store.LINE_LABELS[line]
            emit(f"c/{line}.html",
                 page(f"{label} · AI 羊毛站",
                      list_body(subset, source_names, line=line),
                      prefix="../", body_attrs=f' data-line="{esc(line)}"', meta=meta))
    for dt in store.DEAL_TYPES:
        subset = [o for o in active if o.get("deal_type") == dt]
        if subset:
            label = store.TYPE_LABELS[dt]
            emit(f"c/{dt}.html",
                 page(f"{label} · AI 羊毛站",
                      list_body(subset, source_names, deal_type=dt),
                      prefix="../", body_attrs=f' data-type="{esc(dt)}"', meta=meta))

    # 清理已不再有任何非归档 offer 的旧分类页（如 c/official_trial.html），避免增量构建残留死链卡片
    c_dir = out_dir / "c"
    if c_dir.is_dir():
        expected_c = {rel for rel in pages if rel.startswith("c/") and rel.endswith(".html")}
        for old_c in c_dir.glob("*.html"):
            if f"c/{old_c.name}" not in expected_c:
                old_c.unlink()

    emit("sources.html", page("数据来源 · AI 羊毛站", sources_body(sources), meta=meta))
    emit("updates.html", page("最近更新 · AI 羊毛站",
                              updates_body(offers, meta, source_names), meta=meta))
    emit("about.html", page("关于 · AI 羊毛站", about_body(), meta=meta))

    # 前端资源复制
    if ASSETS_DIR.is_dir():
        shutil.copytree(ASSETS_DIR, out_dir / "assets", dirs_exist_ok=True)

    # 全量数据（含 archived），供前端筛选/归档开关使用
    data_out = out_dir / "data"
    data_out.mkdir(parents=True, exist_ok=True)
    (data_out / "offers.json").write_text(
        json.dumps(offers, ensure_ascii=False, indent=1), encoding="utf-8")

    return pages


if __name__ == "__main__":
    pages = build()
    print(f"built {len(pages)} pages -> site/")
    for rel in sorted(pages):
        print(" ", rel)
