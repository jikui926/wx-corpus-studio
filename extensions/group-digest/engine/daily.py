"""Group + date -> evidence -> extractive/reviewed digest -> validated poster."""
import argparse
import json
from pathlib import Path
import sys
import sqlite3
import subprocess

import corpus
import digest
from validation import safe_name


def write_json(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    subs=ap.add_subparsers(dest='command',required=True)
    listing=subs.add_parser('list-groups',help='列出数据源中的群与可用范围')
    source=listing.add_mutually_exclusive_group(required=True)
    source.add_argument('--db');source.add_argument('--messages')
    for command in ('prepare','generate'):
        p=subs.add_parser(command,help='只准备证据和草稿' if command=='prepare' else '生成完整日报')
        source=p.add_mutually_exclusive_group(required=True)
        source.add_argument('--db',help='上游生成的 wxbase.db，只读')
        source.add_argument('--messages',help='标准消息 JSON')
        p.add_argument('--group',required=True)
        p.add_argument('--date',required=True,help='北京时间 YYYY-MM-DD')
        p.add_argument('--out',required=True,help='私有输出目录；不会上传')
        p.add_argument('--review',help='AI/人工整理的完整日报 JSON，需通过来源与统计校验')
        p.add_argument('--theme',default='01')
        p.add_argument('--kind')
        p.add_argument('--compiled-by',help='海报页尾：整理人署名（可选）')
        p.add_argument('--source-label',help='海报页尾：数据来源说明（可选）')
        p.add_argument('--motto',help='海报页尾：勉励语/名言（可选）')
        p.add_argument('--motto-by',help='海报页尾：名言出处（可选）')
    args=ap.parse_args(argv)
    try:
        if args.command=='list-groups':
            if args.db:obj=corpus.db_groups(args.db)
            else:
                obj=json.loads(Path(args.messages).read_text(encoding='utf-8'))
                rows=obj['messages'] if isinstance(obj,dict) else obj
                obj=sorted(set(m['group'] for m in rows))
            print(json.dumps(obj,ensure_ascii=False,indent=2));return 0
        ev=corpus.from_db(args.db,args.group,args.date) if args.db else corpus.from_json(args.messages,args.group,args.date)
        out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=True)
        if args.review:
            data=json.loads(Path(args.review).read_text(encoding='utf-8'))
            digest.validate_review(data,ev)
            data['provenance'].update(mode='reviewed',semantic_status='AI/人工归纳，来源存在性校验通过，不等同于外部事实核验')
            data['meta']['verified']='归纳稿 · 来源与统计校验通过 · 外部事实待核'
        else:
            data=digest.extractive(ev)
            digest.validate_review(data,ev)
        signoff={k:v for k,v in (('compiled_by',args.compiled_by),('source',args.source_label),
                                 ('motto',args.motto),('motto_by',args.motto_by)) if v}
        if signoff:data['signoff']=signoff
        write_json(out/'evidence.json',ev)
        write_json(out/'sources.json',ev['messages'])
        write_json(out/'daily.json',data)
        write_json(out/'validation.json',dict(messages=len(ev['messages']),group=ev['group'],date=ev['date'],
            source_validation='passed',mode=data['provenance']['mode'],coverage=ev['coverage']))
        print('已准备 %d 条消息，日期 %s，目录 %s'%(len(ev['messages']),ev['date'],out))
        if args.command=='prepare':return 0
        import build_full
        argv=['--theme',args.theme,'--output-dir',str(out)]
        if args.kind:argv+=['--kind',args.kind]
        return build_full.main(argv,data=data)
    except (ValueError,KeyError,TypeError,OSError,sqlite3.DatabaseError,subprocess.TimeoutExpired) as e:
        print('日报生成失败：%s'%e,file=sys.stderr);return 2


if __name__=='__main__':sys.exit(main())
