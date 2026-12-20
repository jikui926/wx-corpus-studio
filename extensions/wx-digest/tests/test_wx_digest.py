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
        ids = list(dict.fromkeys(re.findall(r'(?:db|ck|js):[A-Za-z0-9]+', prompt)))
        return json.dumps({
            'summary': '本时段群内主要交流了文章分享与模板需求。',
            'points': [{'text': '群友分享了文章并有人求模板', 'source_ids': ids[:2]}]},
            ensure_ascii=False)
    ids = re.findall(r'\[((?:db|ck|js):[A-Za-z0-9]+)\]', prompt)
    lines = {m.group(1): m.group(2).strip() for m in re.finditer(r'\[((?:db|ck|js):[A-Za-z0-9]+)\] [^\n]*?：(.+)', prompt)}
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

    def test_auto_degrade_without_key(self):
        code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('自动降级', err)
        md = next(Path(self.out).glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('摘录草稿', md)

    def test_llm_mode_with_fake_model(self):
        with mock.patch.object(llm, 'chat',
                               side_effect=lambda prompt, max_tokens=800, config=None: fake_llm(prompt, max_tokens)):
            code, out, err = self._run(['date', '2026-12-19', '--db', self.db, '--out', self.out],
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


if __name__ == '__main__':
    unittest.main()
