import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ENGINE = Path(__file__).resolve().parents[1] / 'engine'
sys.path.insert(0, str(ENGINE))
import contrast
import render_full
import render
import themes


def sample():
    return json.loads((ENGINE.parent / 'data/daily_sample.json').read_text(encoding='utf-8'))


class RenderingRegression(unittest.TestCase):
    def test_preview_title_uses_line_breaks_without_exposing_markup(self):
        d=sample();d['meta']['title']='第一行<br>第二行'
        html=render.render(themes.get_theme('01'),d,compact=True)
        self.assertFalse('&lt;br&gt;' in html)
        self.assertTrue('第一行<br>第二行' in html)

    def test_missing_activity_and_zero_hours(self):
        for activity in (None, {}, {'hours': [0] * 24}):
            d = sample()
            d['activity'] = activity
            self.assertIn('暂无', render_full.render_full(themes.get_theme('01'), d))

    def test_summary_and_source_url_survive(self):
        d = sample()
        d['summary'] = {'text': 'UNIQUE_SUMMARY'}
        d['links'] = [{'no': '01', 'title': 'link', 'url': 'https://example.org/source', 'note': ''}]
        html = render_full.render_full(themes.get_theme('01'), d)
        self.assertIn('UNIQUE_SUMMARY', html)
        self.assertIn('https://example.org/source', html)

    def test_worst_background_not_filtered_out(self):
        with tempfile.TemporaryDirectory() as td:
            a = np.full((100, 100, 3), 255, dtype=np.uint8)
            a[:, 75:95] = 80
            p = Path(td) / 'bg.png'
            Image.fromarray(a).save(p)
            probe = dict(k='t', x=0, y=0, w=100, h=100, c='rgb(0, 0, 0)', fs=12, fw='400', t='text')
            self.assertFalse(contrast.analyze(str(p), [probe], scale=1)[0]['pass'])
            probe['x'] = 1000
            result = contrast.analyze(str(p), [probe], scale=1)
            self.assertEqual(len(result), 1)
            self.assertFalse(result[0]['pass'])

    def test_partial_clipping_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'bg.png'; Image.new('RGB', (100,100),'white').save(p)
            probe=dict(k='t', x=-5, y=10, w=30, h=10,c='rgb(0,0,0)',fs=12,fw='400',t='text')
            self.assertFalse(contrast.analyze(str(p),[probe],scale=1)[0]['pass'])

    def test_transparent_text_and_empty_coverage_fail(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bg.png';Image.new('RGB',(40,40),'white').save(p)
            probe=dict(k='t',x=1,y=1,w=20,h=20,c='rgba(0,0,0,0.1)',fs=12,fw='400',t='text')
            self.assertFalse(contrast.analyze(str(p),[probe],scale=1)[0]['pass'])
            self.assertFalse(contrast.analyze(str(p),[],scale=1)[0]['pass'])


if __name__ == '__main__':
    unittest.main()
