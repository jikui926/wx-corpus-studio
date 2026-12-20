"""Validate external poster inputs; no silent fallback for malformed data."""
from datetime import date
import math
import re
import hashlib


def safe_name(value):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(value)).strip(' .')
    if not name:raise ValueError('输出名称不能为空')
    return name if len(name)<=100 else name[:88]+'_'+hashlib.sha256(name.encode('utf-8')).hexdigest()[:10]


def validate_data(data):
    if not isinstance(data,dict) or not isinstance(data.get('meta'),dict):
        raise ValueError('JSON 缺少 meta 对象')
    for key in ('group','date','title'):
        if not isinstance(data['meta'].get(key),str) or not data['meta'][key].strip():
            raise ValueError('meta.%s 不能为空'%key)
    date.fromisoformat(data['meta']['date'])
    for key in ('stats','stories','insights','followups','links','footer'):
        if key in data and not isinstance(data[key],list):raise ValueError('%s 必须为列表'%key)
    required={'stats':('value','label'),'stories':('no','title'),'insights':('type','title','body'),
              'followups':('text',),'links':('no','title')}
    for key,fields in required.items():
        for row in data.get(key,[]):
            if not isinstance(row,dict) or any(k not in row for k in fields):raise ValueError('%s 条目字段不完整'%key)
            if 'evidence' in row and (type(row['evidence']) is not int or row['evidence']<0):
                raise ValueError('依据条数必须为非负整数')
            if 'source_ids' in row and (not isinstance(row['source_ids'],list) or any(not isinstance(i,str) for i in row['source_ids'])):
                raise ValueError('source_ids 必须为字符串列表')
    act=data.get('activity') or {}
    if not isinstance(act,dict):raise ValueError('activity 必须为对象')
    hours=act.get('hours')
    if hours is not None:
        if not isinstance(hours,list) or len(hours)!=24 or any(type(n) is not int or n<0 for n in hours):
            raise ValueError('hours 必须为 24 个非负整数')
        if 'total' in act and sum(hours)!=act['total']:raise ValueError('小时统计之和与消息总量不一致')
    for row in act.get('rank',[]):
        if not isinstance(row.get('name'),str) or type(row.get('n')) is not int or row['n']<0:
            raise ValueError('排行必须包含姓名和非负整数 n')
    for link in data.get('links',[]):
        if link.get('url') and not str(link['url']).startswith(('https://','http://')):
            raise ValueError('URL 仅支持 http/https')
    so=data.get('signoff')
    if so is not None:
        if not isinstance(so,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in so.items()):
            raise ValueError('signoff 必须为字符串键值对象')
    return data


def topic(data,kind=None):
    if kind:return kind
    meta=data['meta']
    return ' '.join(str(meta.get(k,'')) for k in ('kind','title','subtitle','tags'))
