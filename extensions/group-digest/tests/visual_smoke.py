"""Manual browser integration checks; run after the fast unittest suite."""
import copy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'engine'))
import build_full
import sample_data
import shot
import themes
import render_full


def main():
    out=Path(sys.argv[1] if len(sys.argv)>1 else ROOT/'generated/visual_checks').resolve()
    summary=[]
    sample=sample_data.get_sample()
    for n in ('01','02','03','04'):
        folder=out/('theme_'+n)
        rc=build_full.main(['--theme',n,'--output-dir',str(folder)],data=sample)
        summary.append(dict(case='theme_'+n,exit=rc))
    cases={
        'empty':dict(stats=[],stories=[],insights=[],followups=[],links=[],activity={}),
        'zero':dict(activity=dict(hours=[0]*24,total=0,rank=[])),
        'long':dict(stories=[dict(sample['stories'][0],title='用虚构长标题检验自动换行和信息完整性。'*12,
                                  background='仅用于边界验收的独立虚构段落。'*45)]),
        'many':dict(stories=sample['stories']*2,links=[dict(no='01',title='长 URL',
                          url='https://example.org/'+('abc'*90),note='仅为换行测试')]),
    }
    for name,patch in cases.items():
        d=copy.deepcopy(sample);d.update(patch)
        rc=build_full.main(['--theme','02','--output-dir',str(out/name)],data=d)
        summary.append(dict(case=name,exit=rc))
    # Confirm nested colored runs and formerly uninstrumented hour labels are measured.
    hp=out/'probe_coverage.html'
    render_full.render_full_file(themes.get_theme('01'),sample,str(hp),show_probe_script=True)
    probes,_=shot.probe(str(hp),640,1200)
    colors={p['c'] for p in probes if p['k']=='who'}
    captured=bool(colors) and any(p['k']=='SPAN' and p['t']=='0' for p in probes)
    summary.append(dict(case='nested_and_hour_probe_coverage',exit=0 if captured else 1))
    (out/'visual_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    return 1 if any(r['exit'] for r in summary) else 0


if __name__=='__main__':sys.exit(main())
