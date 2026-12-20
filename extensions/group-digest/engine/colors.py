# -*- coding: utf-8 -*-
"""色彩工具：WCAG 对比度计算、颜色混合、对比度自适应。

所有对比度按 WCAG 2.1 相对亮度公式计算：
    L = 0.2126*R + 0.7152*G + 0.0722*B   （R/G/B 为线性化后的分量）
    ratio = (Llight + 0.05) / (Ldark + 0.05)
"""


def hex_to_rgb(h):
    h = h.strip().lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    r, g, b = [max(0, min(255, int(round(v)))) for v in rgb]
    return '#%02X%02X%02X' % (r, g, b)


def _linearize(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rel_luminance(rgb):
    r, g, b = [_linearize(v) for v in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(c1, c2):
    """接受 hex 字符串或 rgb 元组，返回对比度（1.0 ~ 21.0）。"""
    a = hex_to_rgb(c1) if isinstance(c1, str) else tuple(c1)
    b = hex_to_rgb(c2) if isinstance(c2, str) else tuple(c2)
    la, lb = rel_luminance(a), rel_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(c1, c2, t):
    """线性混合，t=0 取 c1，t=1 取 c2。"""
    a = hex_to_rgb(c1) if isinstance(c1, str) else c1
    b = hex_to_rgb(c2) if isinstance(c2, str) else c2
    return rgb_to_hex(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))


def overlay_alpha(fg, bg, alpha):
    """把 fg 以 alpha 透明度叠在 bg 上，返回实际呈现色。"""
    return mix(bg, fg, alpha)


def darken(c, amount):
    return mix(c, '#000000', amount)


def lighten(c, amount):
    return mix(c, '#FFFFFF', amount)


def is_dark(c):
    return rel_luminance(hex_to_rgb(c) if isinstance(c, str) else c) < 0.42


def best_on(bg, prefer_light='#FFFFFF', prefer_dark='#111111'):
    """在给定背景上选对比度更高的前景色。"""
    a = contrast_ratio(prefer_light, bg)
    b = contrast_ratio(prefer_dark, bg)
    return prefer_light if a >= b else prefer_dark


def ensure_contrast(fg, bg, target=4.5, mode='auto', steps=60):
    """把 fg 朝「远离 bg 亮度」的方向逐步调整，直到达到 target 对比度。

    mode: 'darken' / 'lighten' / 'auto'
    返回 (新色值, 实际对比度)。若无法达到（极端情况），返回能达到的最好结果。
    """
    cur = fg
    if contrast_ratio(cur, bg) >= target:
        return cur, contrast_ratio(cur, bg)

    bg_dark = is_dark(bg)
    if mode == 'auto':
        mode = 'lighten' if bg_dark else 'darken'

    best, best_r = cur, contrast_ratio(cur, bg)
    for i in range(1, steps + 1):
        t = i / steps
        cand = lighten(fg, t) if mode == 'lighten' else darken(fg, t)
        r = contrast_ratio(cand, bg)
        if r > best_r:
            best, best_r = cand, r
        if r >= target:
            return cand, r
    return best, best_r


def pick_tag_bg(tag_text, prefer, target=4.5):
    """为标签挑一个满足对比度的底色。

    优先用主题给的装饰色；不够就把底色朝远离标签文字亮度的方向推。
    返回 (tag_bg, 实际对比度, 是否调整过)。
    """
    r = contrast_ratio(tag_text, prefer)
    if r >= target:
        return prefer, r, False
    mode = 'lighten' if is_dark(tag_text) else 'darken'
    new_bg, new_r = ensure_contrast(tag_text, prefer, target, mode=mode)
    return new_bg, new_r, True


def grade(ratio, font_size_px, bold=False):
    """按 WCAG AA 判定：正文 4.5:1，大字号(>=18.66px bold 或 >=24px) 3:1。"""
    large = font_size_px >= 24 or (bold and font_size_px >= 18.66)
    need = 3.0 if large else 4.5
    return need, ratio >= need
