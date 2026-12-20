"""Render a validated digest to HTML/PNG with text-run contrast checks."""
import argparse
import json
from pathlib import Path
import sys
import subprocess
from PIL import Image
import shot
import themes as T
import render_full as RF
import contrast as C
from validation import validate_data, safe_name, topic
from fontutil import get_font

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
DATA=ROOT/'data/daily_sample.json'


def main(argv=None,data=None,theme=None):
    ap=argparse.ArgumentParser(description='群聊日报长图导出')
    ap.add_argument('--theme',default='01')
    ap.add_argument('--kind',help='auto 匹配的内容类型；默认读取 JSON 标题/类型')
    ap.add_argument('--formats',choices=['poster'],default='poster',help='兼容旧入口，仅支持 poster')
    ap.add_argument('--data')
    ap.add_argument('--output-dir',default=str(ROOT/'generated'))
    ap.add_argument('--no-check',action='store_true',help='明确生成未校验产物')
    args=ap.parse_args(argv)
    status_path=None
    try:
        if data is None:data=json.loads(Path(args.data or DATA).read_text(encoding='utf-8'))
        validate_data(data)
        get_font(12)  # Fail visibly rather than producing missing Chinese glyphs.
        if theme is None:theme,why=T.resolve(args.theme,topic(data,args.kind))
        out=Path(args.output_dir).resolve();out.mkdir(parents=True,exist_ok=True)
        stem=safe_name('%s_%s_日报_%s'%(data['meta']['group'],data['meta']['date'],theme['name']))
        if args.no_check:stem+='_未校验'
        status_path=out/(stem+'_status.json')
        status_path.write_text(json.dumps(dict(success=False,phase='rendering')),encoding='utf-8')
        hp=out/(stem+'.html')
        RF.render_full_file(theme,data,str(hp),show_probe_script=True)
        probes,page_h=shot.probe(str(hp),RF.R.CANVAS_W,1200)
        if page_h>24000:raise ValueError('内容超过安全长图高度，请减少内容或分日期输出')
        png=Path(shot.WORK)/'poster.png';bg=Path(shot.WORK)/'background.png'
        shot.shot(str(hp),str(png),RF.R.CANVAS_W,page_h+24)
        results=[]
        if not args.no_check:
            shot.shot(str(hp),str(bg),RF.R.CANVAS_W,page_h+24,bg_only=True)
            results=C.analyze(str(bg),probes,scale=shot.SCALE)
            report=dict(theme=theme['id'],total=len(results),fails=[r for r in results if not r['pass']],items=results)
            (out/(stem+'_contrast.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(C.report_text(theme['name'],results))
            if report['fails']:
                print('校验失败：保留 HTML 和报告，不交付 PNG。')
                return 1
        dst=out/(stem+'.png')
        with Image.open(png) as im:
            im.convert('RGB').crop((0,0,im.width,page_h*shot.SCALE)).save(dst)
        status_path.write_text(json.dumps(dict(success=True,checked=not args.no_check,png=dst.name),ensure_ascii=False),encoding='utf-8')
        print('输出：%s (%d×%d)'%(dst,RF.R.CANVAS_W*shot.SCALE,page_h*shot.SCALE))
        return 0
    except (ValueError,KeyError,TypeError,OSError,RuntimeError,subprocess.TimeoutExpired) as e:
        if status_path:
            status_path.write_text(json.dumps(dict(success=False,phase='failed')),encoding='utf-8')
        print('导出失败：%s'%e,file=sys.stderr)
        return 2


if __name__=='__main__':sys.exit(main())
