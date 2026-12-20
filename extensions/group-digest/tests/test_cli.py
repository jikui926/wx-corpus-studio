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


if __name__=='__main__':unittest.main()
