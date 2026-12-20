# -*- coding: utf-8 -*-
"""跨平台中文字体查找。

只给早期样张工具（build.py / pick.py）用；
主链路海报渲染走 HTML CSS font-family，由浏览器负责找字体。
"""

import os
from PIL import ImageFont

# 顺序即优先级；找不到时明确失败，不能把缺字当成成功。
_CANDIDATES = [
    (r"C:\Windows\Fonts\msyhbd.ttc", True),
    (r"C:\Windows\Fonts\msyh.ttc", False),
    (r"C:\Windows\Fonts\simhei.ttf", False),
    ("/System/Library/Fonts/PingFang.ttc", False),
    ("/System/Library/Fonts/STHeiti Light.ttc", False),
    ("/System/Library/Fonts/Hiragino Sans GB.ttc", False),
    ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", False),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", False),
    ("/usr/share/fonts/truetype/arphic/uming.ttc", False),
]


def get_font(size, bold=True):
    """返回已知中文字体；缺少字体时给出可操作的错误。"""
    paths = [p for p, b in _CANDIDATES if b == bold] + \
            [p for p, b in _CANDIDATES if b != bold]
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    raise RuntimeError("未找到中文字体，请安装 Noto Sans CJK、微软雅黑或苹方后重试。")
