"""Chunked map-reduce summarization with source-id validation.

The model is only allowed to state things that can be traced back to message ids in the
evidence. Every point is validated against the evidence index; points with unknown ids
or forged quotes are dropped. When no model is available, an extractive draft is built
from the messages themselves, clearly labelled as such.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
from datetime import datetime, timezone, timedelta

from corpus import parse_time

BEIJING = timezone(timedelta(hours=8))
MAX_POINTS = 5
MAX_POINT_CHARS = 300
MAX_QUOTE_CHARS = 200

MAP_PROMPT = """你是群聊摘要助手。下面是微信群「{label}」在 {date} 的部分消息，每条消息以 [消息ID] 开头。
请只根据这些消息提炼要点，并严格输出 JSON（不要输出其他文字）：
{{"summary": "本段 1-2 句话概括", "points": [{{"text": "要点，20-80 字", "source_ids": ["消息ID"]}}]}}

规则：
1. 每条要点必须附 source_ids，且只能使用下面消息中出现过的消息 ID。
2. 不要编造消息里没有的事实、数据或承诺。
3. 最多 {max_points} 条要点；没有实质内容时返回 {{"summary": "本段无实质内容", "points": []}}。
4. 如需引用原话，可加 "quote" 和 "quote_source_id"，quote 必须逐字摘自该消息，不能拼接或改写。

消息：
{messages}
"""

REDUCE_PROMPT = """你是群聊摘要编辑。下面是微信群「{label}」在 {date} 按时间分段得到的要点（已带来源 ID）。
请合并成一份不重复的摘要，严格输出 JSON（不要输出其他文字）：
{{"summary": "2-4 句话的整体概括", "points": [{{"text": "要点", "source_ids": ["消息ID"]}}]}}

规则：
1. source_ids 只能使用下面出现过的消息 ID。
2. 合并重复要点，最多保留 {max_points} 条。
3. 不要新增下面没有的信息。

分段要点：
{partials}
"""

OVERVIEW_PROMPT = """你是群聊日报编辑。下面是 {label} 各群的摘要。
请用 2-3 句话写一段跨群总览，只提炼共同主题或最值得关注的事，不要逐群复述。
直接输出总览正文，不要加"总览："之类前缀，不要编造摘要之外的信息。

各群摘要：
{groups}
"""


def message_line(m, multiday=False):
    t = parse_time(m['time'])
    stamp = t.strftime('%m-%d %H:%M:%S') if multiday else t.strftime('%H:%M:%S')
    text = ' '.join(str(m.get('text') or '').split())
    return '[%s] %s %s：%s' % (m['id'], stamp, m.get('sender') or '未知', text)


def chunk_messages(messages, max_chars=6000, multiday=False):
    """Split messages into chunks without dropping any message.

    A single message longer than max_chars is truncated inside its own chunk with an
    explicit marker; every other message is kept whole.
    """
    chunks, current, size = [], [], 0
    for m in messages:
        line = message_line(m, multiday=multiday)
        if len(line) > max_chars:
            head = line[:max(1, max_chars - 20)]
            line = head + '…（单条过长已截断）'
        add = len(line) + 1
        if current and size + add > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(dict(m, _line=line))
        size += add
    if current:
        chunks.append(current)
    return chunks


def parse_json_reply(text):
    """Extract the first JSON object from a model reply (tolerates code fences / chatter)."""
    if not text:
        return None
    s = str(text).strip()
    s = re.sub(r'^```(?:json)?\s*', '', s, flags=re.I)
    s = re.sub(r'\s*```$', '', s)
    start, end = s.find('{'), s.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(s[start:end + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def _norm(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def validate_points(points, index, max_points=MAX_POINTS):
    """Validate model points against evidence. Returns (valid_points, dropped_count)."""
    valid, seen = [], set()
    dropped = 0
    if not isinstance(points, list):
        return [], 1
    for raw in points:
        if not isinstance(raw, dict):
            dropped += 1
            continue
        text = _norm(raw.get('text'))
        ids = raw.get('source_ids')
        if not text or not isinstance(ids, list) or not ids:
            dropped += 1
            continue
        if any(not isinstance(i, str) or i not in index for i in ids):
            dropped += 1
            continue
        ids = list(dict.fromkeys(ids))
        quote = raw.get('quote')
        if quote:
            qid = raw.get('quote_source_id')
            q = _norm(quote)
            if (qid not in ids or len(q) > MAX_QUOTE_CHARS
                    or q not in _norm(index[qid]['text'])):
                dropped += 1
                continue
        if text in seen:
            continue
        seen.add(text)
        item = {'text': text[:MAX_POINT_CHARS], 'source_ids': ids}
        if quote:
            item['quote'] = _norm(quote)
            item['quote_source_id'] = raw.get('quote_source_id')
        valid.append(item)
        if len(valid) >= max_points:
            break
    return valid, dropped


def _participants(messages):
    return len({m.get('sender_id') or m.get('sender') for m in messages if m.get('known_sender', True)})


def _is_noise(text):
    t = _norm(text)
    return (not t) or t.startswith(('[图片', '[表情', '[动画', '[语音', '[视频', '[文件', '[红包', '[链接', '[小程序', '[分享卡片'))


def extractive_points(messages, limit=MAX_POINTS):
    """Pick a few representative excerpts without any model call."""
    scored = []
    for i, m in enumerate(messages):
        text = _norm(m.get('text'))
        if _is_noise(text) or len(text) < 8:
            continue
        score = 0
        if 'http://' in text or 'https://' in text:
            score += 3
        if '？' in text or '?' in text:
            score += 2
        if len(text) >= 20:
            score += 1
        scored.append((-score, i, m, text))
    scored.sort(key=lambda x: (x[0], x[1]))
    points = []
    for _, _, m, text in scored[:limit]:
        points.append({'text': text[:120] + ('…' if len(text) > 120 else ''),
                       'source_ids': [m['id']]})
    return points


def extractive_group(evidence, max_points=MAX_POINTS):
    messages = evidence['messages']
    text_msgs = [m for m in messages if _norm(m.get('text'))]
    count, people = len(messages), _participants(messages)
    if not text_msgs:
        summary = '该时段没有可用的文字消息。'
    else:
        summary = '共 %d 条消息，%d 人参与；未调用模型，以下为原文摘录，不是 AI 归纳。' % (count, people)
    return dict(
        group=evidence['group'], label=evidence.get('group_label') or evidence['group'],
        chat_type=evidence.get('chat_type', 'group'), count=count,
        text_count=len(text_msgs), participants=people, mode='extractive',
        summary=summary, points=extractive_points(text_msgs, max_points), warnings=[])


def summarize_group(evidence, chat_fn, max_chars=6000, max_points=MAX_POINTS):
    """Summarize one conversation: map over chunks, reduce when needed, validate every point."""
    messages = evidence['messages']
    text_msgs = [m for m in messages if _norm(m.get('text'))]
    count, people = len(messages), _participants(messages)
    label = evidence.get('group_label') or evidence['group']
    base = dict(group=evidence['group'], label=label,
                chat_type=evidence.get('chat_type', 'group'), count=count,
                text_count=len(text_msgs), participants=people, mode='extractive',
                summary='', points=[], warnings=[])
    if not text_msgs:
        base['summary'] = '该时段没有可用的文字消息。'
        return base

    multiday = evidence.get('start') != evidence.get('end')
    chunks = chunk_messages(text_msgs, max_chars, multiday=multiday)
    index = {m['id']: m for m in messages}

    partials, summaries, dropped = [], [], 0
    for i, chunk in enumerate(chunks):
        body = '\n'.join(x['_line'] for x in chunk)
        prompt = MAP_PROMPT.format(label=label, date=evidence.get('date', ''), max_points=max_points,
                                   messages=body)
        try:
            reply = chat_fn(prompt, 700)
        except Exception as e:
            base['warnings'].append('第 %d/%d 段模型调用失败：%s' % (i + 1, len(chunks), e))
            continue
        obj = parse_json_reply(reply)
        if obj is None:
            base['warnings'].append('第 %d/%d 段返回不是合法 JSON，已跳过' % (i + 1, len(chunks)))
            continue
        pts, bad = validate_points(obj.get('points'), index, max_points)
        dropped += bad
        if _norm(obj.get('summary')):
            summaries.append(_norm(obj['summary']))
        partials.extend(pts)

    if dropped:
        base['warnings'].append('有 %d 条模型要点因来源 ID 或引语校验不通过被丢弃' % dropped)

    if not partials:
        base['warnings'].append('模型未产出可用要点，已降级为摘录草稿')
        fallback = extractive_group(evidence, max_points)
        fallback['warnings'] = base['warnings']
        return fallback

    if len(chunks) > 1:
        partial_text = '\n'.join(
            '- %s（来源：%s）' % (p['text'], ', '.join(p['source_ids'])) for p in partials)
        prompt = REDUCE_PROMPT.format(label=label, date=evidence.get('date', ''),
                                      max_points=max_points, partials=partial_text)
        try:
            obj = parse_json_reply(chat_fn(prompt, 800)) or {}
        except Exception as e:
            base['warnings'].append('合并分段失败：%s' % e)
            obj = {}
        merged, bad = validate_points(obj.get('points'), index, max_points)
        if bad:
            base['warnings'].append('合并阶段有 %d 条要点校验不通过被丢弃' % bad)
        if merged:
            partials = merged
        else:
            partials = partials[:max_points]
            base['warnings'].append('合并阶段无可用结果，使用分段要点前 %d 条' % len(partials))
        summary = _norm(obj.get('summary')) or '；'.join(p['text'] for p in partials[:2])
    else:
        summary = summaries[0] if summaries else '；'.join(p['text'] for p in partials[:2])

    base.update(mode='llm', summary=summary, points=partials[:max_points])
    return base


def generate_overview(chat_fn, label, group_results):
    items = [g for g in group_results if g.get('summary')]
    if not items:
        return ''
    body = '\n\n'.join('【%s】\n%s' % (g['label'], g['summary']) for g in items)
    prompt = OVERVIEW_PROMPT.format(label=label, groups=body)
    try:
        return _norm(chat_fn(prompt, 400))
    except Exception:
        return ''


def build_report(evidences, label, kind, chat_fn=None, workers=4, max_chars=6000,
                 max_points=MAX_POINTS):
    """Build the report structure for a list of evidence objects."""
    results = [None] * len(evidences)
    if chat_fn:
        n = max(1, min(int(workers or 4), len(evidences) or 1))
        with ThreadPoolExecutor(max_workers=n) as ex:
            futures = {ex.submit(summarize_group, ev, chat_fn, max_chars, max_points): i
                       for i, ev in enumerate(evidences)}
            for fut in as_completed(futures):
                i = futures[fut]
                try:
                    results[i] = fut.result()
                except Exception as e:
                    fallback = extractive_group(evidences[i], max_points)
                    fallback['warnings'].append('模型总结失败，已降级为摘录：%s' % e)
                    results[i] = fallback
    else:
        for i, ev in enumerate(evidences):
            results[i] = extractive_group(ev, max_points)

    overview = generate_overview(chat_fn, label, results) if chat_fn and results else ''
    mode = 'llm' if any(r['mode'] == 'llm' for r in results) else 'extractive'
    return dict(
        label=label, kind=kind, mode=mode, overview=overview,
        generated_at=datetime.now(BEIJING).isoformat(timespec='seconds'),
        totals=dict(groups=len(results), messages=sum(r['count'] for r in results)),
        groups=results)
