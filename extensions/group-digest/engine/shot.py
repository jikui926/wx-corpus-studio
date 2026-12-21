# -*- coding: utf-8 -*-
"""用本机 Edge headless 渲染：取布局探针 + 截正常图 + 截纯背景图。

坐标一致性约定：dump-dom 与截图必须使用相同的 window 宽度和
device-scale-factor，否则 rect 与像素对不上。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
from pathlib import Path
from browser_lock import browser_lock


def _browser_candidates():
    """浏览器候选：环境变量 > PATH > 各平台常见安装路径。

    同时支持 Edge / Chrome / Chromium 与 Windows / macOS / Linux，
    别人下载后只要有其中任意一个浏览器就能跑。
    """
    out = []
    for env in ("CHROME_BIN", "EDGE_PATH", "CHROMIUM_PATH"):
        p = os.environ.get(env)
        if p:
            out.append(p)
    for name in ("msedge", "msedge.exe", "google-chrome", "chrome",
                 "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            out.append(p)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        out.append(str(Path(os.environ["LOCALAPPDATA"]) / "Google/Chrome/Application/chrome.exe"))
    out += [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    ]
    return out


SCALE = 2
# 中间文件放系统临时目录，不依赖任何外置工作目录：
# 别人下载后无需预先创建某个固定盘符下的目录。
_TEMP = tempfile.TemporaryDirectory(prefix="chat_digest_engine_", ignore_cleanup_errors=True)
WORK = _TEMP.name
# 按进程隔离 profile：避免边界测试与其它截图任务并发时抢占同一个用户目录


def edge_path():
    for p in _browser_candidates():
        if p and os.path.exists(p):
            return p
    raise RuntimeError(
        "未找到 Edge/Chrome/Chromium，请安装其一，"
        "或设置环境变量 CHROME_BIN 指向浏览器可执行文件。"
    )


def _run(args, timeout=40, budget=5000):
    """启动一次 headless Edge。

    budget 是 virtual-time-budget（毫秒）。测量页只有注入的同步脚本，
    没有动画/网络请求，800ms 足够；截图页要等字体渲染，保持 5000ms。
    """
    with browser_lock():
        for attempt in range(2):
            # A fresh profile per invocation prevents hand-off to a browser that
            # is still shutting down after a preceding measurement/screenshot.
            profile=tempfile.mkdtemp(prefix='profile_',dir=WORK)
            cmd = [edge_path(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                   "--no-first-run", "--no-default-browser-check",
                   "--disable-extensions", "--disable-background-networking",
                   "--user-data-dir=" + profile,
                   "--force-device-scale-factor=%d" % SCALE] + args
            try:
                r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,timeout=timeout)
            except subprocess.TimeoutExpired:
                if attempt==0:
                    print('浏览器超时，使用新的临时配置重试一次。',flush=True)
                    continue
                raise RuntimeError('浏览器连续两次超时；请关闭占用资源的出图任务后重试')
            screenshot=next((a.split('=',1)[1] for a in args if a.startswith('--screenshot=')),None)
            valid=(r.returncode==0 and (os.path.isfile(screenshot) if screenshot else bool(r.stdout) if '--dump-dom' in args else True))
            if not valid:
                if attempt==0:
                    print('浏览器未返回有效输出，使用新的临时配置重试一次。',flush=True)
                    continue
                detail=r.stderr.decode('utf-8','replace')[-1200:]
                detail=re.sub(r'[A-Fa-f0-9]{32,}','[REDACTED]',detail)
                raise RuntimeError("浏览器输出失败，退出码 %d：%s" % (r.returncode,detail))
            return r.stdout


def to_url(path, bg_only=False, measure=False):
    url = Path(path).resolve().as_uri()
    qs = []
    if bg_only:
        qs.append("bg=1")
    if measure:
        qs.append("measure=1")
    if qs:
        url += "?" + "&".join(qs)
    return url


def probe(html_path, width=640, height=9000, measure=False):
    """返回 (probes, page_height)。probes 为 CSS px 坐标。

    measure=True 时先解除 min-height/flex 撑高，量出内容自然高度，
    用于判断紧凑版能否装进固定画布。
    """
    raw = _run(["--window-size=%d,%d" % (width, height),
                "--virtual-time-budget=5000",
                "--dump-dom", to_url(html_path, measure=measure)])
    txt = raw.decode("utf-8", "ignore")
    # 注意：脚本源码里也含 id="__probe"，必须取最后一个（真正挂载的 div）
    m = None
    for m in re.finditer(r'id="__probe"[^>]*>([^<]*)<', txt):
        pass
    if not m or not m.group(1).strip():
        raise RuntimeError("未能取到布局探针，页面可能未执行脚本")
    data = json.loads(urllib.parse.unquote(m.group(1)))
    return data["items"], int(data["h"])


_HEIGHT_JS = '''<script>(function(){
function b(){
  var d=document.createElement("div");
  d.id="__probe"; d.style.display="none";
  d.textContent=encodeURIComponent(JSON.stringify({
    w:document.documentElement.scrollWidth,
    h:document.body.scrollHeight, items:[]}));
  document.body.appendChild(d);
}
if(document.readyState==="complete") b();
else window.addEventListener("load", b);
})();</script>'''


def probe_height(html_path, width=677, height=24000):
    """给没有探针脚本的页面（如公众号版 HTML）量出整页高度。"""
    with open(html_path, encoding="utf-8") as f:
        s = f.read()
    if "__probe" not in s:
        s = s.replace("</body>", _HEIGHT_JS + "</body>") if "</body>" in s \
            else s + _HEIGHT_JS
    import tempfile

    tmp = os.path.join(WORK,
                       "_wb_height_%d.html" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(s)
    return probe(tmp, width, height)[1]


_MEASURE_JS = '''<script>(function(){
function m(){
  var sels=%s, out={};
  for(var i=0;i<sels.length;i++){
    var el=null;
    try { el=document.querySelector(sels[i]); } catch(e) {}
    out[sels[i]] = el ? {h:el.getBoundingClientRect().height,
                         w:el.getBoundingClientRect().width,
                         top:el.getBoundingClientRect().top}
                      : {h:0,w:0,top:0};
  }
  var d=document.createElement("div");
  d.id="__mh";
  d.textContent=encodeURIComponent(JSON.stringify(out));
  document.body.appendChild(d);
}
if(document.readyState==="complete") m();
else window.addEventListener("load", m);
})();</script>'''


def measure_selectors(html_path, selectors, width=1080, height=6000):
    """一次启动量多个选择器的真实渲染高度（CSS px）。

    比逐个量快得多：原先量 .inner 和 .foot 要启动两次浏览器，
    现在只需一次。virtual-time-budget 也压到 800ms——测量脚本是同步的，
    没有动画和网络请求，5 秒纯属浪费。

    返回 [(h, w), ...]，顺序与 selectors 一致。
    """
    import json as _json
    import urllib.parse as _up

    import tempfile

    with open(html_path, encoding="utf-8") as f:
        s = f.read()
    js = _MEASURE_JS % _json.dumps(selectors)
    s = s.replace("</body>", js + "</body>") if "</body>" in s else s + js
    # 固定临时文件、反复覆盖，不逐次删除：
    # 边界测试一轮要测上千次，逐次 remove 会触发系统的批量删除保护。
    tmp = os.path.join(WORK,
                       "_wb_measure_%d.html" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(s)
    raw = _run(["--window-size=%d,%d" % (width, height),
                "--virtual-time-budget=800",
                "--dump-dom", to_url(tmp)])
    txt = raw.decode("utf-8", "ignore")
    m = None
    for m in re.finditer(r'id="__mh"[^>]*>([^<]*)<', txt):
        pass
    if not m or not m.group(1).strip():
        raise RuntimeError("未能量到元素高度: %s" % selectors)
    d = _json.loads(_up.unquote(m.group(1)))
    return [(float(d[k]["h"]), float(d[k]["w"])) for k in selectors]


def measure_selector(html_path, selector, width=1080, height=6000):
    """量单个选择器的渲染高度（CSS px）。兼容旧调用。"""
    return measure_selectors(html_path, [selector], width, height)[0]


def shot(html_path, out_png, width=640, height=None, bg_only=False):
    h = height or 6000
    out_png = os.path.abspath(out_png)
    d = os.path.dirname(out_png)
    if d:
        os.makedirs(d, exist_ok=True)
    if os.path.exists(out_png):
        os.remove(out_png)
    _run(["--window-size=%d,%d" % (width, h),
          "--virtual-time-budget=5000",
          "--screenshot=" + out_png,
          to_url(html_path, bg_only)])
    if not os.path.exists(out_png):
        raise RuntimeError("截图失败: " + out_png)
    return out_png
