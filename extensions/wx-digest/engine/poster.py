"""Optional poster bridge: hand a single-day wx-digest result to extensions/group-digest.

wx-digest owns the multi-group Markdown digest. When the user adds ``--poster`` to a
single-day digest, each group's result is converted into the ``review.json`` schema that
``extensions/group-digest`` validates, then group-digest renders the themed PNG poster.

Boundaries
----------
- group-digest is never modified (it ships a sha256 release manifest); it is invoked as a
  subprocess: ``daily.py prepare`` (base daily.json) then ``daily.py generate --review``.
- Only single-day digests and ``wxbase.db`` / standard messages JSON are supported.
- wx-digest message ids are mapped to group-digest ids before writing the review:
  ``db:sid:<sid>`` / ``db:<rowid>`` -> ``db:<rowid>``, ``js:<id>`` -> ``<id>``.
- Quotes are only kept when they survive group-digest's own verbatim rule; otherwise a
  short verbatim snippet of the first cited message is used instead.
- Mode honesty: group-digest marks any ``--review`` run as "归纳稿". Extractive drafts
  therefore skip the review step and let group-digest build its own labelled draft, so a
  draft is never presented as an AI digest.
- Any validation or rendering failure raises ``ValueError``; the CLI turns it into a
  non-zero exit code so a missing/old poster is never mistaken for success.
"""
from __future__ import annotations

import copy
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_TITLE_CHARS = 26
MAX_QUOTE_CHARS = 60
MAX_POINTS = 5
DEFAULT_COMPILED_BY = 'wx-digest 自动整理'

# Well-known quotes with solid attributions; used only when --motto is not given.
MOTTOS = [
    ('道虽迩，不行不至；事虽小，不为不成。', '荀子《修身》'),
    ('不积跬步，无以至千里；不积小流，无以成江海。', '荀子《劝学》'),
    ('纸上得来终觉浅，绝知此事要躬行。', '陆游《冬夜读书示子聿》'),
    ('博观而约取，厚积而薄发。', '苏轼《稼说送张琥》'),
    ('合抱之木，生于毫末；九层之台，起于累土。', '《道德经》'),
    ('长风破浪会有时，直挂云帆济沧海。', '李白《行路难》'),
    ('知之者不如好之者，好之者不如乐之者。', '《论语·雍也》'),
    ('路漫漫其修远兮，吾将上下而求索。', '屈原《离骚》'),
]

_MODE_VERIFIED = {
    'llm': 'AI 归纳 · 来源校验通过 · 外部事实待核',
    'extractive': '摘录草稿 · 来源校验通过 · 未调用模型',
}
_MODE_BACKGROUND = {
    'llm': '由 wx-digest 依据来源消息归纳；AI 归纳，来源存在性已校验。',
    'extractive': '由 wx-digest 从来源消息摘录；未调用模型，不是 AI 归纳。',
}


def engine_dir():
    """Locate extensions/group-digest/engine relative to this file."""
    return Path(__file__).resolve().parents[2] / 'group-digest' / 'engine'


def safe_dirname(name):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name)).strip(' .')
    return s or 'group'


def pick_motto(day, group):
    """Deterministic per (day, group) so re-running the same day yields the same poster."""
    digest = hashlib.sha256(('%s|%s' % (day, group)).encode('utf-8')).hexdigest()
    return MOTTOS[int(digest, 16) % len(MOTTOS)]


def make_signoff(evidence, day, compiled_by=None, motto=None, motto_by=None, source_label=None):
    """Build the poster's page-bottom block: compiler, data source and an encouraging quote.

    ``compiled_by=None`` uses the default credit; ``compiled_by=''`` omits the compiler line.
    ``motto=None`` picks a built-in quote by date+group; ``motto=''`` disables the quote.
    """
    label = evidence.get('group_label') or evidence['group']
    src_name = {'wxbase.db': 'wxbase.db', 'messages.json': '消息 JSON',
                'chatlog-keeper': 'chatlog-keeper JSON'}.get(evidence.get('source'), evidence.get('source') or '')
    source = (source_label or '').strip() or '%s（%s，%s）' % (label, src_name, day)
    if motto is None:
        m, b = pick_motto(day, evidence['group'])
    else:
        m, b = str(motto).strip(), str(motto_by or '').strip()
    if compiled_by is None:
        compiled_by = DEFAULT_COMPILED_BY
    compiled = str(compiled_by).strip()
    signoff = {'source': source}
    if compiled:
        signoff['compiled_by'] = compiled
    if m:
        signoff['motto'] = m
        if b:
            signoff['motto_by'] = b
    return signoff


def _signoff_args(signoff):
    args = []
    for key, flag in (('compiled_by', '--compiled-by'), ('source', '--source-label'),
                      ('motto', '--motto'), ('motto_by', '--motto-by')):
        value = (signoff or {}).get(key)
        if value:
            args += [flag, value]
    return args


def clean_text(text):
    """Mirror extensions/group-digest/engine/digest.py:clean_text (do not diverge)."""
    text = html.unescape(str(text or ''))
    text = re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', text, flags=re.S)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', text)).strip()


def _norm(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def poster_id(m, source):
    """Map a wx-digest message id to the id group-digest uses for the same message."""
    if source == 'wxbase.db':
        if m.get('rowid') is None:
            raise ValueError('消息缺少 rowid，无法映射到 group-digest 的消息 ID')
        return 'db:%s' % m['rowid']
    if source == 'messages.json':
        mid = str(m['id'])
        return mid[3:] if mid.startswith('js:') else mid
    raise ValueError('chatlog-keeper JSON 不支持 --poster，请改用 --db 或标准消息 JSON')


def _story_title(text):
    text = _norm(text)
    if len(text) <= MAX_TITLE_CHARS:
        return text
    return text[:MAX_TITLE_CHARS - 1] + '…'


def _snippet(text):
    """Short verbatim quote that avoids cutting in the middle of a URL."""
    s = clean_text(text)
    if len(s) <= MAX_QUOTE_CHARS:
        return s
    cut = s[:MAX_QUOTE_CHARS]
    pos = cut.rfind('http')
    if pos >= 20:
        cut = cut[:pos]
    return cut.strip()


def _quote_by(msg):
    return '%s ｜ %s ｜ %s' % (msg['sender'], str(msg['time'])[11:19], msg['id'])


def build_review(base_daily, group_result, evidence, source):
    """Overlay a wx-digest group result on group-digest's prepared base daily.json.

    ``base_daily`` comes from ``daily.py prepare``: its stats / activity / sources /
    links / provenance are kept untouched, because group-digest re-validates them
    against the raw evidence. Only summary, stories and meta.verified are replaced.
    """
    review = copy.deepcopy(base_daily)
    gd_index = {m['id']: m for m in review.get('sources', [])}
    id_map, messages = {}, evidence.get('messages', [])
    for m in messages:
        gid = poster_id(m, source)
        if gid not in gd_index:
            raise ValueError('消息 %s 在 group-digest 的证据中找不到对应记录（%s）' % (m['id'], gid))
        id_map[m['id']] = gid

    def map_ids(ids):
        out = []
        for i in ids:
            gid = id_map.get(i)
            if gid and gid not in out:
                out.append(gid)
        return out

    mode = group_result.get('mode') or 'extractive'
    stories, cited = [], []
    for p in group_result.get('points', [])[:MAX_POINTS]:
        ids = map_ids(p.get('source_ids', []))
        if not ids:
            continue
        quote, qid = '', None
        raw_quote, raw_qid = p.get('quote'), p.get('quote_source_id')
        if raw_quote and raw_qid in id_map:
            candidate = map_ids([raw_qid])
            if candidate and candidate[0] in ids:
                q = _norm(raw_quote)
                src = gd_index[candidate[0]]
                if len(q) <= 200 and q in clean_text(src['text']):
                    quote, qid = q, candidate[0]
        if not qid:
            for gid in ids:
                snippet = _snippet(gd_index[gid]['text'])
                if snippet:
                    quote, qid = snippet, gid
                    break
        story = dict(
            no='%02d' % (len(stories) + 1),
            title=_story_title(p['text']),
            body=_norm(p['text']),
            background=_MODE_BACKGROUND.get(mode, _MODE_BACKGROUND['extractive']),
            points=[],
            controversy='未做语义分歧判断，详见来源原文',
            conclusion=dict(type='待核', text='结论以来源消息为准'),
            source_ids=ids,
            evidence=len(ids),
        )
        if qid and quote:
            story.update(quote=quote, quote_source_id=qid, quote_by=_quote_by(gd_index[qid]))
        stories.append(story)
        for gid in ids:
            if gid not in cited:
                cited.append(gid)

    if not cited and review.get('sources'):
        cited = [review['sources'][0]['id']]
    summary_text = _norm(group_result.get('summary')) or (
        '；'.join(s['body'] for s in stories[:2]) if stories else '该时段没有可用的文字消息。')
    review['summary'] = dict(text=summary_text, source_ids=cited)
    review['stories'] = stories
    review['insights'] = []
    review['followups'] = []
    meta = review.setdefault('meta', {})
    meta['verified'] = _MODE_VERIFIED.get(mode, _MODE_VERIFIED['extractive'])
    label = evidence.get('group_label') or evidence['group']
    meta['title'] = '%s<br>%s 群聊日报' % (label, evidence.get('date') or '')
    return review


def _run(args, cwd, timeout):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout, env=env)
    return proc.returncode, (proc.stdout or ''), (proc.stderr or '')


def _tail(text, limit=400):
    text = ' '.join(str(text or '').split())
    return text[-limit:] if len(text) > limit else text


def render_poster(evidence, group_result, day, source_kind, source_path, out_dir,
                  theme='auto', engine=None, timeout=600, signoff=None):
    """Prepare -> convert -> generate. Returns dict(png=Path, out_dir=Path, reviewed=bool, signoff=dict).

    ``source_kind`` is 'db' or 'messages'; ``source_path`` is the wxbase.db or JSON path.
    AI-summarized groups go through ``--review`` (validated against group-digest's rules);
    extractive drafts skip the review so group-digest labels them as drafts, not digests.
    ``signoff`` adds the page-bottom block (compiler / data source / motto).
    """
    source = evidence.get('source')
    if source not in ('wxbase.db', 'messages.json'):
        raise ValueError('chatlog-keeper JSON 不支持 --poster，请改用 --db 或标准消息 JSON')
    engine = Path(engine) if engine else engine_dir()
    daily_py = engine / 'daily.py'
    if not daily_py.is_file():
        raise ValueError('未找到 group-digest 扩展（%s）；请确认仓库完整' % daily_py)
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    source_path = Path(source_path).resolve()  # group-digest runs with its own cwd
    flag = '--db' if source_kind == 'db' else '--messages'
    group = evidence['group']
    reviewed = group_result.get('mode') == 'llm'
    if signoff is None:
        signoff = make_signoff(evidence, day)
    extra = _signoff_args(signoff)

    if reviewed:
        with tempfile.TemporaryDirectory(prefix='wx_digest_poster_') as tmp:
            tmp = Path(tmp)
            rc, out, err = _run([sys.executable, str(daily_py), 'prepare', flag, str(source_path),
                                 '--group', group, '--date', day, '--out', str(tmp)],
                                cwd=engine, timeout=timeout)
            if rc != 0:
                raise ValueError('海报准备失败（group-digest 退出码 %s）：%s' % (rc, _tail(err or out)))
            daily = json.loads((tmp / 'daily.json').read_text(encoding='utf-8'))
            review = build_review(daily, group_result, evidence, source)
            review_path = tmp / 'review.json'
            review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding='utf-8')
            rc, out, err = _run([sys.executable, str(daily_py), 'generate', flag, str(source_path),
                                 '--group', group, '--date', day, '--review', str(review_path),
                                 '--theme', str(theme or 'auto'), '--out', str(out_dir)] + extra,
                                cwd=engine, timeout=timeout)
    else:
        # Drafts skip --review (group-digest marks any review run as "归纳稿"). Feed a temp
        # standard-JSON with the display label as group so its own draft carries the label
        # instead of the raw slug.
        label = evidence.get('group_label') or group
        payload = {'messages': [
            dict(id=poster_id(m, source), group=label, sender=m.get('sender') or '未知',
                 time=m['time'], text=m['text'], sender_id=m.get('sender_id'))
            for m in evidence.get('messages', [])]}
        with tempfile.TemporaryDirectory(prefix='wx_digest_poster_') as tmp:
            tmp_json = Path(tmp) / 'messages.json'
            tmp_json.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
            rc, out, err = _run([sys.executable, str(daily_py), 'generate', '--messages', str(tmp_json),
                                 '--group', label, '--date', day,
                                 '--theme', str(theme or 'auto'), '--out', str(out_dir)] + extra,
                                cwd=engine, timeout=timeout)
    if rc != 0:
        raise ValueError('海报生成失败（group-digest 退出码 %s）：%s' % (rc, _tail(err or out)))

    match = re.search(r'输出：(.+?)\s*\(\d+×\d+\)', out)
    png = Path(match.group(1).strip()) if match else None
    if png is None or not png.is_file():
        candidates = sorted(out_dir.glob('*.png'), key=lambda p: p.stat().st_mtime, reverse=True)
        png = candidates[0] if candidates else None
    if png is None or not png.is_file():
        raise ValueError('海报生成失败：未找到输出的 PNG（%s）' % out_dir)
    return dict(png=png, out_dir=out_dir, reviewed=reviewed, signoff=signoff, stdout=out)
