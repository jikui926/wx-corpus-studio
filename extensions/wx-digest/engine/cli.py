"""wx-digest CLI: multi-group daily / weekly Markdown digest with traceable sources.

Commands:
  wx-digest list-groups [--db PATH | --messages PATH] [--include-direct]
  wx-digest today | yesterday | date YYYY-MM-DD | week [--start --end]
  wx-digest info
  wx-digest themes

Every digest command accepts:
  --db PATH | --messages PATH   data source (default: <repo>/wxlocal/wxbase.db)
  --groups A,B                  only these groups (slug or display name)
  --ai                          explicitly allow sending selected messages to a model
  --no-ai                       extractive draft only, never call a model
  --include-direct              include 1v1 private chats (default: groups only)
  --out PATH                    output file or directory
  --max-chars N                 per-chunk character budget (default 6000)
  --workers N                   parallel group summarization (default 4)
  --max-points N                max bullet points per group (default 5)
  --poster                      single-day digests only: also render one PNG poster per
                                group through extensions/group-digest (subprocess)
  --poster-dir PATH             poster root (default: <report dir>/posters/)
  --theme NAME                  poster theme: auto (default), 01-04 or Chinese names
  --compiled-by NAME            poster page-bottom: compiler credit (or WX_DIGEST_COMPILED_BY)
  --source-label TEXT           poster page-bottom: data source line (default: group + source + date)
  --motto TEXT                  poster page-bottom: encouraging quote (default: built-in pool by date+group;
                                pass "" to disable)
  --motto-by TEXT               poster page-bottom: quote attribution
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import tempfile
import sys
from datetime import datetime, timedelta
from pathlib import Path

import corpus
import llm
import report as report_mod
import summarize

REPO_ROOT = Path(__file__).resolve().parents[3]
if (REPO_ROOT / 'extensions/group-digest/engine/themes.py').is_file():
    import poster as poster_mod
else:
    poster_mod = None

DEFAULT_DB = REPO_ROOT / 'wxlocal' / 'wxbase.db'
DEFAULT_OUT_DIR = REPO_ROOT / 'wxlocal' / 'reports' / 'digest'


def _utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def _parse_date(s):
    return corpus.parse_day(s)


def _source_kind(args):
    if args.messages:
        return 'messages', Path(args.messages)
    if args.db:
        return 'db', Path(args.db)
    pointer = REPO_ROOT / 'wxlocal' / 'source.local.txt'
    if pointer.is_file():
        path = Path(pointer.read_text(encoding='utf-8-sig').strip())
        if not path.is_absolute() or str(path).startswith(('//', chr(92) * 2)):
            raise ValueError('source.local.txt 需指向本地分析库的绝对路径')
        return 'db', path
    return 'db', DEFAULT_DB


def _available_groups(kind, path, include_direct):
    return corpus.db_groups(path, include_direct) if kind == 'db' else corpus.json_groups(path, include_direct)


def _pick_groups(args, groups):
    if not groups:
        return []
    if not args.groups:
        return [g['group'] for g in groups]
    names = [g['group'] for g in groups]
    labels = {g['group']: g['label'] for g in groups}
    picked = []
    for raw in args.groups.split(','):
        q = raw.strip()
        if not q:
            continue
        slug = corpus._resolve_group(names, labels, q)
        if slug not in picked:
            picked.append(slug)
    return picked


def _collect_evidences(args, start, end, source, coverage):
    kind, path = source
    include_direct = bool(getattr(args, 'include_direct', False))
    def select(groups):
        slugs = _pick_groups(args, groups)
        chosen = set(slugs)
        coverage.extend(g for g in groups if g['group'] in chosen)
        return slugs

    if kind == 'messages':
        return corpus.json_batch(path, start, end, include_direct, select)
    slugs = select(corpus.db_groups(path, include_direct))
    evidences = []
    for slug in slugs:
        ev = corpus.from_db(path, slug, start, end, include_direct=include_direct)
        if ev['messages']:
            evidences.append(ev)
    return evidences


def _output_path(out, label):
    default_name = label.replace(' ~ ', '_').replace(' ', '_') + '_report.md'
    if out:
        p = Path(out)
        if p.is_dir() or str(out).endswith(('/', '\\')) or not p.suffix:
            return p / default_name
        return p
    return DEFAULT_OUT_DIR / default_name


def _run_digest(args, start, end, kind):
    if getattr(args, 'poster', False) and args.include_direct:
        raise ValueError('海报不可包含私聊')
    label = start.isoformat() if start == end else '%s ~ %s' % (start.isoformat(), end.isoformat())
    out_path = _output_path(args.out, label)
    source = _source_kind(args)
    if out_path.resolve() == source[1].resolve():
        raise ValueError('报告不能覆盖数据源')
    print('📅 生成 %s 的群聊%s' % (label, kind))
    coverage = []
    evidences = _collect_evidences(args, start, end, source, coverage)
    warnings = []
    for group in coverage:
        if not group['first'] or not group['last']:
            warnings.append('有会话缺少时间范围，无法确认覆盖。')
            continue
        first, last = (corpus.parse_time(group[k]).date() for k in ('first', 'last'))
        if start < first or end > last:
            warnings.append(f"{group['group']} 可见记录为 {first} 至 {last}，请求超出范围，不能确认缺失日期是否有消息。")
    for warning in warnings:
        print(warning, file=sys.stderr)
    if not evidences:
        print('本地快照没有匹配记录，未生成报告。请检查数据源、会话和日期。', file=sys.stderr)
        return 3
    total = sum(len(ev['messages']) for ev in evidences)
    print('📊 共 %d 个群，%d 条消息' % (len(evidences), total))

    no_ai = not args.ai
    cfg = None if no_ai else llm.from_env()
    if not no_ai and not cfg.available:
        print('⚠️  未配置模型 Key（WX_DIGEST_API_KEY / OPENAI_API_KEY），自动降级为摘录草稿（等同 --no-ai）',
              file=sys.stderr)
        no_ai = True

    chat_fn = None
    if not no_ai:
        print('🤖 正在调用已配置的模型...')
        chat_fn = lambda prompt, max_tokens=800: llm.chat(prompt, max_tokens=max_tokens, config=cfg)

    rep = summarize.build_report(
        evidences, label, kind, chat_fn=chat_fn,
        workers=getattr(args, 'workers', 4), max_chars=getattr(args, 'max_chars', 6000),
        max_points=getattr(args, 'max_points', 5))
    md = report_mod.render_markdown(rep, {ev['group']: ev for ev in evidences})

    if warnings:
        md += '\n' + '\n'.join('> 覆盖提醒：' + w for w in warnings) + '\n'
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out_path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(md, encoding='utf-8')
        tmp.replace(out_path)
    finally:
        tmp.unlink(missing_ok=True)

    mode = report_mod.MODE_TEXT.get(rep['mode'], rep['mode'])
    print('✅ 已生成：%s' % out_path)
    print('   生成方式：%s' % mode)
    for g in rep['groups']:
        for w in g.get('warnings', []):
            print('   ⚠️  %s：%s' % (g['label'], w))

    if getattr(args, 'poster', False):
        return _render_posters(args, rep, evidences, start, end, out_path)
    return 0


def _render_posters(args, rep, evidences, start, end, out_path):
    """Render one group-digest poster per group for a single-day digest."""
    if start != end:
        raise ValueError('周报不支持 --poster，请用 date 命令按单日生成海报')
    src_kind, src_path = _source_kind(args)
    if src_kind == 'messages' and corpus.is_chatlog_json(src_path):
        raise ValueError('chatlog-keeper JSON 不支持 --poster，请改用 --db 或标准消息 JSON')
    poster_root = Path(args.poster_dir) if getattr(args, 'poster_dir', None) else out_path.parent / 'posters'
    theme = getattr(args, 'theme', None) or 'auto'
    compiled_by = getattr(args, 'compiled_by', None) or os.environ.get('WX_DIGEST_COMPILED_BY') or None
    failures = []
    for g, ev in zip(rep['groups'], evidences):
        gdir = poster_root / poster_mod.safe_dirname(g['group'])
        try:
            signoff = poster_mod.make_signoff(
                ev, start.isoformat(), compiled_by=compiled_by,
                motto=getattr(args, 'motto', None), motto_by=getattr(args, 'motto_by', None),
                source_label=getattr(args, 'source_label', None))
            res = poster_mod.render_poster(ev, g, day=start.isoformat(), source_kind=src_kind,
                                           source_path=src_path, out_dir=gdir, theme=theme,
                                           signoff=signoff)
        except Exception as e:  # one failed poster must not hide the others, but must fail loudly
            failures.append('%s：%s' % (g['label'], e))
            print('❌ 海报失败 %s：%s' % (g['label'], e), file=sys.stderr)
        else:
            label = 'AI 归纳' if res.get('reviewed') else 'group-digest 摘录草稿'
            print('🖼️  海报（%s）：%s' % (label, res['png']))
    if failures:
        print('海报生成失败 %d/%d 个群：%s' % (len(failures), len(rep['groups']), '；'.join(failures)),
              file=sys.stderr)
        return 2
    print('🖼️  海报输出目录：%s' % poster_root)
    return 0


def cmd_list_groups(args):
    kind, path = _source_kind(args)
    groups = _available_groups(kind, path, bool(args.include_direct))
    print(json.dumps(groups, ensure_ascii=False, indent=2))
    return 0


def cmd_themes(args):
    """List the 4 poster themes provided by extensions/group-digest."""
    engine = poster_mod.engine_dir()
    if not (engine / 'themes.py').is_file():
        raise ValueError('未找到 group-digest 扩展（%s）；请确认仓库完整' % engine)
    code = 'import sys; sys.path.insert(0, %r); import themes; themes.list_themes()' % str(engine)
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', env=env)
    if proc.returncode != 0:
        raise ValueError('读取海报主题失败：%s' % (proc.stderr or proc.stdout).strip()[:300])
    print(proc.stdout.rstrip())
    print('')
    print('用法：--poster --theme 01|02|03|04 或中文名；默认 auto（按内容类型匹配，未命中回落 02 碧海启航）')
    return 0


def cmd_info(args):
    kind, path = _source_kind(args)
    groups = _available_groups(kind, path, True)
    cfg = llm.from_env()
    total = sum(g['messages'] for g in groups)
    first = min((g['first'] for g in groups if g['first']), default=None)
    last = max((g['last'] for g in groups if g['last']), default=None)
    print('📄 数据源：%s（%s）' % (path, 'wxbase.db' if kind == 'db' else 'messages json'))
    print('📊 会话数：%d（群 %d / 私聊 %d），消息总数：%d' % (
        len(groups), sum(1 for g in groups if g['chat_type'] != 'private'),
        sum(1 for g in groups if g['chat_type'] == 'private'), total))
    if first or last:
        print('🕘 时间范围：%s ~ %s' % (first, last))
    print('🔑 模型 Key：%s' % ('✅ 已配置' if cfg.available else '❌ 未配置（只能生成摘录草稿）'))
    return 0


def _add_run_args(p):
    src = p.add_mutually_exclusive_group()
    src.add_argument('--db', help='wxbase.db 路径（默认读 wxlocal/source.local.txt 指向的库，未配置则使用 wxlocal/wxbase.db）')
    src.add_argument('--messages', help='chatlog-keeper 或标准消息 JSON 路径')
    p.add_argument('--groups', help='只处理这些群，逗号分隔（slug 或显示名）')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--ai', action='store_true', help='允许将所选消息及昵称发送至配置的模型服务')
    mode.add_argument('--no-ai', action='store_true', help='不调用模型，只生成摘录草稿')
    p.add_argument('--include-direct', action='store_true', help='同时包含私聊（默认只统计群聊）')
    p.add_argument('--out', help='输出文件或目录（无扩展名视为目录；默认 wxlocal/reports/digest/）')
    p.add_argument('--max-chars', type=int, default=6000, help='每段喂给模型的字符预算（默认 6000）')
    p.add_argument('--workers', type=int, default=4, help='并发总结的群数（默认 4）')
    p.add_argument('--max-points', type=int, default=5, help='每群最多要点数（默认 5）')
    if poster_mod is None:
        return
    p.add_argument('--poster', action='store_true',
                   help='同时用 extensions/group-digest 生成单群海报长图（仅单日日报，需本机浏览器与中文字体）')
    p.add_argument('--poster-dir', help='海报输出根目录（默认与报告同级的 posters/）')
    p.add_argument('--theme', default='auto', help='海报主题：auto（默认）/ 01-04 / 中文名')
    p.add_argument('--compiled-by', help='海报页尾：整理人署名（默认取 WX_DIGEST_COMPILED_BY，否则 wx-digest 自动整理）')
    p.add_argument('--source-label', help='海报页尾：数据来源说明（默认 <群显示名>（<数据源>，<日期>））')
    p.add_argument('--motto', help='海报页尾：勉励语/名言（默认按日期和群从内置名句里选；传空字符串关闭）')
    p.add_argument('--motto-by', help='海报页尾：名言出处（配合 --motto 使用）')


def build_parser():
    ap = argparse.ArgumentParser(prog='wx-digest', description='微信群聊日报 / 周报生成器（带来源 ID 可追溯）')
    sub = ap.add_subparsers(dest='command', required=True)

    lg = sub.add_parser('list-groups', help='列出数据源中的群与可用范围')
    src = lg.add_mutually_exclusive_group()
    src.add_argument('--db')
    src.add_argument('--messages')
    lg.add_argument('--include-direct', action='store_true')
    lg.set_defaults(func=cmd_list_groups)

    def daily(a):
        day = datetime.now(corpus.BEIJING).date() - timedelta(days=int(a.command == 'yesterday'))
        return _run_digest(a, day, day, '日报')

    p = sub.add_parser('today', help='今天的群聊日报')
    _add_run_args(p)
    p.set_defaults(func=daily)

    p = sub.add_parser('yesterday', help='昨天的群聊日报')
    _add_run_args(p)
    p.set_defaults(func=daily)

    p = sub.add_parser('date', help='指定日期的群聊日报（YYYY-MM-DD）')
    p.add_argument('date_str')
    _add_run_args(p)
    p.set_defaults(func=lambda a: _run_digest(a, _parse_date(a.date_str), _parse_date(a.date_str), '日报'))

    p = sub.add_parser('week', help='一段时间的群聊周报（默认本周一到今天）')
    p.add_argument('--start', help='开始日期 YYYY-MM-DD（默认本周一）')
    p.add_argument('--end', help='结束日期 YYYY-MM-DD（默认今天）')
    _add_run_args(p)

    def _week(a):
        today = datetime.now(corpus.BEIJING).date()
        start = _parse_date(a.start) if a.start else today - timedelta(days=today.weekday())
        end = _parse_date(a.end) if a.end else today
        if start > end:
            raise ValueError('开始日期 %s 晚于结束日期 %s' % (start, end))
        return _run_digest(a, start, end, '周报')
    p.set_defaults(func=_week)

    p = sub.add_parser('info', help='显示数据源统计与模型配置状态')
    src = p.add_mutually_exclusive_group()
    src.add_argument('--db')
    src.add_argument('--messages')
    p.set_defaults(func=cmd_info)

    if poster_mod is None:
        return ap
    p = sub.add_parser('themes', help='列出海报可用的 4 套主题')
    p.set_defaults(func=cmd_themes)
    return ap


def main(argv=None):
    _utf8_stdio()
    args = build_parser().parse_args(argv)
    try:
        if getattr(args, 'ai', False) or getattr(args, 'poster', False) or args.command == 'info':
            llm.load_env_file(REPO_ROOT / '.env')
        return int(args.func(args) or 0)
    except (ValueError, OSError, sqlite3.DatabaseError) as e:
        print('摘要生成失败：%s' % e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
