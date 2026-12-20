# -*- coding: utf-8 -*-
"""完整版日报渲染：在预览版基础上补齐 观点与分歧 / 今天的链接 / 活跃数据 三个板块。

复用 render.py 的主题、装饰、基础 CSS，主题切换与预览版完全一致。
"""

import html as _html

import render as R

EXTRA_CSS = '''
.inner { overflow-wrap:anywhere; }
.ev,.is { overflow-wrap:anywhere; }
.activity-note { background:var(--card); color:var(--text); font-size:10px; padding:8px; margin-bottom:8px; border-radius:6px; }

.editor {
  background:var(--inset); border-left:3px solid var(--accent);
  border-radius:0 8px 8px 0; padding:12px 15px; margin-bottom:20px;
}
.editor .k { font-size:11px; font-weight:800; color:var(--accent); margin-bottom:6px; letter-spacing:.5px; }
.editor p { font-size:12px; line-height:1.82; color:var(--text); }

.row { display:flex; gap:10px; margin-bottom:9px; }
.row .k { flex:0 0 52px; font-size:10.5px; font-weight:700; color:var(--muted); padding-top:2px; line-height:1.65; }
.row .v { flex:1; min-width:0; overflow-wrap:anywhere; font-size:12px; line-height:1.8; color:var(--text); }
.row .v p { margin-bottom:5px; }
.row .v p:last-child { margin-bottom:0; }
.who { color:var(--accent); font-weight:800; }

.concl {
  display:inline-block; font-size:10px; font-weight:700;
  color:var(--tag-text); background:var(--tag-bg);
  padding:1px 7px; border-radius:3px; margin-right:6px; vertical-align:1px;
}
.concl.gray { background:var(--muted); color:var(--card); }

.insight {
  background:var(--card); border:1px solid var(--border);
  border-radius:8px; padding:12px 14px; margin-bottom:9px;
}
.ih { display:flex; align-items:center; gap:7px; margin-bottom:6px; }
.itype {
  font-size:9.5px; font-weight:800; padding:1px 8px; border-radius:3px;
  background:var(--tag-bg); color:var(--tag-text); white-space:nowrap;
}
.itype.risk { background:var(--accent); color:var(--card); }
.itype.warn { background:var(--muted); color:var(--card); }
.it { font-size:12.5px; font-weight:800; color:var(--title); line-height:1.5; }
.ib { font-size:11.5px; line-height:1.75; color:var(--text); margin-top:4px; }
.is { font-size:9.5px; color:var(--faint); margin-top:5px; }

.link {
  display:flex; gap:9px; align-items:flex-start;
  background:var(--card); border:1px solid var(--border);
  border-radius:7px; padding:10px 13px; margin-bottom:7px;
}
.ln {
  flex:0 0 auto; font-size:9.5px; font-weight:800;
  color:var(--tag-text); background:var(--tag-bg);
  padding:1px 6px; border-radius:3px;
}
.lt { min-width:0; overflow-wrap:anywhere; font-size:11.5px; color:var(--text); line-height:1.6; }
.lt i { display:block; font-style:normal; font-size:9.5px; color:var(--faint); margin-top:3px; }

.chartgrid { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
.cbox {
  background:var(--card); border:1px solid var(--border);
  border-radius:9px; padding:12px 12px 9px;
}
.ct { font-size:11px; font-weight:800; color:var(--accent); margin-bottom:10px; letter-spacing:.3px; }
.rank { display:flex; flex-direction:column; gap:6px; }
.rrow { display:flex; align-items:center; gap:5px; }
.rname {
  flex:0 0 84px; font-size:8px; color:var(--muted); text-align:right;
  overflow-wrap:anywhere; white-space:normal;
}
.rbar { flex:1; height:10px; background:var(--inset); border-radius:2px; overflow:hidden; }
.rbar i { display:block; height:100%; background:var(--decor); border-radius:2px; }
.rval { flex:0 0 22px; font-size:8.5px; font-weight:800; color:var(--faint); text-align:right; }
.rrow.top .rname { color:var(--accent); font-weight:800; }
.rrow.top .rbar i { background:var(--accent); }
.rrow.top .rval { color:var(--accent); }

.hbars { display:flex; align-items:flex-end; gap:2px; height:100px; }
.hb { flex:1; display:flex; flex-direction:column; justify-content:flex-end; height:100%; }
.hb i { display:block; width:100%; background:var(--decor); border-radius:1.5px 1.5px 0 0; min-height:2px; opacity:.5; }
.hb.top i { background:var(--accent); opacity:1; }
.hx { display:flex; gap:2px; margin-top:5px; }
.hx span { flex:1; font-size:7px; color:var(--faint); text-align:center; }

.signoff {
  margin:22px 0 0; padding:15px 16px 14px;
  background:var(--card); border:1px solid var(--border);
  border-radius:10px; text-align:center;
}
.signoff .so-motto { font-size:13px; line-height:1.8; font-weight:700; color:var(--title); }
.signoff .so-by { display:inline-block; margin-left:6px; font-size:10px; font-weight:400; color:var(--muted); }
.signoff .so-meta { margin-top:8px; font-size:10.5px; line-height:1.7; color:var(--muted); }
.signoff .so-sep { margin:0 6px; color:var(--faint); }
.signoff + footer { margin-top:10px; }
'''


def _rich(s):
    """允许 <br> 的转义：先整体转义，再把 br 还原。"""
    return _html.escape(str(s), quote=False).replace("&lt;br&gt;", "<br>")


def _esc(s):
    return R._esc(s)


def _story_full(s):
    pts = "".join(
        '<p><span class="who">%s：</span>%s</p>' % (_esc(p["who"]), _esc(p["text"]))
        for p in s.get("points", []))
    tags = "".join('<span class="tagmini">%s</span>' % _esc(t) for t in s.get("tags", []))
    c = s.get("conclusion") or {}
    cls = "concl gray" if c.get("type") == "倾向方向" else "concl"
    return f'''
    <div class="story">
      <div class="shead"><span class="idx" data-probe="idx">{_esc(s["no"])}</span>{tags}</div>
      <h3 data-probe="story-title">{_esc(s["title"])}</h3>

      <div class="row"><span class="k" data-probe="rk">背景</span>
        <div class="v" data-probe="rv">{_esc(s.get("background", ""))}</div></div>

      <div class="row"><span class="k" data-probe="rk">关键观点</span>
        <div class="v" data-probe="rv">{pts}</div></div>

      <div class="row"><span class="k" data-probe="rk">主要争议</span>
        <div class="v" data-probe="rv">{_esc(s.get("controversy", ""))}</div></div>

      <div class="row"><span class="k" data-probe="rk">当前结论</span>
        <div class="v" data-probe="rv"><span class="{cls}" data-probe="concl">{_esc(c.get("type", ""))}</span>{_esc(c.get("text", ""))}</div></div>

      <div class="quote">
        <p data-probe="quote">“{_esc(s.get("quote", ""))}”</p>
        <cite data-probe="quote-by">{_esc(s.get("quote_by", ""))}</cite>
      </div>
      <div class="ev" data-probe="ev">依据 {s.get("evidence", 0)} 条 ｜ 来源 {_esc(", ".join(s.get("source_ids", [])))}</div>
    </div>'''


def _insights_html(insights):
    out = []
    for i in insights:
        cls = {"风险": "itype risk", "分歧": "itype warn"}.get(i["type"], "itype")
        out.append(f'''
    <div class="insight">
      <div class="ih"><span class="{cls}" data-probe="itype">{_esc(i["type"])}</span>
        <span class="it" data-probe="it">{_esc(i["title"])}</span></div>
      <div class="ib" data-probe="ib">{_esc(i["body"])}</div>
      <div class="is" data-probe="is">依据 {i.get("evidence", 0)} 条 ｜ 来源 {_esc(", ".join(i.get("source_ids", [])))}</div>
    </div>''')
    return "".join(out)


def _signoff_html(signoff):
    """Optional page-bottom block: motto + compiled_by + data source (all plain text)."""
    if not isinstance(signoff, dict):
        return ""
    motto = str(signoff.get("motto", "")).strip()
    motto_by = str(signoff.get("motto_by", "")).strip()
    compiled_by = str(signoff.get("compiled_by", "")).strip()
    source = str(signoff.get("source", "")).strip()
    parts = []
    if motto:
        by = ('<span class="so-by" data-probe="so-by">—— %s</span>' % _esc(motto_by)) if motto_by else ""
        parts.append('<div class="so-motto" data-probe="so-motto">「%s」%s</div>' % (_esc(motto), by))
    bits = []
    if compiled_by:
        bits.append('<span data-probe="so-compiled">整理：%s</span>' % _esc(compiled_by))
    if source:
        bits.append('<span data-probe="so-source">数据来源：%s</span>' % _esc(source))
    if bits:
        parts.append('<div class="so-meta" data-probe="so-meta">%s</div>' % '<span class="so-sep">｜</span>'.join(bits))
    return ('<div class="signoff">%s</div>' % "".join(parts)) if parts else ""


def _links_html(links):
    if not links:
        return '<div class="cbox">未提取到可直接使用的正文链接；分享卡片请回看原消息。</div>'
    out = []
    for l in links:
        url = str(l.get("url", ""))
        if url and not url.startswith(("https://", "http://")):
            raise ValueError("链接仅支持 http/https")
        address = '<div class="url">%s</div>' % _esc(url) if url else '<div>原消息未提供可提取 URL</div>'
        out.append('<div class="link"><span class="ln">%s</span><div class="lt">%s<i>%s</i>%s</div></div>' %
                   (_esc(l["no"]), _esc(l["title"]), _esc(l.get("note", "")), address))
    return "".join(out)


def _activity_html(act):
    rank = act.get("rank", [])
    top = max((r["n"] for r in rank), default=1) or 1
    rows = "".join(
        '<div class="rrow%s"><span class="rname" data-probe="rname">%s</span>'
        '<span class="rbar"><i style="width:%.0f%%"></i></span>'
        '<span class="rval" data-probe="rval">%d</span></div>'
        % (" top" if i < 3 else "", _esc(r["name"]), r["n"] / top * 100, r["n"])
        for i, r in enumerate(rank))

    hours = act.get("hours") or [0] * 24
    if len(hours) != 24 or any(not isinstance(v, (int,float)) or v < 0 for v in hours):
        raise ValueError("小时统计必须为 24 个非负数")
    hmax = max(hours) or 1
    top_h = hours.index(hmax) if any(hours) else -1
    bars = "".join(
        '<div class="hb%s"><i style="height:%.1f%%"></i></div>'
        % (" top" if h == top_h and v > 0 else "", max(1.2, v / hmax * 100))
        for h, v in enumerate(hours))
    ticks = "".join(
        '<span>%s</span>' % (h if h % 3 == 0 else "") for h in range(24))

    if not rank and not any(hours):
        return '<div class="cbox">暂无活跃数据</div>'
    return f'''
    <p class="activity-note">排行只含可识别发言人；未知来源消息 {act.get("unknown_sender_messages", 0)} 条。</p><div class="chartgrid">
      <div class="cbox">
        <div class="ct" data-probe="ct">谁在说话</div>
        <div class="rank">{rows}</div>
      </div>
      <div class="cbox">
        <div class="ct" data-probe="ct">什么时候</div>
        <div class="hbars">{bars}</div>
        <div class="hx">{ticks}</div>
      </div>
    </div>'''


def render_full(theme, data, show_probe_script=False, title_note=None):
    c = theme["colors"]
    m = data["meta"]
    w = R.CANVAS_W

    tags = "".join(
        '<span class="chip%s">%s</span>' % ("" if i == 0 else " ghost", _esc(t))
        for i, t in enumerate(m.get("tags", [])))

    stories = data.get("stories", [])
    insights = data.get("insights", [])
    followups = data.get("followups", [])
    links = data.get("links", [])
    act = data.get("activity") or {}
    footer = data.get("footer", [])
    signoff_html = _signoff_html(data.get("signoff"))

    follow_html = "".join(f'''
    <div class="follow"><span class="box"></span><div>
      <div class="ft" data-probe="ft">{_esc(f["text"])}</div>
      <div class="fm" data-probe="fm">负责：<em>{_esc(f.get("owner", "待定"))}</em>
        ｜ 时间：<em>{_esc(f.get("due", "未定"))}</em></div>
    </div></div>''' for f in followups)

    editor = ""
    if m.get("editor_note"):
        editor = ('<div class="editor"><div class="k" data-probe="ek">编者按</div>'
                  '<p data-probe="ep">%s</p></div>' % _esc(m["editor_note"]))

    summary = data.get("summary") or {}
    summary_html = ('<section><div class="summary"><div class="sk">一句话总结</div><div class="st">%s</div><div class="sn">%s</div></div></section>' % (_esc(summary.get("text", "")), _esc(summary.get("note", "")))) if summary.get("text") else ""

    footer_html = ""
    if footer:
        footer_html = ('<footer><div class="fsig" data-probe="fsig">%s</div>'
                       '<div data-probe="foot2">%s</div></footer>'
                       % (_esc(footer[0]), _esc(footer[1]) if len(footer) > 1 else ""))

    probe_script = R.render.__globals__.get("_PROBE_PLACEHOLDER", "")
    if show_probe_script:
        probe_script = _probe_js()

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{_esc(title_note or m["group"])} · {_esc(m["date"])} · {_esc(theme["name"])}</title>
<style>{R._css(theme, w, False)}{EXTRA_CSS}</style>
</head>
<body>
<div class="page page-{theme["motif"]}">
  {R._deco_svg(theme["motif"], c)}
  <div class="inner">

    <div class="verify" data-probe="verify">{_esc(m.get("verified", ""))}</div>

    <div class="topbar">
      <span class="brand"><i class="dot"></i><span data-probe="brand">{_esc(m.get("kicker", ""))}</span></span>
      <span data-probe="topdate">{_esc(m["date"])} {_esc(m.get("weekday", ""))}</span>
    </div>

    <div class="tagrow">
      <span class="pill" data-probe="pill">日报</span>
      <span class="date" data-probe="date">{_esc(m["date"])}</span>
    </div>

    <h1 data-probe="h1">{_rich(m["title"])}</h1>
    <div class="en" data-probe="en">{_esc(m.get("subtitle", ""))}</div>
    <p class="lead" data-probe="lead">{_esc(m.get("lead", ""))}</p>
    <div class="chips">{tags}</div>
    {editor}

    <section>
      <div class="h2"><span class="num" data-probe="h2num">01</span>
        <span class="t" data-probe="h2t">数据概览</span>
        <span class="e" data-probe="h2e">Overview</span></div>
      {R._stats_html(data.get("stats", []))}
    </section>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">02</span>
        <span class="t" data-probe="h2t">主线话题</span>
        <span class="e" data-probe="h2e">Top Stories</span>
        <span class="n" data-probe="h2n">{len(stories)} 条</span></div>
      {"".join(_story_full(s) for s in stories)}
    </section>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">03</span>
        <span class="t" data-probe="h2t">观点与分歧</span>
        <span class="e" data-probe="h2e">Insights</span>
        <span class="n" data-probe="h2n">{len(insights)} 条</span></div>
      {_insights_html(insights)}
    </section>

    {summary_html}
    <section>
      <div class="h2"><span class="num" data-probe="h2num">04</span>
        <span class="t" data-probe="h2t">值得跟进</span>
        <span class="e" data-probe="h2e">Follow-ups</span>
        <span class="n" data-probe="h2n">{len(followups)} 条</span></div>
      {follow_html}
    </section>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">05</span>
        <span class="t" data-probe="h2t">今天的链接</span>
        <span class="e" data-probe="h2e">Links</span>
        <span class="n" data-probe="h2n">{len(links)} 条</span></div>
      {_links_html(links)}
    </section>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">06</span>
        <span class="t" data-probe="h2t">活跃数据</span>
        <span class="e" data-probe="h2e">Activity</span>
        <span class="n" data-probe="h2n">共 {act.get("total", 0)} 条</span></div>
      {_activity_html(act)}
    </section>

    {signoff_html}
    {footer_html}
  </div>
</div>
<div id="__probe" style="display:none"></div>
{probe_script}
</body>
</html>'''


def _probe_js():
    from probe import script
    return script()


def render_full_file(theme, data, path, **kw):
    s = render_full(theme, data, **kw)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)
    return path
