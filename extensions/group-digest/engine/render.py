# -*- coding: utf-8 -*-
"""海报渲染引擎：主题配置 + 数据 -> HTML。

设计约束：
- 画布固定 640 CSS px（2x 导出 1280px），手机端优先
- 所有颜色走 CSS 变量，主题是唯一变量
- 每个文字块带 data-probe，供对比度实测定位
- 装饰元素只在头部、边角、留白、页脚，z-index 低于正文，不压字
"""

import html as _html

CANVAS_W = 640
PAD_X = 20
COMPACT_W = 540      # 2x 导出 1080
COMPACT_H = 960      # 2x 导出 1920

# ---------------------------------------------------------------- 装饰层


def _deco_svg(motif, c):
    decor = c["decor"]
    accent = c["accent"]
    aux = c["aux_decor"] or c["decor"]
    text = c["text"]
    dark = c["dark_theme"]

    if motif == "compass":
        ticks = []
        for i in range(41):
            x = 12 + i * 15.5
            h = 10 if i % 5 == 0 else 5
            ticks.append(
                '<line x1="%.1f" y1="0" x2="%.1f" y2="%d"/>' % (x, x, h))
        spokes = []
        for i in range(24):
            import math
            a = math.radians(i * 15)
            r1, r2 = 46, 56 if i % 6 == 0 else 51
            spokes.append(
                '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (
                    math.sin(a) * r1, -math.cos(a) * r1,
                    math.sin(a) * r2, -math.cos(a) * r2))
        waves = []
        for i, y in enumerate((18, 34, 50)):
            waves.append(
                '<path d="M-20,%d C60,%d 140,%d 220,%d S380,%d 460,%d S600,%d 680,%d" '
                'stroke-width="%.1f"/>' % (
                    y, y - 9, y + 9, y, y - 9, y, y + 9, y, 1.4 - i * 0.25))
        return f'''
<div class="deco deco-top" aria-hidden="true">
  <svg viewBox="0 0 640 300" preserveAspectRatio="xMidYMin slice">
    <g stroke="{decor}" stroke-width="1" opacity=".26">{''.join(ticks)}</g>
    <g transform="translate(548,138)" opacity=".30">
      <circle r="62" fill="none" stroke="{decor}" stroke-width="1.2"/>
      <circle r="47" fill="none" stroke="{decor}" stroke-width=".7"/>
      <g stroke="{decor}" stroke-width=".9">{''.join(spokes)}</g>
      <path d="M0,-38 L6,0 L0,38 L-6,0 Z" fill="{accent}" opacity=".55"/>
      <circle r="3.4" fill="{accent}"/>
    </g>
    <g fill="none" stroke="{decor}" opacity=".22">{''.join(waves)}</g>
  </svg>
</div>
<div class="deco deco-bottom" aria-hidden="true">
  <svg viewBox="0 0 640 200" preserveAspectRatio="none">
    <g fill="none" stroke="{decor}" stroke-width="1.2">
      <path d="M-20,168 C60,158 140,178 220,168 S380,158 460,168 S600,178 680,168" opacity=".30"/>
      <path d="M-20,182 C60,172 140,192 220,182 S380,172 460,182 S600,192 680,182" opacity=".19"/>
    </g>
  </svg>
</div>
<div class="grain" aria-hidden="true"></div>'''

    if motif == "sail":
        return f'''
<div class="deco deco-top" aria-hidden="true">
  <svg viewBox="0 0 640 300" preserveAspectRatio="xMidYMin slice">
    <defs>
      <radialGradient id="mist1" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="#FFFFFF" stop-opacity=".85"/>
        <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <ellipse cx="180" cy="70" rx="230" ry="110" fill="url(#mist1)" opacity=".40"/>
    <ellipse cx="520" cy="40" rx="180" ry="90" fill="url(#mist1)" opacity=".30"/>
    <g transform="translate(524,126) scale(.8)" opacity=".34">
      <path d="M0,0 L0,-52 L30,0 Z" fill="{decor}"/>
      <path d="M-5,0 L37,0 L30,11 L2,11 Z" fill="{decor}"/>
      <path d="M-10,14 C8,22 24,22 42,14" fill="none" stroke="{decor}"
            stroke-width="1.2" stroke-linecap="round"/>
    </g>
    <path d="M30,236 C150,190 250,282 392,226 S560,190 620,220"
          fill="none" stroke="{accent}" stroke-width="1.1"
          stroke-dasharray="3 8" opacity=".26"/>
  </svg>
</div>
<div class="deco deco-bottom" aria-hidden="true">
  <svg viewBox="0 0 640 200" preserveAspectRatio="none">
    <g fill="none" stroke="#FFFFFF" stroke-width="1.2">
      <path d="M-10,172 C80,164 160,180 250,172 S420,164 510,172 S620,180 660,172"
            stroke-dasharray="6 11" opacity=".42"/>
      <path d="M-10,186 C80,178 160,194 250,186 S420,178 510,186 S620,194 660,186"
            stroke-dasharray="2 13" opacity=".30"/>
    </g>
  </svg>
</div>'''

    if motif == "mist":
        return f'''
<div class="deco deco-top" aria-hidden="true">
  <svg viewBox="0 0 640 300" preserveAspectRatio="xMidYMin slice">
    <defs>
      <radialGradient id="haze" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="{aux}" stop-opacity=".55"/>
        <stop offset="100%" stop-color="{aux}" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <ellipse cx="470" cy="46" rx="300" ry="150" fill="url(#haze)"/>
    <circle cx="592" cy="26" r="18" fill="{aux}" opacity=".30"/>
    <circle cx="592" cy="26" r="27" fill="none" stroke="{aux}"
            stroke-width=".6" opacity=".16"/>
  </svg>
</div>
<div class="deco deco-bottom" aria-hidden="true">
  <svg viewBox="0 0 640 200" preserveAspectRatio="none">
    <defs>
      <linearGradient id="hillA" x1="0" y1="1" x2="0" y2="0">
        <stop offset="0%" stop-color="{text}" stop-opacity=".13"/>
        <stop offset="100%" stop-color="{text}" stop-opacity="0"/>
      </linearGradient>
      <linearGradient id="hillB" x1="0" y1="1" x2="0" y2="0">
        <stop offset="0%" stop-color="{text}" stop-opacity=".21"/>
        <stop offset="100%" stop-color="{text}" stop-opacity="0"/>
      </linearGradient>
    </defs>
    <path d="M0,200 L0,180 Q80,170 160,178 T320,176 T480,180 T640,172 L640,200 Z"
          fill="url(#hillA)"/>
    <path d="M0,200 L0,190 Q90,184 180,189 T360,187 T540,191 T640,187 L640,200 Z"
          fill="url(#hillB)"/>
  </svg>
</div>'''

    # zen
    return f'''
<div class="deco deco-top" aria-hidden="true">
  <svg viewBox="0 0 640 300" preserveAspectRatio="xMidYMin slice">
    <circle cx="540" cy="132" r="64" fill="none" stroke="{decor}"
            stroke-width="1.1" opacity=".22" stroke-dasharray="308 96"
            transform="rotate(-28 540 132)"/>
    <circle cx="540" cy="132" r="42" fill="none" stroke="{aux}"
            stroke-width=".8" opacity=".18"/>
    <circle cx="540" cy="132" r="5" fill="{decor}" opacity=".22"/>
    <line x1="30" y1="86" x2="150" y2="86" stroke="{decor}"
          stroke-width="1" opacity=".22"/>
  </svg>
</div>
<div class="deco deco-bottom" aria-hidden="true">
  <svg viewBox="0 0 640 200" preserveAspectRatio="none">
    <line x1="210" y1="176" x2="430" y2="176" stroke="{decor}"
          stroke-width="1" opacity=".20"/>
    <circle cx="320" cy="176" r="2.6" fill="{aux}" opacity=".26"/>
  </svg>
</div>
<div class="grain grain-paper" aria-hidden="true"></div>'''


# ---------------------------------------------------------------- 片段


def _esc(s):
    return _html.escape(str(s), quote=False)


def _rich(s):
    return _esc(s).replace('&lt;br&gt;', '<br>')


def _css(theme, w=CANVAS_W, compact=False):
    c = theme["colors"]
    pad = 16 if compact else PAD_X
    stops = ["%s 0%%" % c["bg_from"]]
    if c.get("bg_mid"):
        stops.append("%s 46%%" % c["bg_mid"])
    stops.append("%s 100%%" % c["bg_to"])
    grad = "linear-gradient(180deg," + ",".join(stops) + ")"

    return f'''
:root {{
  --bg-grad: {grad};
  --bg-from: {c["bg_from"]};
  --bg-to: {c["bg_to"]};
  --card: {c["card"]};
  --text: {c["text"]};
  --title: {c["title_text"]};
  --accent: {c["accent_text"]};
  --decor: {c["decor"]};
  --tag-bg: {c["tag_bg"]};
  --tag-text: {c["tag_text"]};
  --muted: {c["muted"]};
  --faint: {c["faint"]};
  --border: {c["border"]};
  --divider: {c["divider"]};
  --inset: {c["inset"]};
  --shadow: {c["shadow"]};
  --ov-top: {c["overlay_top_compact"] if compact else c["overlay_top"]};
  --ov-bottom: {c["overlay_bottom"]};
}}
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{
  background:var(--bg-to);
  font-family:"Microsoft YaHei","PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","WenQuanYi Micro Hei",sans-serif;
  -webkit-font-smoothing:antialiased;
  text-rendering:optimizeLegibility;
}}
.page {{
  position:relative;
  width:{w}px; margin:0 auto;
  background:var(--bg-grad);
  padding:0 {pad}px 0;
  color:var(--text);
  overflow:hidden;
}}
/* 页脚下方统一留一条地平线带：各主题在这里放自己的母题元素
   （海浪 / 波纹 / 远山 / 细线），四套画布尺寸因此完全一致 */
.page {{ padding-bottom:92px; }}
.page::before {{
  content:""; position:absolute; inset:0;
  /* 前 150px 保持满强度，之后才渐变消失：标题区文字密集，需要整段兜住 */
  background:linear-gradient(180deg,var(--ov-top) 0,var(--ov-top) 150px,transparent 300px);
  pointer-events:none; z-index:0;
}}
.deco {{ position:absolute; left:0; right:0; pointer-events:none; z-index:0; }}
.deco-top {{ top:0; height:300px; }}
.deco-bottom {{ bottom:0; height:280px; }}
.deco svg {{ width:100%; height:100%; display:block; }}
.grain {{
  position:absolute; inset:0; z-index:0; pointer-events:none; opacity:.5;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='140' height='140' filter='url(%23n)' opacity='.055'/%3E%3C/svg%3E");
}}
.grain-paper {{ opacity:.9; }}
.inner {{ position:relative; z-index:1; }}

.verify {{
  margin:0 -{pad}px 0; padding:5px 8px;
  background:var(--card); color:var(--muted);
  font-size:10.5px; font-weight:700; text-align:center;
  letter-spacing:.4px;
}}
.topbar {{
  display:flex; justify-content:space-between; align-items:center;
  padding:10px; background:var(--card); border-radius:6px;
  font-size:11px; font-weight:700; color:var(--text);
}}
.brand {{ display:flex; align-items:center; gap:6px; }}
.dot {{ width:7px; height:7px; border-radius:2px; background:var(--accent); display:inline-block; }}

.tagrow {{ display:flex; align-items:center; gap:10px; margin:5px 0 13px; }}
.pill {{
  background:var(--tag-bg); color:var(--tag-text);
  font-size:10.5px; font-weight:800; padding:2px 9px; border-radius:3px;
  letter-spacing:1px;
}}
.tagrow .date {{ font-size:12px; font-weight:700; color:var(--text); }}

h1 {{
  font-size:26px; line-height:1.36; font-weight:800;
  letter-spacing:-.3px; color:var(--title);
}}
.sub {{
  font-size:13px; line-height:1.7; color:var(--text);
  margin-top:9px; font-weight:600;
}}
.en {{
  font-family:Georgia,"Times New Roman",serif; font-style:italic;
  font-size:11.5px; color:var(--text); margin:7px 0 12px; letter-spacing:.3px;
}}
.lead {{ font-size:13px; line-height:1.82; color:var(--text); margin-bottom:12px; }}
.chips {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:18px; }}
.chip {{
  font-size:10.5px; padding:3px 10px; border-radius:20px;
  border:1px solid var(--border); color:var(--text);
  background:var(--card); font-weight:600;
}}
.chip.ghost {{ background:var(--card); color:var(--text); border-style:dashed; }}

/* 板块标题做成横条：所有标题文字都落在卡片底色上，
   避免压在渐变最深/最浅处导致对比度不达标 */
.h2 {{
  display:flex; align-items:baseline; gap:8px;
  margin:0 0 11px; padding:7px 12px;
  background:var(--card); border:1px solid var(--border);
  border-radius:8px; box-shadow:0 1px 3px var(--shadow);
}}
.h2 .num {{
  background:var(--tag-bg); color:var(--tag-text);
  font-size:11px; font-weight:800; padding:2px 7px; border-radius:3px;
}}
.h2 .t {{ font-size:19px; font-weight:800; color:var(--title); }}
.h2 .e {{
  font-family:Georgia,serif; font-style:italic; font-size:11px; color:var(--faint);
}}
.h2 .n {{ margin-left:auto; font-size:10.5px; color:var(--faint); }}

section {{ margin-bottom:20px; }}

.stats {{ display:grid; grid-template-columns:repeat(4,1fr); gap:9px; }}
.stat {{
  background:var(--card); border:1px solid var(--border);
  border-radius:9px; padding:13px 6px; text-align:center;
  box-shadow:0 1px 3px var(--shadow);
}}
.stat b {{
  display:block; font-size:27px; font-weight:800; color:var(--accent);
  line-height:1.12; font-variant-numeric:tabular-nums; letter-spacing:-.5px;
}}
.stat b small {{ font-size:11.5px; font-weight:700; margin-left:2px; vertical-align:4px; }}
.stat span {{ display:block; font-size:10.5px; color:var(--muted); margin-top:5px; }}

.story {{
  background:var(--card); border:1px solid var(--border);
  border-radius:10px; padding:14px 15px 12px; margin-bottom:10px;
  box-shadow:0 1px 4px var(--shadow);
}}
.shead {{ display:flex; align-items:center; gap:7px; margin-bottom:8px; }}
.idx {{
  background:var(--tag-bg); color:var(--tag-text);
  font-size:10.5px; font-weight:800; padding:1px 6px; border-radius:3px;
}}
.tagmini {{
  font-size:10px; color:var(--muted); font-weight:600;
  border:1px solid var(--border); background:var(--inset);
  padding:1px 7px; border-radius:3px;
}}
.story h3 {{
  font-size:15.5px; font-weight:800; color:var(--title);
  line-height:1.5; margin-bottom:9px;
}}
.story p {{ font-size:12.5px; line-height:1.8; color:var(--text); }}
.quote {{
  border-left:3px solid var(--decor); background:var(--inset);
  padding:9px 12px; margin:10px 0 7px; border-radius:0 6px 6px 0;
}}
.quote p {{
  font-family:Georgia,"Microsoft YaHei",serif; font-style:italic;
  font-size:12.5px; line-height:1.72; color:var(--text);
}}
.quote cite {{
  display:block; font-style:normal; font-size:10px;
  color:var(--faint); margin-top:5px;
}}
.ev {{ font-size:10px; color:var(--faint); padding-top:5px; border-top:1px dashed var(--divider); }}

.points {{ background:var(--card); border:1px solid var(--border);
  border-radius:10px; padding:12px 15px; box-shadow:0 1px 4px var(--shadow); }}
.point {{ display:flex; gap:9px; padding:7px 0; border-bottom:1px solid var(--divider); }}
.point:last-child {{ border-bottom:none; padding-bottom:2px; }}
.point .pn {{
  flex:0 0 20px; height:20px; border-radius:50%;
  background:var(--tag-bg); color:var(--tag-text);
  font-size:9.5px; font-weight:800;
  display:flex; align-items:center; justify-content:center;
}}
.point .pt {{ font-size:12.5px; line-height:1.65; color:var(--text); }}

.summary {{
  background:var(--card); border:1px solid var(--border);
  border-left:4px solid var(--accent);
  border-radius:0 10px 10px 0; padding:14px 16px;
  box-shadow:0 1px 4px var(--shadow);
}}
.summary .sk {{ font-size:10.5px; font-weight:800; color:var(--accent);
  letter-spacing:1px; margin-bottom:7px; }}
.summary .st {{ font-size:14px; line-height:1.78; font-weight:700; color:var(--title); }}
.summary .sn {{ font-size:10px; color:var(--faint); margin-top:8px; line-height:1.6; }}

.follow {{ display:flex; gap:9px; align-items:flex-start;
  background:var(--card); border:1px solid var(--border);
  border-radius:9px; padding:11px 14px; margin-bottom:8px;
  box-shadow:0 1px 3px var(--shadow); }}
.follow .box {{ flex:0 0 11px; width:11px; height:11px; margin-top:4px;
  border:1.5px solid var(--accent); border-radius:2px; }}
.follow .ft {{ font-size:12.5px; font-weight:700; color:var(--text); line-height:1.6; }}
.follow .fm {{ font-size:10px; color:var(--faint); margin-top:4px; }}
.follow .fm em {{ font-style:normal; color:var(--accent); font-weight:700; }}

footer {{
  margin:22px -{pad}px 0; padding:14px 18px 20px;
  background:var(--card); border-top:1px solid var(--border);
  text-align:center; font-size:10px; line-height:1.85; color:var(--muted);
}}
footer .fsig {{ font-size:10.5px; font-weight:700; color:var(--text); margin-bottom:3px; }}

/* ---------- 紧凑版：540x960 CSS（2x 导出 1080x1920），用于配色挑选 ---------- */
.compact {{ min-height:{COMPACT_H}px; padding-bottom:40px; }}
.compact .verify {{ display:none; }}
.compact .topbar {{ padding:11px 0 7px; font-size:10px; }}
.compact .tagrow {{ margin:3px 0 9px; gap:8px; }}
.compact .pill {{ font-size:9.5px; padding:1px 7px; }}
.compact .tagrow .date {{ font-size:10.5px; }}
.compact h1 {{ font-size:21px; line-height:1.34; }}
.compact .sub {{ font-size:11.5px; line-height:1.6; margin-top:6px; }}
.compact .en {{ font-size:10px; margin:5px 0 9px; }}
.compact .chips {{ gap:6px; margin-bottom:9px; }}
.compact .chip {{ font-size:9.5px; padding:2px 8px; }}
.compact section {{ margin-bottom:10px; }}
.compact .h2 {{ padding:5px 10px; margin-bottom:6px; }}
.compact .h2 .t {{ font-size:15.5px; }}
.compact .h2 .e {{ font-size:9.5px; }}
.compact .h2 .n {{ font-size:9px; }}
.compact .h2 .num {{ font-size:9.5px; padding:1px 6px; }}
.compact .stat {{ padding:7px 4px; border-radius:7px; }}
.compact .stat b {{ font-size:22px; }}
.compact .stat span {{ font-size:9px; margin-top:3px; }}
.compact .stats {{ gap:7px; }}
.compact .story {{ padding:9px 12px 8px; border-radius:8px; margin-bottom:8px; }}
.compact .shead {{ margin-bottom:6px; }}
.compact .idx {{ font-size:9px; padding:1px 5px; }}
.compact .tagmini {{ font-size:8.5px; padding:1px 6px; }}
.compact .story h3 {{ font-size:12.5px; line-height:1.45; margin-bottom:6px; }}
.compact .story p {{ font-size:10.5px; line-height:1.72; }}
.compact .quote {{ padding:7px 10px; margin:7px 0 5px; }}
.compact .quote p {{ font-size:10.5px; line-height:1.62; }}
.compact .quote cite {{ font-size:8.5px; margin-top:4px; }}
.compact .ev {{ font-size:8.5px; padding-top:4px; }}
.compact .points {{ padding:8px 12px; border-radius:8px; }}
.compact .point {{ padding:4px 0; gap:7px; }}
.compact .point .pn {{ flex:0 0 16px; height:16px; font-size:8px; }}
.compact .point .pt {{ font-size:10.5px; line-height:1.55; }}
.compact .summary {{ padding:9px 12px; }}
.compact .summary .sk {{ font-size:9px; margin-bottom:5px; }}
.compact .summary .st {{ font-size:11.5px; line-height:1.7; }}
.compact .summary .sn {{ font-size:8.5px; margin-top:5px; }}
.compact .follow {{ padding:8px 11px; margin-bottom:6px; border-radius:8px; }}
.compact .follow .box {{ flex:0 0 9px; width:9px; height:9px; margin-top:3px; }}
.compact .follow .ft {{ font-size:10.5px; line-height:1.5; }}
.compact .follow .fm {{ font-size:8.5px; margin-top:3px; }}
.compact footer {{ margin-top:14px; padding:8px 14px 10px; font-size:8.5px; line-height:1.7; }}
.compact footer .fsig {{ font-size:9px; }}
.compact .deco-top {{ height:230px; }}
'''


# ---------------------------------------------------------------- 主体


def _stats_html(stats):
    out = []
    for s in stats[:4]:
        unit = '<small>%s</small>' % _esc(s["unit"]) if s.get("unit") else ""
        out.append(
            '<div class="stat"><b>%s%s</b><span>%s</span></div>'
            % (_esc(s.get("value", "—")), unit, _esc(s.get("label", ""))))
    while len(out) < 4:
        out.append('<div class="stat"><b>—</b><span>暂无数据</span></div>')
    return '<div class="stats">%s</div>' % "".join(out)


def _stories_html(stories, limit=None):
    if not stories:
        return ('<div class="points"><div class="point"><span class="pt">'
                '当日无足够信息量的主线话题。</span></div></div>')
    rows = stories[:limit] if limit else stories
    out = []
    for s in rows:
        tags = "".join('<span class="tagmini">%s</span>' % _esc(t) for t in s.get("tags", []))
        quote = ""
        if s.get("quote"):
            quote = ('<div class="quote"><p data-probe="quote">“%s”</p>'
                     '<cite data-probe="quote-by">%s</cite></div>'
                     % (_esc(s["quote"]), _esc(s.get("quote_by", ""))))
        ev = ('<div class="ev" data-probe="ev">依据 %d 条</div>' % s["evidence"]
              if s.get("evidence") else "")
        out.append(f'''
    <div class="story">
      <div class="shead"><span class="idx" data-probe="idx">{_esc(s["no"])}</span>{tags}</div>
      <h3 data-probe="story-title">{_esc(s["title"])}</h3>
      <p data-probe="story-body">{_esc(s["body"])}</p>
      {quote}{ev}
    </div>''')
    return "".join(out)


def _points_html(points):
    if not points:
        return ""
    rows = "".join(
        '<div class="point"><span class="pn" data-probe="pn">%s</span>'
        '<span class="pt" data-probe="pt">%s</span></div>'
        % (_esc(p["no"]), _esc(p["text"])) for p in points)
    return '<div class="points">%s</div>' % rows


def render(theme, data, show_probe_script=False, title_note=None,
           compact=False, compact_level=0):
    """compact=True 时输出 540x960 的配色挑选缩略版。

    compact_level 用于自动降级：0 完整紧凑版，1 去掉导语与次要标签，
    2 要点减到 2 条。由 build 根据实际高度自动选择。
    """
    c = theme["colors"]
    m = data["meta"]
    tags = "".join(
        '<span class="chip%s">%s</span>' % ("" if i == 0 else " ghost", _esc(t))
        for i, t in enumerate(m.get("tags", [])))

    stories = data.get("stories", [])
    points = data.get("points", [])
    followups = data.get("followups", [])
    summ = data.get("summary", {})
    footer = data.get("footer", [])

    if compact:
        # 四级降级，优先保留用户要求的板块：先砍导语，再砍要点条数，最后砍跟进条数
        stories = stories[:1]
        points = points[:2] if compact_level >= 2 else points[:3]
        followups = followups[:1] if compact_level >= 3 else followups[:2]

    follow_html = "".join(f'''
    <div class="follow"><span class="box"></span><div>
      <div class="ft" data-probe="ft">{_esc(f["text"])}</div>
      <div class="fm" data-probe="fm">负责：<em>{_esc(f.get("owner", "待定"))}</em>
        ｜ 时间：<em>{_esc(f.get("due", "未定"))}</em></div>
    </div></div>''' for f in followups)

    summary_html = ""
    if summ.get("text"):
        summary_html = f'''
  <section>
    <div class="summary">
      <div class="sk" data-probe="sk">{_esc(summ.get("title", "一句话总结"))}</div>
      <div class="st" data-probe="summary">{_esc(summ["text"])}</div>
      <div class="sn" data-probe="sn">{_esc(summ.get("note", ""))}</div>
    </div>
  </section>'''

    footer_html = ""
    if footer:
        footer_html = ('<footer><div class="fsig" data-probe="fsig">%s</div>'
                       '<div data-probe="foot2">%s</div></footer>'
                       % (_esc(footer[0]), _esc(footer[1]) if len(footer) > 1 else ""))

    # 没有跟进项时整块不渲染，避免出现「04 值得跟进 0 条」的空板块
    follow_section = ""
    if followups:
        follow_section = f'''
    <section>
      <div class="h2"><span class="num" data-probe="h2num">04</span>
        <span class="t" data-probe="h2t">值得跟进</span>
        <span class="e" data-probe="h2e">Follow-ups</span>
        <span class="n" data-probe="h2n">{len(followups)} 条</span></div>
      {follow_html}
    </section>'''

    probe_script = ""
    if show_probe_script:
        from probe import script
        probe_script = script()

    w = COMPACT_W if compact else CANVAS_W
    page_cls = "page page-%s%s" % (theme["motif"], " compact" if compact else "")
    show_lead = not (compact and compact_level >= 1)
    lead_html = (('<p class="lead" data-probe="lead">%s</p>' % _esc(m.get("lead", "")))
                 if show_lead else "")

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{_esc(title_note or m["group"])} · {_esc(m["date"])} · {_esc(theme["name"])}</title>
<style>{_css(theme, w, compact)}</style>
</head>
<body>
<div class="{page_cls}">
  {_deco_svg(theme["motif"], c)}
  <div class="inner">

    <div class="verify" data-probe="verify">{_esc(m.get("verified", ""))}</div>

    <div class="topbar">
      <span class="brand"><i class="dot"></i><span data-probe="brand">{_esc(m.get("kicker", "群聊精华 · AI 日报"))}</span></span>
      <span data-probe="topdate">{_esc(m["date"])} {_esc(m.get("weekday", ""))}</span>
    </div>

    <div class="tagrow">
      <span class="pill" data-probe="pill">日报</span>
      <span class="date" data-probe="date">{_esc(m["date"])}</span>
    </div>

    <h1 data-probe="h1">{_rich(m["title"])}</h1>
    <p class="sub" data-probe="sub">{_esc(m.get("subtitle", ""))}</p>
    <p class="en" data-probe="en">{_esc(m.get("subtitle_en", ""))}</p>
    {lead_html}
    <div class="chips">{tags}</div>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">01</span>
        <span class="t" data-probe="h2t">数据概览</span>
        <span class="e" data-probe="h2e">Overview</span></div>
      {_stats_html(data.get("stats", []))}
    </section>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">02</span>
        <span class="t" data-probe="h2t">今日主线</span>
        <span class="e" data-probe="h2e">Top Stories</span>
        <span class="n" data-probe="h2n">{len(stories)} 条</span></div>
      {_stories_html(stories)}
    </section>

    <section>
      <div class="h2"><span class="num" data-probe="h2num">03</span>
        <span class="t" data-probe="h2t">今日要点</span>
        <span class="e" data-probe="h2e">Key Points</span>
        <span class="n" data-probe="h2n">{len(points)} 条</span></div>
      {_points_html(points)}
    </section>
{summary_html}
    {follow_section}

    {footer_html}
  </div>
</div>
<div id="__probe" style="display:none"></div>
{probe_script}
</body>
</html>'''


def render_file(theme, data, path, **kw):
    html_str = render(theme, data, **kw)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_str)
    return path
