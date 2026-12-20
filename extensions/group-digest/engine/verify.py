# -*- coding: utf-8 -*-
"""验收脚本：主题选择、边界数据、文字溢出、对比度、非交互。

运行：python verify.py
"""

import os
import sys

os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from PIL import Image

import render
import shot
import themes as T
import sample_data as SD
import contrast as C

OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "themes"))
FAILS = []


def ok(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        FAILS.append(msg)
    return cond


def check_theme_selection():
    print("\n[1] 主题选择：编号 / 中文名 / 英文 ID / auto")
    a = T.get_theme("01")
    b = T.get_theme("深海领航")
    c = T.get_theme("deep_voyage")
    d = T.get_theme("DEEP_VOYAGE")
    ok(a and b and c and d and a["id"] == b["id"] == c["id"] == d["id"] == "deep_voyage",
       "01 / 深海领航 / deep_voyage / DEEP_VOYAGE 均解析到同一主题")

    ok(T.get_theme("02")["name"] == "碧海启航", "编号 02 解析正确")
    ok(T.get_theme("紫霞烟岚")["id"] == "purple_mist", "中文名解析正确")
    ok(T.get_theme("zen_terracotta")["id"] == "zen_terracotta", "英文 ID 解析正确")

    t, why = T.resolve(None, "群聊精华日报")
    ok(t["id"] == "light_voyage", "auto + 群聊精华 → 碧海启航  (%s)" % why)
    t, why = T.resolve("auto", "AI 模型发布")
    ok(t["id"] == "purple_mist", "auto + AI 模型发布 → 紫霞烟岚")
    t, why = T.resolve("auto", "深度商业复盘")
    ok(t["id"] == "zen_terracotta", "auto + 深度商业复盘 → 禅意暖陶")
    t, why = T.resolve("auto", "航海阶段战报")
    ok(t["id"] == "deep_voyage", "auto + 航海阶段战报 → 深海领航")
    t, why = T.resolve("auto", "随便什么")
    ok(t["id"] == "light_voyage", "auto 未命中时回落 02，不抛错")

    try:
        T.resolve("主题九")
        ok(False, "未知主题应报错")
    except ValueError:
        ok(True, "未知主题抛 ValueError，不会静默用错配色")


def check_no_prompt():
    print("\n[2] 非交互：不等待用户输入")
    here = os.path.dirname(os.path.abspath(__file__))
    bad = []
    for fn in ("build.py", "render.py", "themes.py", "shot.py", "contrast.py"):
        p = os.path.join(here, fn)
        with open(p, encoding="utf-8") as f:
            src = f.read()
        for token in ("input(", "raw_input(", "getpass", "askyesno"):
            if token in src:
                bad.append("%s 含 %s" % (fn, token))
    ok(not bad, "构建链路无任何交互式等待" + ("（%s）" % bad if bad else ""))


def check_boundary():
    print("\n[3] 边界数据：缺失统计 / 超长文本 / 条数翻倍 / 空列表")
    theme = T.get_theme("02")
    for case in SD.BOUNDARY_CASES:
        data = SD.get_boundary(case)
        desc = SD.BOUNDARY_CASES[case]["desc"]
        hp = os.path.join(shot.WORK, "bnd_%s.html" % case)
        render.render_file(theme, data, hp, show_probe_script=True)
        probes, page_h = shot.probe(hp, render.CANVAS_W, 12000)
        png = os.path.join(shot.WORK, "bnd_%s.png" % case)
        shot.shot(hp, png, render.CANVAS_W, page_h + 24)

        # 溢出：任何文字块右边界超出画布，或纵向超出页面
        over = [p for p in probes
                if p["x"] + p["w"] > render.CANVAS_W + 1
                or p["y"] + p["h"] > page_h + 1]
        # 空内容：0 宽高的可见文字块
        zero = [p for p in probes if p["w"] < 1 or p["h"] < 1]

        im = Image.open(png).convert("RGB")
        im.crop((0, 0, im.width, min(im.height, int(page_h * shot.SCALE)))).save(
            os.path.join(OUT, "boundary_%s.png" % case))

        msg = "%-16s 文字块 %2d，页面高 %d" % (desc, len(probes), page_h)
        if over:
            msg += "，溢出 %d 处：%s" % (
                len(over), ", ".join("%s(%.0f)" % (o["k"], o["x"] + o["w"]) for o in over[:3]))
        if zero:
            msg += "，零尺寸 %d 处" % len(zero)
        ok(not over and not zero, msg)


def check_preview_matches_config():
    print("\n[4] 预览图与主题配置一致：抽查实际像素色")
    import colors as COL
    for th in T.THEMES:
        full = T.get_theme(th["id"])
        png = os.path.join(OUT, "theme_%s_%s.png" % (th["no"], th["id"]))
        im = Image.open(png).convert("RGB")
        a = np.asarray(im)
        # 取页面最底部一行的中位色，应接近 bg_to（叠加底部装饰后略有偏移）
        row = a[-3, 200:1000].astype(int)
        med = tuple(int(np.median(row[:, i])) for i in range(3))
        target = COL.hex_to_rgb(full["colors"]["bg_to"])
        dist = sum(abs(med[i] - target[i]) for i in range(3))
        ok(dist < 120, "%s 底部背景 %s vs 配置 %s 偏差 %d" % (
            th["no"], "#%02X%02X%02X" % med, full["colors"]["bg_to"], dist))


def check_contrast_reported():
    print("\n[5] 对比度报告")
    p = os.path.join(OUT, "contrast_report.json")
    if not os.path.exists(p):
        ok(False, "缺少 contrast_report.json，请先运行 build.py")
        return
    import json
    with open(p, encoding="utf-8") as f:
        rep = json.load(f)
    ok(rep["total"] > 0, "覆盖四主题实际文字片段")
    ok(not rep["fails"], "无对比度不达标项")
    mn = min(rep["items"], key=lambda r: r["ratio"] / r["need"])
    ok(mn["ratio"] >= mn["need"], "最低项 %.2f ≥ 要求 %.1f（%s %s）" % (
        mn["ratio"], mn["need"], mn["theme"], mn["k"]))


def main():
    os.makedirs(shot.WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    check_theme_selection()
    check_no_prompt()
    check_boundary()
    check_preview_matches_config()
    check_contrast_reported()

    print()
    if FAILS:
        print("验收未通过，共 %d 项：" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("验收全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
