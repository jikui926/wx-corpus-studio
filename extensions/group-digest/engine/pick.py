# -*- coding: utf-8 -*-
"""生成四套主题的配色挑选缩略样张：1080x1920（540x960 CSS，2x）。

内容按一屏预算精简，装不下时自动降级（去导语 → 要点减到 2 条），
保证四张尺寸严格一致，方便并排比配色。

用法：python pick.py
"""

import json
import os
import sys

os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import render
import shot
import themes as T
import sample_data as SD
import contrast as C

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "themes", "pick"))
W, H = render.COMPACT_W, render.COMPACT_H
LEVELS = [0, 1, 2, 3]


def _font(size, bold=True):
    for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "msyh.ttc", "simhei.ttf"):
        p = os.path.join(r"C:\Windows\Fonts", name)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_one(theme, data):
    hid = theme["id"]
    chosen = None
    for lv in LEVELS:
        hp = os.path.join(shot.WORK, "pick_%s_lv%d.html" % (hid, lv))
        render.render_file(theme, data, hp, show_probe_script=True,
                           title_note="配色样张", compact=True, compact_level=lv)
        # 先用 measure 模式量内容自然高度（不受 min-height 撑高影响）
        _, nat_h = shot.probe(hp, W, 2400, measure=True)
        if nat_h <= H:
            # 再用正常布局取坐标，保证与截图完全对齐
            probes, page_h = shot.probe(hp, W, 2400)
            chosen = (lv, hp, probes, nat_h)
            break
        last = (lv, hp, probes if False else [], nat_h)

    if chosen is None:
        # 三级降级后仍超出：用最小内容强制收进画布，并如实记录
        lv, hp = last[0], last[1]
        probes, page_h = shot.probe(hp, W, 2400)
        chosen = (lv, hp, probes, last[3])

    lv, hp, probes, page_h = chosen
    png = os.path.join(shot.WORK, "pick_%s.png" % hid)
    bpg = os.path.join(shot.WORK, "pick_%s_bg.png" % hid)
    shot.shot(hp, png, W, H)
    shot.shot(hp, bpg, W, H, bg_only=True)

    os.makedirs(OUT, exist_ok=True)
    dst = os.path.join(OUT, "pick_%s_%s.png" % (theme["no"], hid))
    im = Image.open(png).convert("RGB")
    if im.size != (W * shot.SCALE, H * shot.SCALE):
        im = im.crop((0, 0, W * shot.SCALE, H * shot.SCALE))
    im.save(dst)

    res = C.analyze(bpg, probes, scale=shot.SCALE)
    return {"theme": theme, "png": dst, "level": lv, "page_h": page_h,
            "size": im.size, "results": res, "probes": len(probes)}


def make_grid(items, out_path, gap=24, margin=28, label_h=46):
    """2x2 拼图，用于一次性横向比较。"""
    ims = [Image.open(i["png"]).convert("RGB") for i in items]
    cw, ch = ims[0].size
    cell_h = ch + label_h
    Wc = margin * 2 + cw * 2 + gap
    Hc = margin * 2 + cell_h * 2 + gap
    canvas = Image.new("RGB", (Wc, Hc), "#E9EBEE")
    d = ImageDraw.Draw(canvas)
    f1, f2 = _font(26), _font(18, bold=False)

    for idx, (it, im) in enumerate(zip(items, ims)):
        r, col = divmod(idx, 2)
        x = margin + col * (cw + gap)
        y = margin + r * (cell_h + gap)
        d.rectangle([x, y, x + cw, y + label_h - 1], fill="#FFFFFF")
        th = it["theme"]
        label = "%s  %s" % (th["no"], th["name"])
        d.text((x + 16, y + 8), label, font=f1, fill="#1A1A1A")
        tw = d.textlength(label, font=f1)
        d.text((x + 26 + tw, y + 14), th["id"], font=f2, fill="#8A8F98")
        canvas.paste(im, (x, y + label_h))
        d.rectangle([x, y, x + cw - 1, y + cell_h - 1], outline="#D2D6DB")

    canvas.save(out_path)
    return canvas.size


def main():
    os.makedirs(shot.WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    data = SD.get_sample()
    print("=== 配色挑选缩略样张 %dx%d（2x 导出 %dx%d）===" % (W, H, W * 2, H * 2))

    items, all_res = [], []
    for th in T.THEMES:
        t = T.get_theme(th["id"])
        it = build_one(t, data)
        items.append(it)
        all_res.extend([dict(r, theme=th["id"]) for r in it["results"]])
        tag = "内容完整" if it["level"] == 0 else "降级到 L%d" % it["level"]
        print("  %s %-6s %dx%d  %s  文字块 %d  实测页高 %d"
              % (th["no"], th["name"], it["size"][0], it["size"][1],
                 tag, it["probes"], it["page_h"]))

    fails = [r for r in all_res if not r["pass"]]
    print("\n对比度：检查 %d 个文字块，不达标 %d 个" % (len(all_res), len(fails)))
    for f in fails:
        print("  ✗ %-16s %-10s %-16s %.2f / %.1f  字号%.0f"
              % (f["theme"], f["k"], f["text"][:14], f["ratio"], f["need"], f["fs"]))
    if not fails:
        mn = min(all_res, key=lambda r: r["ratio"] / r["need"])
        print("  全部达标，最低 %.2f（%s %s）" % (mn["ratio"], mn["theme"], mn["k"]))

    sizes = {i["size"] for i in items}
    print("\n尺寸一致性：%s" % ("全部 %dx%d" % tuple(list(sizes)[0]) if len(sizes) == 1
                             else "不一致 %s" % sizes))

    gp = os.path.join(OUT, "pick_compare_2x2.png")
    gs = make_grid(items, gp)
    print("对比拼图：%s  %dx%d" % (gp, gs[0], gs[1]))

    with open(os.path.join(OUT, "pick_report.json"), "w", encoding="utf-8") as f:
        json.dump({"size": [W * 2, H * 2], "total": len(all_res),
                   "fails": fails,
                   "items": [{"theme": i["theme"]["id"], "level": i["level"],
                              "page_h": i["page_h"], "file": i["png"]} for i in items],
                   "contrast": all_res}, f, ensure_ascii=False, indent=2)
    print("\n输出目录：%s" % OUT)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
