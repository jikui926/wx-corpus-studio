import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ENGINE=Path(__file__).resolve().parents[1]/'engine'
sys.path.insert(0,str(ENGINE))
import build_full
import validation
import themes
import corpus
import digest
import render_full


class CliTests(unittest.TestCase):
    def test_browser_jobs_do_not_overlap_and_lock_is_released(self):
        from browser_lock import browser_lock
        code="import sys;sys.path.insert(0,%r);from browser_lock import browser_lock\ntry:\n with browser_lock(timeout=.1): pass\nexcept TimeoutError:sys.exit(2)" % str(ENGINE)
        with browser_lock(timeout=.1):
            self.assertEqual(subprocess.run([sys.executable,'-c',code],capture_output=True).returncode,2)
        self.assertEqual(subprocess.run([sys.executable,'-c',code],capture_output=True).returncode,0)

    def test_auto_uses_input_topic(self):
        d=json.loads((ENGINE.parent/'data/daily_sample.json').read_text(encoding='utf-8'))
        d['meta']['kind']='AI 模型发布';d['meta']['title']='示例';d['meta']['subtitle']=''
        self.assertEqual(themes.resolve('auto',validation.topic(d))[0]['id'],'purple_mist')
        self.assertEqual(themes.resolve('auto',validation.topic(d,'航海阶段战报'))[0]['id'],'deep_voyage')

    def test_prepare_and_invalid_review_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'out';args=[sys.executable,str(ENGINE/'daily.py'),'prepare','--messages',
                str(ENGINE.parent/'data/messages_sample.json'),'--group','星图读书实验室','--date','2026-01-01','--out',str(out)]
            r=subprocess.run(args,capture_output=True)
            self.assertEqual(r.returncode,0)
            d=json.loads((out/'daily.json').read_text(encoding='utf-8'))
            self.assertEqual(d['activity']['total'],8)
            d['stories'][0]['quote']='不存在的引语'
            review=Path(td)/'bad.json';review.write_text(json.dumps(d,ensure_ascii=False),encoding='utf-8')
            r=subprocess.run(args+['--review',str(review)],capture_output=True)
            self.assertEqual(r.returncode,2)

    def test_path_and_data_validation(self):
        self.assertNotIn('/',validation.safe_name('../../danger'))
        with self.assertRaises(ValueError):validation.validate_data({'meta':{}})

    def test_browser_failure_is_a_visible_error(self):
        d=json.loads((ENGINE.parent/'data/daily_sample.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as td,patch('shot.probe',side_effect=RuntimeError('浏览器不可用')):
            self.assertEqual(build_full.main(['--output-dir',td],data=d),2)
            self.assertFalse(list(Path(td).glob('*.png')))

    def test_signoff_block_renders_and_escapes(self):
        d=json.loads((ENGINE.parent/'data/daily_sample.json').read_text(encoding='utf-8'))
        d['signoff']=dict(compiled_by='整理人甲',source='示例来源群（wxbase.db，2026-01-01）',
                          motto='道虽迩，不行不至；事虽小，不为不成。',motto_by='荀子《修身》')
        validation.validate_data(d)
        html=render_full.render_full(themes.get_theme('01'),d)
        for s in ('道虽迩，不行不至；事虽小，不为不成。','—— 荀子《修身》',
                  '整理：整理人甲','数据来源：示例来源群（wxbase.db，2026-01-01）','class="signoff"'):
            self.assertIn(s,html)
        d['signoff']=dict(motto='<b>不该原样出现</b>')
        html=render_full.render_full(themes.get_theme('01'),d)
        self.assertNotIn('<b>不该原样出现</b>',html)
        self.assertIn('&lt;b&gt;不该原样出现&lt;/b&gt;',html)
        d['signoff']=dict(motto='只有名言')
        html=render_full.render_full(themes.get_theme('01'),d)
        self.assertIn('只有名言',html)
        self.assertNotIn('整理：',html)
        self.assertNotIn('数据来源：',html)
        with self.assertRaises(ValueError):
            validation.validate_data(dict(d,signoff=['bad']))
        with self.assertRaises(ValueError):
            validation.validate_data(dict(d,signoff=dict(motto=123)))

    def test_daily_cli_signoff_flags_written_to_daily_json(self):
        with tempfile.TemporaryDirectory() as td:
            r=subprocess.run([sys.executable,str(ENGINE/'daily.py'),'prepare','--messages',
                str(ENGINE.parent/'data/messages_sample.json'),'--group','星图读书实验室','--date','2026-01-01',
                '--out',td,'--compiled-by','整理人乙','--source-label','来源乙',
                '--motto','名言乙','--motto-by','出处乙'],capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
            daily=json.loads((Path(td)/'daily.json').read_text(encoding='utf-8'))
            self.assertEqual(daily['signoff'],dict(compiled_by='整理人乙',source='来源乙',
                                                   motto='名言乙',motto_by='出处乙'))


if __name__=='__main__':unittest.main()
