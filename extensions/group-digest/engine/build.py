# -*- coding: utf-8 -*-
"""一键生成四套主题预览样张 + 2x2 对比图 + 对比度报告。

用法：
    python build.py                # 生成四套 + 对比图
    python build.py --only 02      # 只生成某一套
    python build.py --no-check     # 跳过对比度实测（不建议）
"""

import argparse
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
OUT = os.path.abspath(os.path.join(HERE, "..", "themes"))
CANVAS_W = render.CANVAS_W


def crop_to_content(png_path):
    im = Image.open(png_path).convert("RGB")
    W, H = im.size
    a = np.asarray(im)
    bg = a[-1, 5].astype(int)
    diff = np.abs(a.astype(int) - bg).sum(axis=2).max(axis=1)
    rows = np.where(diff > 10)[0]
    bottom = (int(rows[-1]) + 24) if len(rows) else H
    bottom = min(H, bottom)
    im2 = im.crop((0, 0, W, bottom))
    im2.save(png_path)
    return im2.size


def crop_pair(png_path, bg_path, bottom):
    """把正常图与背景图裁到同一高度，保证坐标仍对齐。"""
    for p in (png_path, bg_path):
        im = Image.open(p).convert("RGB")
        im.crop((0, 0, im.width, min(im.height, bottom))).save(p)


def build_one(theme, data, do_check=True, verbose=True):
    hid = theme["id"]
    hp = os.path.join(shot.WORK, hid + ".html")
    render.render_file(theme, data, hp, show_probe_script=True,
                       title_note="主题预览")

    probes, page_h = shot.probe(hp, CANVAS_W, 9000)
    png = os.path.join(shot.WORK, hid + ".png")
    bpg = os.path.join(shot.WORK, hid + "_bg.png")
    win_h = page_h + 24
    shot.shot(hp, png, CANVAS_W, win_h)
    if do_check:
        shot.shot(hp, bpg, CANVAS_W, win_h, bg_only=True)

    # 画布高度统一取页面实际布局高度（含底部地平线带），
    # 不按「内容底边」检测，否则各主题底部装饰不同会导致四张高度不一
    im = Image.open(png).convert("RGB")
    target = int(round(page_h * shot.SCALE))
    if target > 200:
        bottom = min(im.height, target)
    else:
        a = np.asarray(im)
        bgc = a[-1, 5].astype(int)
        diff = np.abs(a.astype(int) - bgc).sum(axis=2).max(axis=1)
        rows = np.where(diff > 10)[0]
        bottom = (int(rows[-1]) + 26) if len(rows) else im.height
        bottom = min(im.height, bottom)

    dst = os.path.join(OUT, "theme_%s_%s.png" % (theme["no"], hid))
    os.makedirs(OUT, exist_ok=True)
    Image.open(png).convert("RGB").crop((0, 0, im.width, bottom)).save(dst)
    if do_check:
        Image.open(bpg).convert("RGB").crop((0, 0, im.width, bottom)).save(bpg)

    res = []
    if do_check:
        res = C.analyze(bpg, probes, scale=shot.SCALE)
        if verbose:
            print(C.report_text("%s %s" % (theme["no"], theme["name"]), res))

    size = Image.open(dst).size
    if verbose:
        print("  输出 %s  %dx%d" % (os.path.basename(dst), size[0], size[1]))
    return {"theme": theme, "png": dst, "size": size, "results": res,
            "probes": len(probes)}


def _font(size, bold=True):
    for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "msyh.ttc",
                 "simhei.ttf"):
        p = os.path.join(r"C:\Windows\Fonts", name)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def make_compare(items, out_path, gap=26, margin=34, label_h=54):
    """2x2 对比图。四张统一缩放到相同高度，保证公平比较。"""
    ims = [Image.open(i["png"]).convert("RGB") for i in items]
    target_h = min(im.height for im in ims)
    scaled = []
    for im in ims:
        if im.height != target_h:
            w = int(round(im.width * target_h / im.height))
            im = im.resize((w, target_h), Image.LANCZOS)
        scaled.append(im)

    cell_w = max(im.width for im in scaled)
    cell_h = target_h + label_h
    W = margin * 2 + cell_w * 2 + gap
    H = margin * 2 + cell_h * 2 + gap
    canvas = Image.new("RGB", (W, H), "#E9EBEE")
    d = ImageDraw.Draw(canvas)
    f_big = _font(24)
    f_small = _font(17, bold=False)

    for idx, (item, im) in enumerate(zip(items, scaled)):
        r, c = divmod(idx, 2)
        x = margin + c * (cell_w + gap)
        y = margin + r * (cell_h + gap)
        # 标签条
        d.rectangle([x, y, x + cell_w, y + label_h - 1], fill="#FFFFFF")
        th = item["theme"]
        d.text((x + 16, y + 9), "%s  %s" % (th["no"], th["name"]),
               font=f_big, fill="#1A1A1A")
        tw = d.textlength("%s  %s" % (th["no"], th["name"]), font=f_big)
        d.text((x + 26 + tw, y + 16), th["id"], font=f_small, fill="#8A8F98")
        # 海报
        canvas.paste(im, (x, y + label_h))
        d.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], outline="#D2D6DB")

    canvas.save(out_path)
    return out_path, canvas.size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="只生成指定主题：01/02/03/04 或 ID")
    ap.add_argument("--no-check", action="store_true")
    args = ap.parse_args()

    os.makedirs(shot.WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    data = SD.get_sample()

    picked = [T.get_theme(x["id"]) for x in T.THEMES]
    if args.only:
        t = T.get_theme(args.only)
        if not t:
            print("未知主题：%s" % args.only)
            return 1
        picked = [t]

    print("=== 生成预览样张（同一份示例数据，画布 %dpx，2x 导出）===" % CANVAS_W)
    items = []
    for th in picked:
        items.append(build_one(th, data, do_check=not args.no_check))

    all_results = []
    if not args.no_check:
        print()
        print("=== 对比度实测汇总（WCAG AA：正文 4.5:1，大字 3:1）===")
        for it in items:
            all_results.extend([dict(r, theme=it["theme"]["id"]) for r in it["results"]])
        fails = [r for r in all_results if not r["pass"]]
        print("检查 %d 个文字块，不达标 %d 个" % (len(all_results), len(fails)))
        if fails:
            for f in fails:
                print("  ✗ %-12s %-10s %-18s %.2f / %.1f  字号%.0f"
                      % (f["theme"], f["k"], f["text"][:16], f["ratio"], f["need"], f["fs"]))
        else:
            print("  全部达标")
        worst = sorted(all_results, key=lambda r: r["ratio"] / r["need"])[:5]
        print("  最紧的五项：")
        for w in worst:
            print("    %-12s %-10s %.2f（需 %.1f）"
                  % (w["theme"], w["k"], w["ratio"], w["need"]))

        with open(os.path.join(OUT, "contrast_report.json"), "w", encoding="utf-8") as f:
            json.dump({"total": len(all_results),
                       "fails": [r for r in all_results if not r["pass"]],
                       "min5": worst, "items": all_results},
                      f, ensure_ascii=False, indent=2)

    if len(items) == 4:
        cp, csize = make_compare(items, os.path.join(OUT, "compare_2x2.png"))
        print()
        print("对比图：%s  %dx%d" % (cp, csize[0], csize[1]))

    print()
    print("完成。输出目录：%s" % OUT)
    return 1 if any(not r["pass"] for r in all_results) else 0


if __name__ == "__main__":
    sys.exit(main())
