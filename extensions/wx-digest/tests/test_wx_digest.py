"""Unit tests for wx-digest (stdlib unittest only, no network, no real WeChat data)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ENGINE = Path(__file__).resolve().parents[1] / 'engine'
sys.path.insert(0, str(ENGINE))

import cli  # noqa: E402
import corpus  # noqa: E402
import llm  # noqa: E402
import poster  # noqa: E402
import report  # noqa: E402
import summarize  # noqa: E402

BEIJING = timezone(timedelta(hours=8))

SCHEMA = """
CREATE TABLE wx_messages (
    id INTEGER PRIMARY KEY, chat_raw TEXT NOT NULL, chat_type TEXT, sid TEXT, sq INTEGER,
    sender_full TEXT, sender_wxid TEXT, is_me INTEGER DEFAULT 0, text TEXT, ty TEXT,
    at_users TEXT, quote_svrid TEXT, quote_by TEXT, quote_wx TEXT, quote_room TEXT, quote_ref TEXT,
    ts INTEGER, ts_ms INTEGER, ts_iso TEXT);
CREATE TABLE wx_membership (room TEXT, display TEXT, wxid TEXT, name TEXT, chat_type TEXT, spoke INTEGER DEFAULT 0, card TEXT);
"""

ROWS = [
    ('demo_group_alpha', 'group', '示例用户A', 'wx_a', '昨天的最后一条消息', 2026, 12, 18, 23, 59, 0),
    ('demo_group_alpha', 'group', '示例用户A', 'wx_a', '零点整的消息，应该算 19 号', 2026, 12, 19, 0, 0, 0),
    ('demo_group_alpha', 'group', '示例用户B', 'wx_b', '今天分享的文章不错 https://example.org/post/1 讲得挺细', 2026, 12, 19, 10, 0, 0),
    ('demo_group_alpha', 'group', '示例用户C', 'wx_c', '求一个模板，能发一下吗？', 2026, 12, 19, 10, 5, 0),
    ('demo_group_alpha', 'group', '示例用户B', 'wx_b', '第二天的新消息', 2026, 12, 20, 9, 0, 0),
    ('demo_group_beta', 'group', '示例成员', 'wx_d', '今晚八点直播，聊 AI 写作', 2026, 12, 19, 14, 0, 0),
    ('dm_example', 'private', '示例用户A', 'wx_a', '私聊一句测试', 2026, 12, 19, 15, 0, 0),
]


def make_db(path):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    for chat, ctype, sender, wxid, text, y, mo, d, h, mi, s in ROWS:
        dt = datetime(y, mo, d, h, mi, s, tzinfo=BEIJING)
        ts = int(dt.timestamp())
        con.execute(
            'insert into wx_messages(chat_raw,chat_type,sid,sq,sender_full,sender_wxid,is_me,text,ty,ts,ts_ms,ts_iso) '
            'values(?,?,?,?,?,?,?,?,?,?,?,?)',
            (chat, ctype, 's%d' % ts, ts % 100000, sender, wxid, 0, text, 'text', ts, ts * 1000, dt.isoformat()))
    for room, disp, ctype in (('demo_group_alpha', '示例交流群A', 'group'),
                              ('demo_group_beta', '示例交流群B', 'group'),
                              ('dm_example', '示例用户A', 'private')):
        con.execute('insert into wx_membership(room,display,chat_type) values(?,?,?)', (room, disp, ctype))
    con.commit()
    con.close()


def fake_llm(prompt, max_tokens=800):
    """Deterministic stand-in for the model: cites ids that appear in the prompt."""
    if '跨群总览' in prompt:
        return '各群围绕内容创作与模板需求展开讨论，整体氛围偏交流分享。'
    if '合并成一份不重复的摘要' in prompt:
        ids = list(dict.fromkeys(re.findall(r'(?:db|ck|js):[A-Za-z0-9:]+', prompt)))
        return json.dumps({
            'summary': '本时段群内主要交流了文章分享与模板需求。',
            'points': [{'text': '群友分享了文章并有人求模板', 'source_ids': ids[:2]}]},
            ensure_ascii=False)
    ids = re.findall(r'\[((?:db|ck|js):[A-Za-z0-9:]+)\]', prompt)
    lines = {m.group(1): m.group(2).strip() for m in re.finditer(r'\[((?:db|ck|js):[A-Za-z0-9:]+)\] [^\n]*?：(.+)', prompt)}
    points = []
    for mid in ids[:2]:
        points.append({'text': '群内交流要点（%s）' % mid, 'source_ids': [mid]})
    if ids and ids[0] in lines and len(lines[ids[0]]) >= 6:
        points.append({'text': '有原话可引的要点', 'source_ids': [ids[0]],
                       'quote': lines[ids[0]][:12], 'quote_source_id': ids[0]})
    return json.dumps({'summary': '本段概括了群内分享与提问。', 'points': points}, ensure_ascii=False)


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, 'wxbase.db')
        make_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_groups_filter_private_and_labels(self):
        groups = corpus.db_groups(self.db)
        self.assertEqual({g['group'] for g in groups}, {'demo_group_alpha', 'demo_group_beta'})
        self.assertEqual(groups[0]['label'], '示例交流群A')
        with_dm = corpus.db_groups(self.db, include_direct=True)
        self.assertEqual({g['group'] for g in with_dm}, {'demo_group_alpha', 'demo_group_beta', 'dm_example'})
        dm = next(g for g in with_dm if g['group'] == 'dm_example')
        self.assertEqual(dm['label'], '私聊·示例用户A')

    def test_day_boundaries_beijing(self):
        ev = corpus.from_db(self.db, 'demo_group_alpha', '2026-12-19')
        texts = [m['text'] for m in ev['messages']]
        self.assertEqual(len(texts), 3)
        self.assertIn('零点整的消息，应该算 19 号', texts)
        self.assertNotIn('昨天的最后一条消息', texts)
        self.assertNotIn('第二天的新消息', texts)
        self.assertTrue(all(m['id'].startswith('db:') for m in ev['messages']))

    def test_display_name_resolution_and_private_excluded(self):
        ev = corpus.from_db(self.db, '示例交流群A', '2026-12-19')
        self.assertEqual(ev['group'], 'demo_group_alpha')
        self.assertEqual(ev['group_label'], '示例交流群A')
        with self.assertRaises(ValueError) as ctx:
            corpus.from_db(self.db, 'dm_example', '2026-12-19')
        self.assertIn('--include-direct', str(ctx.exception))
        ev2 = corpus.from_db(self.db, 'dm_example', '2026-12-19', include_direct=True)
        self.assertEqual(ev2['chat_type'], 'private')
        self.assertEqual(len(ev2['messages']), 1)

    def test_weekly_range(self):
        ev = corpus.from_db(self.db, 'demo_group_alpha', '2026-12-14', '2026-12-20')
        self.assertEqual(len(ev['messages']), 5)
        self.assertEqual(ev['date'], '2026-12-14 ~ 2026-12-20')
        self.assertEqual(ev['start'], '2026-12-14')
        self.assertEqual(ev['end'], '2026-12-20')

    def test_read_only_db_untouched(self):
        before = (os.path.getsize(self.db), Path(self.db).read_bytes())
        corpus.from_db(self.db, 'demo_group_alpha', '2026-12-19')
        self.assertEqual(before, (os.path.getsize(self.db), Path(self.db).read_bytes()))

    def test_chatlog_json_adapter(self):
        rows = []
        base = datetime(2026, 12, 19, 9, 0, 0, tzinfo=BEIJING)
        for i in range(4):
            dt = base + timedelta(minutes=i)
            rows.append(dict(ts=int(dt.timestamp()), sender='示例用户A', sender_wxid='wx_a', chat_room='示例群A',
                             conversation_id='roomA@chatroom', content='消息%d' % i, msg_type=1, is_group_chat=True))
        dt = base + timedelta(hours=1)
        rows.append(dict(ts=int(dt.timestamp()), sender='示例用户B', sender_wxid='wx_b', chat_room='示例用户C',
                         conversation_id='wx_c', content='私聊', msg_type=1, is_group_chat=False))
        path = os.path.join(self.tmp.name, 'chatlog.json')
        Path(path).write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        groups = corpus.json_groups(path)
        self.assertEqual([g['group'] for g in groups], ['roomA@chatroom'])
        ev = corpus.from_json(path, '示例群A', '2026-12-19')
        self.assertEqual(len(ev['messages']), 4)
        self.assertTrue(all(m['id'].startswith('ck:') for m in ev['messages']))
        with self.assertRaises(ValueError) as ctx:
            corpus.from_json(path, 'wx_c', '2026-12-19')
        self.assertIn('--include-direct', str(ctx.exception))
        ev2 = corpus.from_json(path, 'wx_c', '2026-12-19', include_direct=True)
        self.assertEqual(len(ev2['messages']), 1)

    def test_standard_json_adapter(self):
        rows = [dict(id='m1', group='示例群', sender='甲', time='2026-12-19T10:00:00+08:00', text='标准 JSON 消息'),
                dict(id='m2', group='示例群', sender='乙', time='2026-12-19T11:00:00+08:00', text='第二条')]
        path = os.path.join(self.tmp.name, 'std.json')
        Path(path).write_text(json.dumps({'messages': rows}, ensure_ascii=False), encoding='utf-8')
        ev = corpus.from_json(path, '示例群', '2026-12-19')
        self.assertEqual([m['id'] for m in ev['messages']], ['js:m1', 'js:m2'])
        with self.assertRaises(ValueError):
            corpus.from_json(path, '示例群', '2026-12-32')

    def test_media_keys_redacted(self):
        self.assertNotIn('secret', corpus.redact_media_keys('https://example.org/a?sign=secret&x=1'))
        self.assertNotIn('SECRET', corpus.redact_media_keys('<aeskey>SECRET</aeskey>'))

    def test_source_ids_prefer_sid_with_rowid_fallback(self):
        db = os.path.join(self.tmp.name, 'sid.db')
        con = sqlite3.connect(db)
        con.executescript(SCHEMA)
        base = datetime(2026, 12, 19, 9, 0, 0, tzinfo=BEIJING)
        rows = [('9001', '第一条'), ('', '第二条没有 sid'), ('9002', '第三条'), ('9002', '第四条重复 sid')]
        for i, (sid, text) in enumerate(rows):
            dt = base + timedelta(minutes=i)
            ts = int(dt.timestamp())
            con.execute(
                'insert into wx_messages(chat_raw,chat_type,sid,sq,sender_full,sender_wxid,is_me,text,ty,ts,ts_ms,ts_iso) '
                'values(?,?,?,?,?,?,?,?,?,?,?,?)',
                ('g1', 'group', sid, i, '甲', 'wx_a', 0, text, 'text', ts, ts * 1000, dt.isoformat()))
        con.commit()
        con.close()
        ev = corpus.from_db(db, 'g1', '2026-12-19')
        ids = [m['id'] for m in ev['messages']]
        rowids = [m['rowid'] for m in ev['messages']]
        self.assertEqual(len(set(ids)), 4)
        self.assertEqual(ids[0], 'db:sid:9001')
        self.assertEqual(ids[1], 'db:%d' % rowids[1])
        self.assertEqual(ids[2], 'db:%d' % rowids[2])
        self.assertEqual(ids[3], 'db:%d' % rowids[3])


class SummarizeTests(unittest.TestCase):
    def _evidence(self, n=12, text_len=40):
        messages = []
        for i in range(n):
            dt = datetime(2026, 12, 19, 9, i, 0, tzinfo=BEIJING)
            messages.append(dict(id='db:%d' % (i + 1), group='g', group_label='示例群', sender='用户%d' % (i % 3),
                                 sender_id='u%d' % (i % 3), known_sender=True, time=dt.isoformat(),
                                 text=('消息%d ' % i) + '内容' * text_len))
        return dict(schema_version=1, group='g', group_label='示例群', chat_type='group', date='2026-12-19',
                    start='2026-12-19', end='2026-12-19', timezone='Asia/Shanghai', messages=messages)

    def test_chunking_never_drops_messages(self):
        ev = self._evidence(n=30, text_len=30)
        chunks = summarize.chunk_messages(ev['messages'], max_chars=600)
        self.assertGreater(len(chunks), 1)
        seen = [m['id'] for c in chunks for m in c]
        self.assertEqual(seen, [m['id'] for m in ev['messages']])
        self.assertTrue(all(len('\n'.join(x['_line'] for x in c)) <= 900 for c in chunks))

    def test_oversized_single_message_is_truncated_with_marker(self):
        ev = self._evidence(n=1, text_len=2000)
        chunks = summarize.chunk_messages(ev['messages'], max_chars=500)
        self.assertEqual(len(chunks), 1)
        self.assertIn('已截断', chunks[0][0]['_line'])

    def test_validate_points_rejects_unknown_ids_and_forged_quote(self):
        index = {'db:1': {'text': '原始消息内容，可以引用', 'sender': '甲', 'time': '2026-12-19T09:00:00+08:00'}}
        pts = [
            {'text': '正常要点', 'source_ids': ['db:1']},
            {'text': '伪造来源', 'source_ids': ['db:999']},
            {'text': '伪造引语', 'source_ids': ['db:1'], 'quote': '根本不存在的原话', 'quote_source_id': 'db:1'},
            {'text': '真实引语', 'source_ids': ['db:1'], 'quote': '原始消息内容', 'quote_source_id': 'db:1'},
            {'text': '引语来源不在 ids', 'source_ids': ['db:1'], 'quote': '原始消息内容', 'quote_source_id': 'db:2'},
        ]
        valid, dropped = summarize.validate_points(pts, index)
        self.assertEqual([p['text'] for p in valid], ['正常要点', '真实引语'])
        self.assertEqual(dropped, 3)

    def test_map_reduce_with_fake_llm(self):
        ev = self._evidence(n=40, text_len=40)
        calls = []

        def chat(prompt, max_tokens=800):
            calls.append(prompt)
            return fake_llm(prompt, max_tokens)

        out = summarize.summarize_group(ev, chat, max_chars=1200, max_points=5)
        self.assertEqual(out['mode'], 'llm')
        self.assertGreater(len(calls), 2)
        self.assertTrue(any('合并成一份不重复的摘要' in c for c in calls))
        self.assertTrue(out['points'])
        valid_ids = {m['id'] for m in ev['messages']}
        for p in out['points']:
            self.assertTrue(set(p['source_ids']) <= valid_ids)

    def test_garbage_reply_falls_back_to_extractive(self):
        ev = self._evidence(n=6, text_len=10)
        out = summarize.summarize_group(ev, lambda p, mt=800: '这不是 JSON', max_chars=5000)
        self.assertEqual(out['mode'], 'extractive')
        self.assertTrue(out['points'])
        self.assertTrue(any('降级' in w for w in out['warnings']))

    def test_empty_evidence(self):
        ev = dict(self._evidence(n=0), messages=[])
        out = summarize.summarize_group(ev, fake_llm)
        self.assertEqual(out['count'], 0)
        self.assertIn('没有可用的文字消息', out['summary'])


class PosterTests(unittest.TestCase):
    def _evidence(self):
        messages = [
            dict(id='db:sid:9001', rowid=11, group='g', group_label='示例群', sender='甲', sender_id='u1',
                 known_sender=True, time='2026-12-19T09:10:00+08:00', text='今天分享了一篇文章 https://example.org/a'),
            dict(id='db:12', rowid=12, group='g', group_label='示例群', sender='乙', sender_id='u2',
                 known_sender=True, time='2026-12-19T09:12:00+08:00', text='我也看了，第三部分最实用'),
        ]
        return dict(schema_version=1, source='wxbase.db', group='g', group_label='示例群', chat_type='group',
                    date='2026-12-19', start='2026-12-19', end='2026-12-19', timezone='Asia/Shanghai',
                    messages=messages, coverage='x', available_range=None)

    def _base(self):
        return dict(
            meta=dict(group='g', date='2026-12-19', title='示例群<br>2026-12-19 群聊日报', kicker='群聊日报',
                      subtitle='可追溯的本地消息摘要', kind='群聊精华日报', verified='摘录草稿 · 待人工归纳核验',
                      lead='', tags=['本地消息', '来源可查']),
            stats=[dict(value='2', label='条消息')],
            stories=[], insights=[], followups=[], links=[],
            summary=dict(text='x', source_ids=['db:11']),
            activity=dict(total=2, hours=[0] * 9 + [2] + [0] * 14,
                          rank=[dict(name='甲', n=1)], unknown_sender_messages=0),
            sources=[dict(id='db:11', group='g', sender='甲', sender_id='u1', time='2026-12-19T09:10:00+08:00',
                          text='今天分享了一篇文章 https://example.org/a', known_sender=True),
                     dict(id='db:12', group='g', sender='乙', sender_id='u2', time='2026-12-19T09:12:00+08:00',
                          text='我也看了，第三部分最实用', known_sender=True)],
            provenance=dict(mode='extractive', coverage='x', timezone='Asia/Shanghai', available_range=None),
            footer=['a', 'b'])

    def test_build_review_maps_ids_and_keeps_verbatim_quotes(self):
        ev, base = self._evidence(), self._base()
        result = dict(mode='llm', summary='本群交流了文章与模板。', points=[
            dict(text='群友分享了文章', source_ids=['db:sid:9001'],
                 quote='今天分享了一篇文章', quote_source_id='db:sid:9001'),
            dict(text='有人觉得第三部分最实用', source_ids=['db:12'],
                 quote='伪造的引语', quote_source_id='db:12'),
        ])
        review = poster.build_review(base, result, ev, 'wxbase.db')
        self.assertEqual(review['stats'], base['stats'])
        self.assertEqual(review['activity'], base['activity'])
        self.assertEqual(review['sources'], base['sources'])
        self.assertEqual(review['summary'], dict(text='本群交流了文章与模板。', source_ids=['db:11', 'db:12']))
        self.assertEqual([s['source_ids'] for s in review['stories']], [['db:11'], ['db:12']])
        s1, s2 = review['stories']
        self.assertEqual(s1['quote'], '今天分享了一篇文章')
        self.assertEqual(s1['quote_source_id'], 'db:11')
        self.assertEqual(s1['quote_by'], '甲 ｜ 09:10:00 ｜ db:11')
        self.assertEqual(s1['evidence'], 1)
        self.assertNotEqual(s2['quote'], '伪造的引语')
        self.assertIn(s2['quote'], '我也看了，第三部分最实用')
        self.assertEqual(s2['quote_by'], '乙 ｜ 09:12:00 ｜ db:12')
        self.assertEqual(review['meta']['verified'], poster._MODE_VERIFIED['llm'])
        self.assertEqual(review['meta']['title'], '示例群<br>2026-12-19 群聊日报')
        self.assertEqual(review['insights'], [])
        self.assertEqual(review['followups'], [])

    def test_poster_id_mapping_and_unsupported_sources(self):
        self.assertEqual(poster.poster_id(dict(id='js:m1'), 'messages.json'), 'm1')
        self.assertEqual(poster.poster_id(dict(id='db:sid:9', rowid=7), 'wxbase.db'), 'db:7')
        with self.assertRaises(ValueError):
            poster.poster_id(dict(id='db:sid:9'), 'wxbase.db')
        with self.assertRaises(ValueError):
            poster.poster_id(dict(id='ck:0'), 'chatlog-keeper')

    def test_render_poster_llm_uses_prepare_then_review(self):
        ev, base = self._evidence(), self._base()
        result = dict(mode='llm', summary='本群交流了文章与模板。',
                      points=[dict(text='群友分享了文章', source_ids=['db:sid:9001'])])
        calls = []

        def fake_run(args, cwd, timeout):
            calls.append(args)
            out = Path(args[args.index('--out') + 1])
            if 'prepare' in args:
                out.mkdir(parents=True, exist_ok=True)
                (out / 'daily.json').write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8')
                return 0, '已准备 2 条消息', ''
            review = json.loads(Path(args[args.index('--review') + 1]).read_text(encoding='utf-8'))
            self.assertEqual(review['stories'][0]['source_ids'], ['db:11'])
            out.mkdir(parents=True, exist_ok=True)
            png = out / '示例群_2026-12-19_日报_01.png'
            png.write_bytes(b'png')
            return 0, '输出：%s (1280×2000)' % png, ''

        with tempfile.TemporaryDirectory() as td, mock.patch.object(poster, '_run', side_effect=fake_run):
            res = poster.render_poster(ev, result, '2026-12-19', 'db', os.path.join(td, 'wxbase.db'),
                                       os.path.join(td, 'posters', 'g'), theme='01')
            self.assertTrue(res['png'].is_file())
        self.assertTrue(res['reviewed'])
        self.assertEqual(len(calls), 2)
        self.assertIn('prepare', calls[0])
        self.assertIn('--review', calls[1])
        self.assertEqual(calls[1][calls[1].index('--compiled-by') + 1], poster.DEFAULT_COMPILED_BY)
        self.assertIn('--motto', calls[1])
        self.assertEqual(res['signoff']['source'], '示例群（wxbase.db，2026-12-19）')

    def test_render_poster_extractive_skips_review(self):
        ev = self._evidence()
        calls = []

        def fake_run(args, cwd, timeout):
            calls.append(args)
            out = Path(args[args.index('--out') + 1])
            out.mkdir(parents=True, exist_ok=True)
            png = out / 'x.png'
            png.write_bytes(b'png')
            return 0, '输出：%s (1280×2000)' % png, ''

        with tempfile.TemporaryDirectory() as td, mock.patch.object(poster, '_run', side_effect=fake_run):
            res = poster.render_poster(ev, dict(mode='extractive', summary='x', points=[]), '2026-12-19',
                                       'db', os.path.join(td, 'wxbase.db'), os.path.join(td, 'posters', 'g'))
        self.assertFalse(res['reviewed'])
        self.assertEqual(len(calls), 1)
        self.assertNotIn('--review', calls[0])
        self.assertIn('--messages', calls[0])
        self.assertEqual(calls[0][calls[0].index('--group') + 1], '示例群')
        self.assertIn('--compiled-by', calls[0])
        self.assertIn('--source-label', calls[0])

    def test_make_signoff_defaults_deterministic_and_overrides(self):
        ev = self._evidence()
        s1 = poster.make_signoff(ev, '2026-12-19')
        s2 = poster.make_signoff(ev, '2026-12-19')
        self.assertEqual(s1, s2)
        self.assertEqual(s1['compiled_by'], poster.DEFAULT_COMPILED_BY)
        self.assertEqual(s1['source'], '示例群（wxbase.db，2026-12-19）')
        self.assertIn(s1['motto'], [m for m, _ in poster.MOTTOS])
        self.assertTrue(s1['motto_by'])
        custom = poster.make_signoff(ev, '2026-12-19', compiled_by='时光AI2050', motto='自定义鼓励语',
                                     motto_by='出自测试', source_label='来源X')
        self.assertEqual(custom, dict(compiled_by='时光AI2050', source='来源X',
                                      motto='自定义鼓励语', motto_by='出自测试'))
        no_motto = poster.make_signoff(ev, '2026-12-19', motto='')
        self.assertNotIn('motto', no_motto)
        self.assertNotIn('motto_by', no_motto)


class ReportAndCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, 'wxbase.db')
        make_db(self.db)
        self.out = os.path.join(self.tmp.name, 'out')
        os.makedirs(self.out, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, argv, env=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False):
            if env is None:
                for k in ('WX_DIGEST_API_KEY', 'OPENAI_API_KEY'):
                    os.environ.pop(k, None)
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_no_ai_markdown_contains_sources(self):
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--out', self.out])
        self.assertEqual(code, 0, err)
        files = list(Path(self.out).glob('*.md'))
        self.assertEqual(len(files), 1)
        md = files[0].read_text(encoding='utf-8')
        self.assertIn('# 2026-12-19 群聊日报', md)
        self.assertIn('## 示例交流群A（3 条消息）', md)
        self.assertIn('[来源: db:', md)
        self.assertIn('摘录草稿', md)
        self.assertIn('来源原文', md)

    def test_local_pointer_no_data_and_partial_range(self):
        config = Path(self.tmp.name) / 'wxlocal'
        config.mkdir()
        pointer = config / 'source.local.txt'
        pointer.write_text(self.db, encoding='utf8')
        dest = Path(self.out) / 'partial.md'
        with mock.patch.object(cli, 'REPO_ROOT', Path(self.tmp.name)):
            code, _, err = self._run(['date', '2026-12-21', '--out', str(dest)])
            self.assertEqual(code, 3)
            self.assertIn('超出范围', err)
            self.assertFalse(dest.exists())
            code, _, err = self._run(['week', '--start', '2026-12-19', '--end', '2026-12-23',
                                      '--out', str(dest)])
            self.assertEqual(code, 0, err)
            self.assertIn('覆盖提醒', dest.read_text(encoding='utf8'))
            pointer.write_text('relative.db', encoding='utf8')
            self.assertEqual(self._run(['list-groups'])[0], 2)
            self.assertEqual(self._run(['list-groups', '--db', self.db])[0], 0)

    def test_private_row_does_not_leak_when_slug_is_shared(self):
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE wx_messages SET chat_raw='demo_group_alpha' WHERE chat_type='private'")
        con.close()
        ev = corpus.from_db(self.db, 'demo_group_alpha', '2026-12-19')
        self.assertEqual(len(ev['messages']), 3)
        self.assertTrue(all('私聊一句测试' not in m['text'] for m in ev['messages']))

    def test_default_is_local_even_with_key(self):
        with mock.patch.object(llm, 'chat') as chat:
            code, _, err = self._run(['date', '2026-12-19', '--db', self.db, '--out', self.out],
                                     env={'WX_DIGEST_API_KEY': 'test-key'})
            self.assertEqual(code, 0, err)
            chat.assert_not_called()

    def test_keeper_time_strings(self):
        for stamp in ('1797638400', '1797638400.0', '1797638400000'):
            self.assertEqual(corpus.parse_time(stamp), corpus.parse_time(1797638400))
        self.assertEqual(corpus.parse_time('2026-12-19').hour, 0)

    def test_batch_keeps_original_offsets_and_reads_once(self):
        path = Path(self.tmp.name) / 'rows.json'
        rows = [dict(ts=1797638400, chat_room=name, is_group_chat=name != 'dm',
                     sender='A', content='hello') for name in ['one', 'dm', 'two', 'one']]
        path.write_text(json.dumps(rows), encoding='utf8')
        day = corpus.parse_time(rows[0]['ts']).date()
        with mock.patch.object(corpus, '_load_json_rows', wraps=corpus._load_json_rows) as load:
            batch = corpus.json_batch(path, day, day, False, lambda gs: [g['group'] for g in gs])
            load.assert_called_once_with(path)
        self.assertEqual([[m['id'] for m in ev['messages']] for ev in batch],
                         [['ck:0', 'ck:3'], ['ck:2']])
        for ev in batch:
            self.assertEqual(ev, corpus.from_json(path, ev['group'], day))

    def test_refuses_source_as_output(self):
        before = Path(self.db).read_bytes()
        code, _, _ = self._run(['date', '2026-12-19', '--db', self.db, '--out', self.db])
        self.assertEqual(code, 2)
        self.assertEqual(before, Path(self.db).read_bytes())

    def test_auto_degrade_without_key(self):
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--ai', '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('自动降级', err)
        md = next(Path(self.out).glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('摘录草稿', md)

    def test_llm_mode_with_fake_model(self):
        with mock.patch.object(llm, 'chat',
                               side_effect=lambda prompt, max_tokens=800, config=None: fake_llm(prompt, max_tokens)):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--ai', '--out', self.out],
                                       env={'WX_DIGEST_API_KEY': 'test-key'})
        self.assertEqual(code, 0, err)
        md = next(Path(self.out).glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('AI 归纳', md)
        self.assertIn('总览为跨群编辑归纳', md)
        self.assertIn('[来源: db:', md)

    def test_week_and_groups_filter(self):
        code, out, err = self._run(['week', '--start', '2026-12-14', '--end', '2026-12-20', '--db', self.db,
                                    '--no-ai', '--groups', '示例交流群A', '--out', self.out])
        self.assertEqual(code, 0, err)
        md = next(Path(self.out).glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('# 2026-12-14 ~ 2026-12-20 群聊周报', md)
        self.assertIn('示例交流群A', md)
        self.assertNotIn('示例交流群B', md)

    def test_include_direct(self):
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--include-direct',
                                    '--out', self.out])
        self.assertEqual(code, 0, err)
        md = next(Path(self.out).glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('私聊·示例用户A', md)

    def test_invalid_date_exit_code(self):
        code, out, err = self._run(['date', '2026/12/19', '--db', self.db])
        self.assertEqual(code, 2)
        self.assertIn('YYYY-MM-DD', err)

    def test_missing_db_exit_code(self):
        code, out, err = self._run(['today', '--db', os.path.join(self.tmp.name, 'nope.db')])
        self.assertEqual(code, 2)
        self.assertIn('分析库不存在', err)

    def test_unknown_group_exit_code(self):
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--groups', '不存在的群'])
        self.assertEqual(code, 2)
        self.assertIn('群名不存在或不唯一', err)

    def test_out_without_suffix_is_directory(self):
        target = os.path.join(self.tmp.name, 'new_out_dir')
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--out', target])
        self.assertEqual(code, 0, err)
        self.assertTrue((Path(target) / '2026-12-19_report.md').is_file())

    def test_out_file_path(self):
        target = os.path.join(self.tmp.name, 'custom_name.md')
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--out', target])
        self.assertEqual(code, 0, err)
        self.assertTrue(Path(target).is_file())

    def test_list_groups_and_info(self):
        code, out, err = self._run(['list-groups', '--db', self.db])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual({g['group'] for g in data}, {'demo_group_alpha', 'demo_group_beta'})
        code, out, err = self._run(['info', '--db', self.db])
        self.assertEqual(code, 0, err)
        self.assertIn('wxbase.db', out)
        self.assertIn('未配置', out)

    def test_chatlog_json_cli(self):
        rows = [dict(ts=int(datetime(2026, 12, 19, 9, i, tzinfo=BEIJING).timestamp()), sender='示例用户A',
                     sender_wxid='wx_a', chat_room='示例群A', conversation_id='roomA@chatroom',
                     content='消息%d 内容内容内容' % i, msg_type=1, is_group_chat=True) for i in range(5)]
        path = os.path.join(self.tmp.name, 'chatlog.json')
        Path(path).write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        code, out, err = self._run(['date', '2026-12-19', '--messages', path, '--no-ai', '--out', self.out])
        self.assertEqual(code, 0, err)
        md = next(Path(self.out).glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('示例群A（5 条消息）', md)
        self.assertIn('ck:', md)

    def test_report_renders_quote_and_warnings(self):
        ev = corpus.from_db(self.db, 'demo_group_alpha', '2026-12-19')
        rep = summarize.build_report([ev], '2026-12-19', '日报', chat_fn=fake_llm, max_chars=1500)
        md = report.render_markdown(rep, {'demo_group_alpha': ev})
        self.assertIn('引文：「', md)
        self.assertIn('生成提示', md) if any(g['warnings'] for g in rep['groups']) else None

    def test_poster_cli_invokes_bridge_per_group(self):
        calls = []

        def fake_render(ev, g, **kw):
            calls.append((g['group'], kw['source_kind'], kw['theme'], Path(kw['out_dir'])))
            png = Path(kw['out_dir']) / 'p.png'
            png.parent.mkdir(parents=True, exist_ok=True)
            png.write_bytes(b'x')
            return dict(png=png, out_dir=Path(kw['out_dir']), reviewed=False)

        with mock.patch.object(cli.poster_mod, 'render_poster', side_effect=fake_render):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai',
                                        '--out', self.out, '--poster'])
        self.assertEqual(code, 0, err)
        self.assertEqual([c[0] for c in calls], ['demo_group_alpha', 'demo_group_beta'])
        self.assertEqual(calls[0][1], 'db')
        self.assertEqual(calls[0][2], 'auto')
        self.assertEqual(calls[0][3], Path(self.out) / 'posters' / 'demo_group_alpha')
        self.assertIn('海报', out)

    def test_poster_dir_option_and_theme(self):
        pdir = os.path.join(self.tmp.name, 'my_posters')
        seen = []

        def fake_render(ev, g, **kw):
            seen.append((kw['theme'], Path(kw['out_dir'])))
            png = Path(kw['out_dir']) / 'p.png'
            png.parent.mkdir(parents=True, exist_ok=True)
            png.write_bytes(b'x')
            return dict(png=png, out_dir=Path(kw['out_dir']), reviewed=True)

        with mock.patch.object(cli.poster_mod, 'render_poster', side_effect=fake_render):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--out', self.out,
                                        '--poster', '--poster-dir', pdir, '--theme', '02'])
        self.assertEqual(code, 0, err)
        self.assertEqual(seen[0][0], '02')
        self.assertEqual(seen[0][1], Path(pdir) / 'demo_group_alpha')
        self.assertIn('海报（AI 归纳）', out)

    def test_poster_week_rejected(self):
        code, out, err = self._run(['week', '--start', '2026-12-14', '--end', '2026-12-20', '--db', self.db,
                                    '--no-ai', '--out', self.out, '--poster'])
        self.assertEqual(code, 2)
        self.assertIn('周报不支持 --poster', err)

    def test_poster_chatlog_rejected(self):
        rows = [dict(ts=int(datetime(2026, 12, 19, 9, i, tzinfo=BEIJING).timestamp()), sender='示例用户A',
                     sender_wxid='wx_a', chat_room='示例群A', conversation_id='roomA@chatroom',
                     content='消息%d 内容内容内容' % i, msg_type=1, is_group_chat=True) for i in range(5)]
        path = os.path.join(self.tmp.name, 'chatlog.json')
        Path(path).write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        code, out, err = self._run(['date', '2026-12-19', '--messages', path, '--no-ai',
                                    '--out', self.out, '--poster'])
        self.assertEqual(code, 2)
        self.assertIn('chatlog-keeper JSON 不支持 --poster', err)

    def test_poster_failure_returns_2_but_keeps_report(self):
        def boom(ev, g, **kw):
            if g['group'] == 'demo_group_alpha':
                raise ValueError('海报生成失败：浏览器不可用')
            png = Path(kw['out_dir']) / 'p.png'
            png.parent.mkdir(parents=True, exist_ok=True)
            png.write_bytes(b'x')
            return dict(png=png, out_dir=Path(kw['out_dir']), reviewed=True)

        with mock.patch.object(cli.poster_mod, 'render_poster', side_effect=boom):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai',
                                        '--out', self.out, '--poster'])
        self.assertEqual(code, 2)
        self.assertIn('海报失败', err)
        self.assertEqual(len(list(Path(self.out).glob('*.md'))), 1)

    def test_poster_signoff_options_and_env_forwarded(self):
        seen = []

        def fake_render(ev, g, **kw):
            seen.append(kw['signoff'])
            png = Path(kw['out_dir']) / 'p.png'
            png.parent.mkdir(parents=True, exist_ok=True)
            png.write_bytes(b'x')
            return dict(png=png, out_dir=Path(kw['out_dir']), reviewed=False)

        with mock.patch.object(cli.poster_mod, 'render_poster', side_effect=fake_render):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--out', self.out,
                                        '--poster', '--compiled-by', '时光AI2050',
                                        '--motto', '每天进步一点点', '--motto-by', '自勉'])
        self.assertEqual(code, 0, err)
        self.assertEqual(seen[0]['compiled_by'], '时光AI2050')
        self.assertEqual(seen[0]['motto'], '每天进步一点点')
        self.assertEqual(seen[0]['motto_by'], '自勉')
        self.assertEqual(seen[0]['source'], '示例交流群A（wxbase.db，2026-12-19）')
        seen.clear()
        with mock.patch.object(cli.poster_mod, 'render_poster', side_effect=fake_render):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--no-ai', '--out', self.out,
                                        '--poster', '--motto', ''], env={'WX_DIGEST_COMPILED_BY': '环境变量整理人'})
        self.assertEqual(code, 0, err)
        self.assertEqual(seen[0]['compiled_by'], '环境变量整理人')
        self.assertNotIn('motto', seen[0])

    def test_themes_command(self):
        code, out, err = self._run(['themes'])
        self.assertEqual(code, 0, err)
        for name in ('深海领航', '碧海启航', '紫霞烟岚', '禅意暖陶'):
            self.assertIn(name, out)
        self.assertIn('--theme', out)


if __name__ == '__main__':
    unittest.main()
