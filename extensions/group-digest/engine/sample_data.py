"""Fully fictional fixture shared by all theme previews."""
import copy
import json
from pathlib import Path
SAMPLE=json.loads((Path(__file__).resolve().parent.parent/'data/daily_sample.json').read_text(encoding='utf-8'))
BOUNDARY_CASES={
 'missing_stats':dict(desc='缺失统计',patch=lambda d:d.update(stats=[],activity={})),
 'long_text':dict(desc='长文本',patch=lambda d:d['stories'][0].update(title='虚构的目录索引测试标题。'*18,body='此段仅用于检验自动换行和布局。'*40)),
 'many_items':dict(desc='列表翻倍',patch=lambda d:d['stories'].extend(copy.deepcopy(d['stories']))),
 'empty_list':dict(desc='空列表',patch=lambda d:d.update(stories=[],points=[],followups=[],insights=[],links=[],activity={})),
}
def get_sample():return copy.deepcopy(SAMPLE)
def get_boundary(name):
 d=get_sample();BOUNDARY_CASES[name]['patch'](d);return d
