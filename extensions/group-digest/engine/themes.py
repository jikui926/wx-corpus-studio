# -*- coding: utf-8 -*-
"""四套固化海报主题配置。

选主题支持三种方式：编号（"01"）、中文名（"深海领航"）、英文 ID（"deep_voyage"）。
auto 模式按内容类型匹配，见 resolve()。

配色原则：低至中饱和、正文高对比、装饰色只用于装饰与强调，不承载小字号正文。
"""

from colors import (contrast_ratio, mix, ensure_contrast, pick_tag_bg,
                    is_dark, darken, lighten, overlay_alpha)

# ---------------------------------------------------------------- 主题定义
THEMES = [
    {
        "no": "01",
        "id": "deep_voyage",
        "name": "深海领航",
        "name_en": "Deep Voyage",
        "style": "深海青金、航海探索、沉稳而富有凝聚力",
        "usage": ["航海战报", "阶段成果", "重要分享", "开营活动"],
        "motif": "compass",           # 航海罗盘 + 航向刻度 + 海浪线条 + 细颗粒
        # 头部压暗 10%：原始 #008477 上正文仅 4.35:1，压到 4.9:1 达标，视觉几乎无感
        "overlay": {"top": ("dark", 0.10), "bottom": None},
        "colors": {
            "bg_from": "#008477",
            "bg_mid": None,
            "bg_to": "#00595B",
            "card": "#006B66",
            "text": "#F5FAF5",
            "title": "#F2D5A0",
            "accent": "#F2D5A0",
            "decor": "#40A990",
            "tag_text": "#00595B",
            "aux_decor": None,
        },
    },
    {
        "no": "02",
        "id": "light_voyage",
        "name": "碧海启航",
        "name_en": "Light Voyage",
        "style": "薄荷青绿、海洋光影、轻盈通透",
        "usage": ["群聊精华", "每日学习日报", "航海任务总结"],
        "motif": "sail",              # 帆船剪影 + 航行轨迹 + 海雾光影 + 浅金提示栏
        # 头部提亮 12%：原始 #8CD8CC 上正文 4.4:1 差一点，提亮到 4.8:1。
        # 只提 12% 而不更多，是为了不把薄荷青绿冲成白色
        "overlay": {"top": ("light", 0.12), "bottom": None},
        "colors": {
            "bg_from": "#8CD8CC",
            "bg_mid": "#D9F2EB",
            "bg_to": "#36AE9C",
            "card": "#F5FAF5",
            "text": "#005D53",
            "title": "#005D53",
            "accent": "#99601F",
            "decor": "#36AE9C",
            "tag_text": "#F5FAF5",
            "aux_decor": None,
        },
    },
    {
        "no": "03",
        "id": "purple_mist",
        "name": "紫霞烟岚",
        "name_en": "Purple Mist",
        "style": "东方暮色、低饱和灰紫、柔和未来感",
        "usage": ["AI 前沿资讯", "模型发布", "技术创新", "重磅新闻"],
        "motif": "mist",              # 紫霞 + 淡墨远山 + 圆日 + 柔和光影
        "overlay": {"top": None, "bottom": None},
        "colors": {
            "bg_from": "#E5DDEB",
            "bg_mid": None,
            "bg_to": "#B8A9CC",
            "card": "#F6F1F7",
            "text": "#51435F",
            "title": "#51435F",
            "accent": "#65517D",
            "decor": "#8D7AA8",
            "tag_text": "#F6F1F7",
            "aux_decor": "#D3B5A0",
        },
    },
    {
        "no": "04",
        "id": "zen_terracotta",
        "name": "禅意暖陶",
        "name_en": "Zen Terracotta",
        "style": "人文科技、暖色杂志、东方禅意",
        "usage": ["深度分析", "商业洞察", "个人 IP", "知识周刊"],
        "motif": "zen",               # 宣纸肌理 + 禅意圆环 + 暖陶色 + 东方留白
        "overlay": {"top": None, "bottom": None},
        "colors": {
            "bg_from": "#EFE6D8",
            "bg_mid": None,
            "bg_to": "#D8CAB7",
            "card": "#EFE6D8",
            "text": "#40372F",
            "title": "#40372F",
            "accent": "#9C5035",
            "decor": "#C47C5C",
            "tag_text": "#FFF4E6",
            "aux_decor": "#977B63",
        },
    },
]

# ---------------------------------------------------------------- 派生色
# 说明：以下 derived 值为实测对比度后确认的固化结果，不是随手取的。
# 校验脚本 engine/contrast.py 会重新测量；若改动这里，必须重跑校验。
DERIVED_OVERRIDES = {
    # 主题 01：深底金标。原始 tag_text #00595B 直接压 #F2D5A0 时对比度 6.2:1，
    # 但压装饰色 #40A990 只有 3.1:1，故标签统一走 accent 底，不用 decor 底。
    "deep_voyage": {"tag_bg": "#F2D5A0"},
    # 主题 02：标签文字是浅色 #F5FAF5，压装饰色 #36AE9C 仅 2.2:1 不达标。
    # 用主题自带的强调色 #99601F 做底，实测 4.91:1 达标，且符合规格里
    #「浅金色提示栏」的设计意图（早前试过更深的 #7A4B16，虽然 6.98:1 更保险，
    # 但在薄荷青绿上呈巧克力色，破坏通透感，弃用）。
    "light_voyage": {"tag_bg": "#99601F"},
    # 主题 03：标签文字 #F6F1F7 压 #8D7AA8 只有 3.6:1，改用更深的 #65517D（accent），5.9:1。
    "purple_mist": {"tag_bg": "#65517D"},
    # 主题 04：标签文字 #FFF4E6 压 #C47C5C 只有 2.9:1，改用 accent #9C5035，5.6:1。
    "zen_terracotta": {"tag_bg": "#9C5035"},
}


def _derive(theme):
    """把基础色扩展成渲染所需的完整色板，并保证文字类颜色对比度达标。"""
    c = dict(theme["colors"])
    card = c["card"]
    text = c["text"]
    dark_theme = is_dark(card)

    # 次级文字：在卡片上不低于 4.5:1。目标同样留到 4.8，
    # 因为部分次级文字落在 inset 底色（比卡片更亮）上，实测会掉一点。
    muted = mix(text, card, 0.40)
    muted, _ = ensure_contrast(muted, card, 4.8,
                               mode='lighten' if dark_theme else 'darken')

    # 更弱一级：用于依据条数、页脚等小字。小字一律保 4.5:1，
    # 层级差异靠字号与字重体现，不靠牺牲对比度。
    # 目标定 4.8 而非 4.5：金句块用的 inset 底色比卡片更亮，
    # 叠加后实测会掉约 0.1，留这点余量才不会在实测时擦边失败。
    faint = mix(text, card, 0.58)
    faint, _ = ensure_contrast(faint, card, 4.8,
                               mode='lighten' if dark_theme else 'darken')

    # 卡片描边 / 分割线：基于文字色低透明度叠加
    border = overlay_alpha(text, card, 0.14)
    divider = overlay_alpha(text, card, 0.10)

    # 卡片内嵌块（金句、提示栏）：卡片色再偏离一点
    inset = mix(card, '#FFFFFF' if not dark_theme else '#000000', 0.06)

    # 标签底色
    override = DERIVED_OVERRIDES.get(theme["id"], {})
    if "tag_bg" in override:
        tag_bg = override["tag_bg"]
    else:
        tag_bg, _, _ = pick_tag_bg(c["tag_text"], c["decor"])

    # 强调色在卡片上的可用性：若 accent 在卡片上低于 4.8，取一个加深版专供小字。
    # 目标取 4.8 而非 4.5，是为了扛住抗锯齿与 inset 底色叠加带来的实测损耗。
    accent_text = c["accent"]
    if contrast_ratio(accent_text, card) < 4.8:
        accent_text, _ = ensure_contrast(accent_text, card, 4.8,
                                         mode='lighten' if dark_theme else 'darken')

    # 标题色：正文里的小标题也用 title，同样留到 4.8
    title_text = c["title"]
    if contrast_ratio(title_text, card) < 4.8:
        title_text, _ = ensure_contrast(title_text, card, 4.8,
                                        mode='lighten' if dark_theme else 'darken')

    c.update({
        "muted": muted,
        "faint": faint,
        "border": border,
        "divider": divider,
        "inset": inset,
        "tag_bg": tag_bg,
        "accent_text": accent_text,
        "title_text": title_text,
        "dark_theme": dark_theme,
        "shadow": "rgba(0,0,0,.18)" if dark_theme else "rgba(20,30,25,.07)",
        "card_alpha": 1.0,
    })

    # 头部 / 页脚安全遮罩：把压字区域的实际底色拉到达标范围
    ov = theme.get("overlay") or {}
    c["overlay_top"] = _overlay_css(ov.get("top"))
    c["overlay_bottom"] = _overlay_css(ov.get("bottom"))
    # 紧凑版顶部文字更密（标题+副标题+标签挤在一起），遮罩按 1.6 倍加强
    c["overlay_top_compact"] = _overlay_css(_boost(ov.get("top")))
    return c


def _boost(spec, factor=2.0, cap=0.30):
    if not spec:
        return None
    kind, alpha = spec
    return (kind, min(cap, alpha * factor))


def _overlay_css(spec):
    """('dark'|'light', alpha) -> CSS 颜色；None 表示不遮。"""
    if not spec:
        return "transparent"
    kind, alpha = spec
    if kind == "dark":
        return "rgba(0,0,0,%.3f)" % alpha
    return "rgba(255,255,255,%.3f)" % alpha


def get_theme(key):
    """按编号 / 中文名 / 英文 ID（大小写不敏感）取主题，返回完整配置。"""
    if key is None:
        return None
    k = str(key).strip().lower()
    for t in THEMES:
        if k in (t["no"].lower(), t["id"].lower(), t["name"].lower(),
                 t["name_en"].lower()):
            out = dict(t)
            out["colors"] = _derive(t)
            return out
    # 允许 "01 深海领航" / "deep_voyage (深海领航)" 这类混写
    for t in THEMES:
        if k.startswith(t["no"]) or t["id"].lower() in k or t["name"] in k:
            out = dict(t)
            out["colors"] = _derive(t)
            return out
    return None


AUTO_RULES = [
    # (关键词, 主题 ID) —— 按顺序匹配，先命中先返回
    (["ai", "模型", "发布", "技术", "前沿", "论文", "开源", "算法", "agent"], "purple_mist"),
    (["深度", "洞察", "分析", "商业", "复盘", "个人", "ip", "周刊", "方法论"], "zen_terracotta"),
    (["航海", "战报", "阶段", "成果", "开营", "里程碑", "总结"], "deep_voyage"),
    (["日报", "精华", "学习", "每日", "任务", "群聊"], "light_voyage"),
]


def resolve(key=None, kind=None):
    """解析主题。

    key:  编号 / 中文名 / 英文 ID / "auto" / None
    kind: 内容类型描述（用于 auto 匹配），如 "群聊精华日报"
    返回 (主题配置, 匹配说明)
    """
    if key and str(key).strip().lower() != "auto":
        t = get_theme(key)
        if t:
            return t, f"按指定主题 {t['no']} {t['name']}（{t['id']}）"
        raise ValueError(
            "未知主题 %r。可选：%s" % (
                key, " / ".join("%s %s(%s)" % (x["no"], x["name"], x["id"]) for x in THEMES)))

    hay = (str(kind) if kind else "").lower()
    for words, tid in AUTO_RULES:
        for w in words:
            if w in hay:
                t = get_theme(tid)
                return t, f"auto 命中关键词「{w}」→ {t['no']} {t['name']}"
    t = get_theme("light_voyage")
    return t, "auto 未命中关键词，回落 02 碧海启航（群聊日报默认）"


def list_themes():
    for t in THEMES:
        print("%s  %-6s  %-16s  %s" % (t["no"], t["name"], t["id"], t["style"]))
        print("     适用：%s" % "、".join(t["usage"]))


def _flat_over(bg, spec):
    """把遮罩色平铺到背景上，得到实际呈现色。"""
    if not spec:
        return bg
    kind, alpha = spec
    return mix(bg, '#000000' if kind == 'dark' else '#FFFFFF', alpha)


if __name__ == "__main__":
    list_themes()
    print()
    for t in THEMES:
        d = _derive(t)
        print("%s %s  (%s)" % (t["no"], t["name"], t["id"]))
        print("  正文/卡片      %.2f" % contrast_ratio(d["text"], d["card"]))
        print("  标题/卡片      %.2f" % contrast_ratio(d["title_text"], d["card"]))
        print("  强调/卡片      %.2f" % contrast_ratio(d["accent_text"], d["card"]))
        print("  次级/卡片      %.2f" % contrast_ratio(d["muted"], d["card"]))
        print("  弱化/卡片      %.2f" % contrast_ratio(d["faint"], d["card"]))
        print("  标签/标签底    %.2f" % contrast_ratio(d["tag_text"], d["tag_bg"]))
        print("  正文/背景起点  %.2f  (含顶部遮罩 %.2f)" % (
            contrast_ratio(d["text"], d["bg_from"]),
            contrast_ratio(d["text"], _flat_over(d["bg_from"], t.get("overlay", {}).get("top")))))
        print("  正文/背景终点  %.2f  (含底部遮罩 %.2f)" % (
            contrast_ratio(d["text"], d["bg_to"]),
            contrast_ratio(d["text"], _flat_over(d["bg_to"], t.get("overlay", {}).get("bottom")))))
        print()
