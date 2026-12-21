#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wechat-corpus-toolkit-plus 首次启动入口与环境自检。

第一次运行（推荐）:
    python start.py

它会依次做:
  1. 检查 Python 版本；不在项目 .venv 里时自动创建并切进去
  2. 检查依赖，缺的自动 pip install，已满足的直接跳过
  3. 检测浏览器与中文字体（海报需要，只提示不自动装）
  4. 首次运行时询问两件事：是否用 key 解密微信库、是否创建 wxlocal/source.local.txt
  5. 之后运行不再询问，直接显示状态；也可透传命令:
       python start.py daily                                  # 交互式生成日报（选主题、填署名）
       python start.py brief group --group <群标识> --date 2026-12-07 --theme 01 --out 输出目录

选项:
    --check    只检测，不安装、不询问、不写状态
    --yes      非交互，所有询问按推荐（是）
    --no-ask   跳过询问（按否处理）
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
FIRST_RUN = ROOT / "wxlocal" / "first_run.json"
PREFS = ROOT / "wxlocal" / "prefs.json"
POINTER = ROOT / "wxlocal" / "source.local.txt"
KEY_FILE = ROOT / "key_windows.txt"
DECRYPTED = ROOT / "decrypted"
DB = ROOT / "wxlocal" / "wxbase.db"

COMMANDS = {
    "brief": "extensions/wx-digest/engine/brief.py",
    "cli": "extensions/wx-digest/engine/cli.py",
    "refresh": "extensions/wx-digest/engine/refresh.py",
    "dossier": "wxlocal/analyze/group_dossier.py",
    "profile": "wxlocal/analyze/group_profile.py",
    "graph": "wxlocal/analyze/build_graph.py",
    "bootstrap": "wxlocal/bootstrap.py",
    "package": "scripts/package_corpus.py",
}

THEME_CHOICES = [
    ("01", "深海领航", "深海青金、航海探索、沉稳（阶段成果/重要分享）"),
    ("02", "碧海启航", "薄荷青绿、海洋光影、轻盈（群聊精华/每日学习日报）"),
    ("03", "紫霞烟岚", "东方暮色、低饱和灰紫、柔和（AI 前沿资讯/模型发布）"),
    ("04", "禅意暖陶", "人文科技、暖色杂志、东方禅意（深度分析/商业洞察）"),
]

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def in_project_venv() -> bool:
    try:
        return Path(sys.prefix).resolve() == VENV.resolve()
    except OSError:
        return False


def reexec_in_venv(argv: list[str]) -> None:
    py = venv_python()
    rc = subprocess.run([str(py), str(ROOT / "start.py"), *argv]).returncode
    raise SystemExit(rc)


def ensure_venv(argv: list[str]) -> None:
    """不在项目 .venv 里就创建并切过去；已存在则直接切。"""
    if in_project_venv():
        return
    py = venv_python()
    if not py.exists():
        if sys.version_info < (3, 10):
            print("✗ 需要 Python 3.10+，当前是 %s" % sys.version.split()[0])
            raise SystemExit(2)
        print("… 未发现项目虚拟环境，正在创建 .venv（使用 %s）" % sys.executable)
        p = subprocess.run([sys.executable, "-m", "venv", str(VENV)])
        if p.returncode != 0 or not py.exists():
            print("✗ 创建 .venv 失败：请确认 Python 安装完整（含 venv 模块），或手动运行:")
            print("    python -m venv .venv")
            raise SystemExit(2)
        print("✓ 已创建 .venv")
    reexec_in_venv(argv)


def required_specs() -> list[tuple[str, str, str]]:
    frida_spec = "frida==17.2.17" if sys.version_info < (3, 11) else "frida>=17,<18"
    return [
        ("mcp", "mcp[cli]>=1.0,<2", "MCP 服务"),
        ("frida", frida_spec, "提取微信 key"),
        ("Crypto", "pycryptodome", "SQLCipher 解密"),
        ("zstandard", "zstandard", "增量消息解压"),
        ("networkx", "networkx", "圈层图/关系网络"),
        ("matplotlib", "matplotlib", "圈层图出图"),
        ("numpy", "numpy>=1.24,<3", "海报渲染"),
        ("PIL", "Pillow>=10,<14", "海报渲染"),
    ]


def missing_modules() -> list[tuple[str, str, str]]:
    out = []
    for mod, spec, desc in required_specs():
        try:
            found = importlib.util.find_spec(mod) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            out.append((mod, spec, desc))
    return out


PIP_MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"


def install_missing(missing: list[tuple[str, str, str]]) -> bool:
    if not missing:
        return True
    specs = [s for _, s, _ in missing]
    print("… 缺少 %d 个依赖，正在安装: %s" % (len(missing), ", ".join(specs)))
    for extra in ([], ["-i", PIP_MIRROR]):
        p = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q",
             "--timeout", "15", "--retries", "1", *extra, *specs]
        )
        importlib.invalidate_caches()
        if p.returncode == 0 and not missing_modules():
            print("✓ 依赖安装完成")
            return True
        if not extra:
            print("… 默认源安装失败，改用国内镜像重试")
    left = missing_modules()
    if left:
        print("✗ 仍有依赖缺失: %s" % ", ".join(m for m, _, _ in left))
        print("  请检查网络后重新运行: python start.py")
    return False


def find_browser() -> str | None:
    if os.name == "nt":
        pf = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        pf86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        cands = [
            pf / "Google/Chrome/Application/chrome.exe",
            pf86 / "Google/Chrome/Application/chrome.exe",
            local / "Google/Chrome/Application/chrome.exe",
            pf86 / "Microsoft/Edge/Application/msedge.exe",
            pf / "Microsoft/Edge/Application/msedge.exe",
        ]
        for p in cands:
            if p.is_file():
                return str(p)
        return None
    if sys.platform == "darwin":
        cands = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ]
        for p in cands:
            if p.is_file():
                return str(p)
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def find_cjk_font() -> str | None:
    if os.name == "nt":
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
            p = fonts / name
            if p.is_file():
                return str(p)
        return None
    if sys.platform == "darwin":
        for p in (
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
        ):
            if Path(p).is_file():
                return p
        return None
    for p in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ):
        if Path(p).is_file():
            return p
    return None


def db_path() -> Path | None:
    if POINTER.is_file():
        try:
            p = Path(POINTER.read_text(encoding="utf-8").strip())
            if p.is_file():
                return p
        except OSError:
            pass
    return DB if DB.is_file() else None


def db_stats() -> tuple[Path | None, int | None, str | None]:
    p = db_path()
    if not p:
        return None, None, None
    try:
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            n, latest = con.execute("SELECT COUNT(*), MAX(ts_iso) FROM wx_messages").fetchone()
        finally:
            con.close()
        return p, n, latest
    except sqlite3.Error:
        return p, None, None


def decrypted_info() -> str | None:
    if not DECRYPTED.is_dir():
        return None
    latest = 0.0
    for root, _, files in os.walk(DECRYPTED):
        for name in files:
            try:
                latest = max(latest, (Path(root) / name).stat().st_mtime)
            except OSError:
                pass
    if not latest:
        return "存在"
    return datetime.fromtimestamp(latest).strftime("%Y-%m-%d %H:%M")


def load_first_run() -> dict | None:
    try:
        return json.loads(FIRST_RUN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ask(question: str, default: bool, auto: bool | None) -> bool:
    if auto is not None:
        return auto
    if not sys.stdin or not sys.stdin.isatty():
        return default
    hint = "[Y/n]" if default else "[y/N]"
    try:
        ans = input(f"{question} {hint} ").strip().lower()
    except EOFError:
        return default
    if not ans:
        return default
    return ans in ("y", "yes", "是", "1", "好", "可以")


def decrypt_wechat() -> bool:
    if os.name != "nt":
        print("… 自动解密仅支持 Windows；其他平台请按 README 使用对应脚本。")
        return False
    script = ROOT / "scripts" / "windows" / "decrypt_all.py"
    if not script.exists():
        print("✗ 找不到 scripts/windows/decrypt_all.py")
        return False
    print("… 正在解密微信库到 decrypted/（可能需要几十秒）")
    p = subprocess.run([sys.executable, "-X", "utf8", str(script)], cwd=str(ROOT))
    if p.returncode == 0:
        print("✓ 解密完成")
        return True
    print("✗ 解密失败（退出码 %d）。可运行 python start.py bootstrap --check 诊断。" % p.returncode)
    return False


def write_pointer() -> bool:
    if not DB.is_file():
        return False
    POINTER.parent.mkdir(parents=True, exist_ok=True)
    POINTER.write_text(str(DB.resolve()), encoding="utf-8")
    return True


def first_run_wizard(auto: bool | None) -> None:
    print("\n—— 首次运行引导（只问这一次）——")
    answers = {"decrypt": False, "source_local": False}

    if KEY_FILE.is_file() or (ROOT / "key.txt").is_file():
        print("检测到已保存的 key 文件。")
        if ask("现在用 key 解密微信库吗？（会刷新 decrypted/ 明文镜像）", True, auto):
            answers["decrypt"] = decrypt_wechat()
    else:
        print("未检测到 key_windows.txt。提 key 需要重启微信一次，请之后运行:")
        print("    python start.py bootstrap")

    if POINTER.is_file():
        print("wxlocal/source.local.txt 已存在，跳过。")
        answers["source_local"] = True
    elif DB.is_file():
        if ask(
            "检测到 wxlocal/wxbase.db。创建 wxlocal/source.local.txt 指向它，以后跑日报不用每次传 --db 吗？",
            True,
            auto,
        ):
            answers["source_local"] = write_pointer()
            if answers["source_local"]:
                print("✓ 已写入 wxlocal/source.local.txt")
    else:
        print("还没有 wxlocal/wxbase.db，暂不配置 source.local.txt（建库后再运行 start.py）。")

    state = {
        "version": 1,
        "completed": True,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        **answers,
    }
    FIRST_RUN.parent.mkdir(parents=True, exist_ok=True)
    FIRST_RUN.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print("✓ 首次引导完成，后续运行不再询问。")


def load_prefs() -> dict:
    try:
        data = json.loads(PREFS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(data: dict) -> None:
    PREFS.parent.mkdir(parents=True, exist_ok=True)
    PREFS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def ask_text(question: str, default: str, auto: bool | None) -> str:
    if auto is not None:
        return default
    try:
        ans = input(f"{question}（默认 {default}）: ").strip()
    except EOFError:
        return default
    return ans or default


def ask_yes(question: str, default: bool, auto: bool | None) -> bool:
    """daily 向导专用：非 tty（管道/脚本）也读取输入，EOF 时回退默认值。"""
    if auto is not None:
        return auto
    hint = "[Y/n]" if default else "[y/N]"
    try:
        ans = input(f"{question} {hint} ").strip().lower()
    except EOFError:
        return default
    if not ans:
        return default
    return ans in ("y", "yes", "是", "1", "好", "可以")


def normalize_theme(value: str) -> str | None:
    v = str(value or "").strip()
    if v in ("0", "不生成", "不生成海报", "md", "markdown", "无"):
        return "0"
    for no, name, _ in THEME_CHOICES:
        if v in (no, str(int(no)), name):
            return no
    return None


def list_groups_from_db() -> list[tuple[str, int, str]]:
    p = db_path()
    if not p:
        return []
    try:
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            return con.execute(
                "SELECT chat_raw, COUNT(*), MAX(ts_iso) FROM wx_messages "
                "WHERE chat_type='group' GROUP BY chat_raw ORDER BY COUNT(*) DESC"
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def daily_wizard(auto: bool | None) -> int:
    """交互式生成群日报：选群、日期、海报主题、页尾整理者署名。"""
    print("\n—— 生成日报 ——")
    groups = list_groups_from_db()
    if not groups:
        print("✗ 数据库里没有群消息，先导出并建库。")
        return 2
    if len(groups) == 1:
        room, n, latest = groups[0]
        print("群: %s（%s 条，最新 %s）" % (room, n, latest))
    else:
        for i, (room, n, latest) in enumerate(groups, 1):
            print("  %d. %s（%s 条，最新 %s）" % (i, room, n, latest))
        sel = ask_text("选择群编号", "1", auto)
        try:
            idx = int(sel)
        except ValueError:
            print("✗ 群编号无效: %s" % sel)
            return 2
        if not 1 <= idx <= len(groups):
            print("✗ 群编号超出范围: %s" % sel)
            return 2
        room, n, latest = groups[idx - 1]

    today = datetime.now().strftime("%Y-%m-%d")
    date = ask_text("日期 YYYY-MM-DD", today, auto)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        print("✗ 日期格式应为 YYYY-MM-DD: %s" % date)
        return 2

    print("可选主题（颜色和风格）:")
    for no, name, desc in THEME_CHOICES:
        print("  %s %s  %s" % (no, name, desc))
    print("   0 不生成海报（只出 Markdown）")
    prefs = load_prefs()
    default_theme = prefs.get("theme") or "02"
    theme_raw = ask_text("选择主题编号或名称", default_theme, auto)
    theme = normalize_theme(theme_raw)
    if theme is None:
        print("✗ 主题无法识别: %s" % theme_raw)
        return 2

    if ask_yes("海报页尾加整理者署名吗？", True, auto):
        default_by = prefs.get("compiled_by") or "群聊整理"
        compiled_by = ask_text("整理者署名", default_by, auto)
    else:
        compiled_by = ""

    save_prefs({"theme": theme, "compiled_by": compiled_by})
    out = ROOT / "wxlocal" / "reports"
    cmd = [
        sys.executable, "-X", "utf8",
        str(ROOT / "extensions" / "wx-digest" / "engine" / "brief.py"),
        "group", "--group", room, "--date", date, "--out", str(out),
        "--compiled-by", compiled_by,
    ]
    p = db_path()
    if p:
        cmd += ["--db", str(p)]
    if theme != "0":
        cmd += ["--theme", theme]
    print("… 生成中：主题=%s，整理者=%s" % (
        "不生成海报" if theme == "0" else theme + " " + dict((n, nm) for n, nm, _ in THEME_CHOICES)[theme],
        compiled_by or "（不加署名）",
    ))
    rc = subprocess.run(cmd, cwd=str(ROOT)).returncode
    if rc == 0:
        print("✓ 完成，输出在: %s" % out)
    else:
        print("✗ 生成失败（退出码 %d）" % rc)
    return rc


def print_environment() -> None:
    missing = missing_modules()
    total = len(required_specs())
    if missing:
        print("依赖      : ✗ 缺 %d/%d: %s" % (len(missing), total, ", ".join(m for m, _, _ in missing)))
    else:
        print("依赖      : ✓ %d/%d 就绪" % (total, total))
    browser = find_browser()
    print("浏览器    : %s" % (("✓ " + browser) if browser else "✗ 未找到 Chrome/Edge（海报需要，只影响出图）"))
    font = find_cjk_font()
    print("中文字体  : %s" % (("✓ " + font) if font else "✗ 未找到中文字体（海报需要，只影响出图）"))


def print_status(check_only: bool = False) -> None:
    print("== wechat-corpus-toolkit-plus ==")
    where = "项目 .venv" if in_project_venv() else "系统 Python（未使用项目 .venv）"
    print("Python    : %s（%s）" % (sys.version.split()[0], where))
    print_environment()

    p, n, latest = db_stats()
    if p is None:
        print("数据库    : ✗ 未找到 wxlocal/wxbase.db（先导出并建库）")
    elif n is None:
        print("数据库    : ✓ %s（表结构无法读取）" % p)
    else:
        print("数据库    : ✓ %s（%s 条，最新 %s）" % (p, n, latest or "未知"))

    pointer_state = "已配置" if POINTER.is_file() else "未配置"
    print("数据源配置: %s%s" % (pointer_state, (" -> " + str(db_path())) if POINTER.is_file() and db_path() else ""))
    print("key       : %s" % ("✓ key_windows.txt" if KEY_FILE.is_file() else "✗ 未找到 key_windows.txt"))
    dec = decrypted_info()
    print("明文镜像  : %s" % (("✓ decrypted/（最近更新 %s）" % dec) if dec else "✗ 未找到 decrypted/"))

    state = load_first_run()
    if state and state.get("completed"):
        print("首次引导  : ✓ 已完成（%s）" % state.get("completed_at", ""))
    else:
        print("首次引导  : 未完成（下次运行 python start.py 会引导）")

    if not check_only:
        print("\n常用命令:")
        print("  python start.py daily                                   # 交互式生成日报（选主题、填署名）")
        print("  python start.py brief group --group <群标识> --date 2026-12-07 --theme 01 --out 输出目录")
        print("  python start.py cli list-groups")
        print("  python start.py dossier --db wxlocal/wxbase.db --group <群标识>")
        print("  python start.py package --core --out 输出.zip")
        print("  python start.py --check   # 只检查环境")


def resolve_command(name: str) -> Path | None:
    if name in COMMANDS:
        return ROOT / COMMANDS[name]
    p = Path(name)
    if p.suffix == ".py":
        if p.is_file():
            return p
        if (ROOT / p).is_file():
            return ROOT / p
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--no-ask", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    opts, rest = parser.parse_known_args(argv)

    if opts.help:
        print(__doc__)
        return 0
    auto = True if opts.yes else (False if opts.no_ask else None)

    if opts.check:
        if not in_project_venv() and venv_python().exists():
            reexec_in_venv(argv)
        print_status(check_only=True)
        return 0

    ensure_venv(argv)

    missing = missing_modules()
    if missing:
        if not install_missing(missing):
            return 2

    state = load_first_run()
    if not (state and state.get("completed")):
        first_run_wizard(auto)
        print_status()
        return 0

    if rest:
        if rest[0] == "daily":
            return daily_wizard(auto)
        script = resolve_command(rest[0])
        if script is None:
            print("✗ 未知命令: %s" % rest[0])
            print("可用命令: " + ", ".join(sorted(COMMANDS)))
            print("也可以直接传脚本路径，例如: python start.py wxlocal/analyze/build_overview_page.py")
            return 2
        if not script.exists():
            print("✗ 找不到脚本: %s" % script)
            return 2
        p = subprocess.run([sys.executable, "-X", "utf8", str(script), *rest[1:]], cwd=str(ROOT))
        return p.returncode

    print_status()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
