"""Markdown rendering for wx-digest reports."""
from __future__ import annotations

from corpus import parse_time

MODE_TEXT = {
    'llm': 'AI 归纳（要点已校验来源 ID，归纳不等于事实核验）',
    'extractive': '摘录草稿（未调用模型，内容为原文摘录）',
}


def _stamp(iso, multiday):
    t = parse_time(iso)
    return t.strftime('%m-%d %H:%M:%S') if multiday else t.strftime('%H:%M:%S')


def _one_line(text):
    return ' '.join(str(text or '').split())


def render_markdown(report, evidence_by_group, max_raw=20, max_cited=12):
    lines = []
    label, kind = report['label'], report['kind']
    multiday = '~' in str(label)
    lines.append('# %s 群聊%s' % (label, kind))
    lines.append('')
    if report.get('overview'):
        lines.append('> %s' % report['overview'])
        lines.append('>')
        lines.append('> （总览为跨群编辑归纳，不构成事实断言）')
        lines.append('')
    totals = report.get('totals', {})
    lines.append('共 %d 个会话有消息，%d 条消息。生成方式：%s。' % (
        totals.get('groups', len(report['groups'])),
        totals.get('messages', sum(g['count'] for g in report['groups'])),
        MODE_TEXT.get(report.get('mode'), report.get('mode', ''))))
    lines.append('')

    all_warnings = []
    for g in report['groups']:
        ev = evidence_by_group.get(g['group'], {})
        index = {m['id']: m for m in ev.get('messages', [])}
        lines.append('## %s（%d 条消息）' % (g['label'], g['count']))
        lines.append('')
        usable = sum(bool(str(m.get('text') or '').strip()) for m in ev.get('messages', []))
        lines.append('可读正文 %d 条，其余 %d 条未计入文本分析。' % (usable, g['count'] - usable))
        lines.append('')
        lines.append(g.get('summary') or '')
        lines.append('')
        for p in g.get('points', []):
            ids = '、'.join(p['source_ids'])
            lines.append('- %s [来源: %s]' % (p['text'], ids))
            if p.get('quote'):
                src = index.get(p.get('quote_source_id'), {})
                lines.append('  - 引文：「%s」（%s %s）' % (
                    p['quote'], src.get('sender', '未知'), _stamp(src['time'], multiday) if src else ''))
        if g.get('points'):
            lines.append('')

        cited = []
        for p in g.get('points', []):
            for mid in p['source_ids']:
                if mid in index and mid not in cited:
                    cited.append(mid)
        cited.sort(key=lambda mid: (parse_time(index[mid]['time']), mid))
        show = cited[:max_cited] if cited else [m['id'] for m in ev.get('messages', [])[:max_raw]]
        if show:
            lines.append('<details>')
            lines.append('<summary>来源原文（%d 条）</summary>' % len(show))
            lines.append('')
            for mid in show:
                m = index[mid]
                lines.append('- `%s` [%s] %s：%s' % (
                    mid, _stamp(m['time'], multiday), m.get('sender') or '未知', _one_line(m['text'])))
            lines.append('')
            lines.append('</details>')
            lines.append('')
        for w in g.get('warnings', []):
            all_warnings.append('%s：%s' % (g['label'], w))

    lines.append('---')
    lines.append('')
    lines.append('> 生成说明：%s。来源 ID 对应原始数据中的消息记录（wxbase.db 优先 `db:sid:<server_id>`，'
                 'server_id 缺失或重复时退回 `db:<rowid>`；标准 JSON 为 `js:<id>`，chatlog-keeper 为 `ck:<索引>`），'
                 '可在“来源原文”中逐条核对。' % (
                     MODE_TEXT.get(report.get('mode'), report.get('mode', ''))))
    lines.append('> 本报告基于本地数据源快照，不代表微信实时全量；工作群内容外发前请先脱敏。')
    if all_warnings:
        lines.append('')
        lines.append('> 生成提示：' + '；'.join(all_warnings))
    lines.append('')
    return '\n'.join(lines)
