import copy
import importlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.corpus = importlib.import_module('corpus')
        self.digest = importlib.import_module('digest')

    def messages(self):
        return [dict(id='m1',group='示例组',sender='甲',time='2026-01-01T00:00:00+08:00',text='明天请确认测试方案 https://example.org/check'),
                dict(id='m2',group='示例组',sender='乙',time='2025-12-31T16:05:00Z',text='测试方案已经放在文档中'),
                dict(id='m3',group='另一个组',sender='丙',time='2026-01-01T01:00:00+08:00',text='不应混入'),
                dict(id='m4',group='示例组',sender='甲',time='2026-01-02T00:00:00+08:00',text='不属于前一天')]

    def test_date_group_timezone_and_stats(self):
        evidence=self.corpus.select_messages(self.messages(),'示例组','2026-01-01')
        self.assertEqual([x['id'] for x in evidence['messages']],['m1','m2'])
        d=self.digest.extractive(evidence)
        self.assertEqual(d['activity']['total'],2)
        self.assertEqual(sum(d['activity']['hours']),2)
        self.assertEqual(len(d['sources']),2)
        self.assertEqual(d['links'][0]['url'],'https://example.org/check')
        self.digest.validate_review(d,evidence)

    def test_no_message_is_supported(self):
        ev=self.corpus.select_messages(self.messages(),'示例组','2026-01-03')
        d=self.digest.extractive(ev)
        self.assertEqual(d['activity']['total'],0)
        self.assertIn('没有',d['summary']['text'])
        self.digest.validate_review(d,ev)

    def test_unknown_and_ambiguous_group_fail(self):
        for query in ('不存在','组'):
            with self.assertRaises(ValueError):self.corpus.select_messages(self.messages(),query,'2026-01-01')

    def test_forged_quote_stats_and_source_rejected(self):
        ev=self.corpus.select_messages(self.messages(),'示例组','2026-01-01')
        d=self.digest.extractive(ev)
        for change in (lambda x:x['activity'].update(total=99),
                       lambda x:x['stories'][0].update(quote='这句话不存在'),
                       lambda x:x['stories'][0].update(source_ids=['unknown']),
                       lambda x:x['stories'][0].update(quote_by='错误署名'),
                       lambda x:x['stories'][0].update(evidence=99),
                       lambda x:x['meta'].update(date='2026-01-02')):
            bad=copy.deepcopy(d);change(bad)
            with self.assertRaises(ValueError):self.digest.validate_review(bad,ev)

    def test_unknown_sender_is_not_counted_as_a_person(self):
        rows=self.messages()[:1]+[dict(id='system',group='示例组',sender='',time='2026-01-01T02:00:00+08:00',text='撤回消息')]
        ev=self.corpus.select_messages(rows,'示例组','2026-01-01')
        d=self.digest.extractive(ev)
        self.assertEqual(d['stats'][1]['value'],'1')
        self.assertEqual(d['activity']['unknown_sender_messages'],1)

    def test_duplicate_and_invalid_date(self):
        rows=self.messages();rows.append(dict(rows[0],text='同 ID 的不同内容'))
        with self.assertRaises(ValueError):self.corpus.select_messages(rows,'示例组','2026-01-01')
        with self.assertRaises(ValueError):self.corpus.select_messages(self.messages(),'示例组','2026-02-30')

    def test_media_secret_is_redacted(self):
        value=self.corpus.redact_media_keys('<img aeskey="NOT_A_REAL_SECRET"/><aeskey>FAKE_VALUE</aeskey>')
        self.assertNotIn('NOT_A_REAL_SECRET',value)
        self.assertNotIn('FAKE_VALUE',value)
        url=self.corpus.redact_media_keys('https://example.org/file?sign=FAKE_SIGNATURE&filekey=FAKE_KEY')
        self.assertNotIn('FAKE_SIGNATURE',url)
        self.assertNotIn('FAKE_KEY',url)

    def test_technical_payment_and_avatar_urls_are_not_resources(self):
        self.assertEqual(self.digest.urls('https://wx.qlogo.cn/avatar https://wxapp.tenpay.com/pay?sign=FAKE'),[])
        self.assertEqual(self.digest.urls('https://example.org/article'),['https://example.org/article'])

    def test_read_only_sqlite(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'corpus.db';c=sqlite3.connect(p)
            c.execute('create table wx_messages(id integer primary key, chat_raw text, sender_full text, text text, ts_iso text)')
            c.execute('insert into wx_messages values(1,?,?,?,?)',('示例组','甲','测试消息','2026-01-01T12:00:00'))
            c.commit();c.close();before=p.read_bytes()
            ev=self.corpus.from_db(p,'示例组','2026-01-01')
            self.assertEqual(len(ev['messages']),1);self.assertEqual(before,p.read_bytes())


if __name__=='__main__':unittest.main()
