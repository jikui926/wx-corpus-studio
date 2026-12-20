"""Deterministic extractive digest and evidence validation for AI review drafts."""
from collections import Counter
import copy
import html
import re
from urllib.parse import urlsplit
from corpus import parse_time


def clean_text(text):
    # Keep typed URLs from app-message XML, but do not display XML envelopes as prose.
    text = html.unescape(text)
    text = re.sub(r'<!\[CDATA\[(.*?)\]\]>',r'\1',text,flags=re.S)
    return re.sub(r'\s+',' ',re.sub(r'<[^>]+>',' ',text)).strip()


def urls(text):
    result=[]
    for u in re.findall(r'https?://[^\s<>"\x27]+',html.unescape(text)):
        u=u.rstrip('.,，。；;）)】]')
        host=(urlsplit(u).hostname or '').lower()
        if '[REDACTED' in u or any(host==h or host.endswith('.'+h) for h in ('qlogo.cn','tenpay.com','wxapp.tc.qq.com')):
            continue
        if host=='support.weixin.qq.com' and ('w_unsupport' in u or urlsplit(u).path=='/update/'):
            continue
        result.append(u)
    return list(dict.fromkeys(result))


def base_data(evidence):
    messages=evidence['messages']; count=len(messages)
    hours=[0]*24
    rank=Counter()
    for m in messages:
        hours[parse_time(m['time']).hour]+=1
        if m.get('known_sender',m['sender']!='未知'):
            rank[(m.get('sender_id',m['sender']),m['sender'])]+=1
    links=[]; seen=set()
    for m in messages:
        for u in urls(m['text']):
            if u not in seen:
                seen.add(u);links.append(dict(no='%02d'%(len(links)+1),title='群内分享链接',url=u,
                    note='%s %s ｜ 来源 %s'%(m['sender'],m['time'][11:19],m['id']),source_ids=[m['id']]))
    peak=str(hours.index(max(hours))) if count else '—'
    group,day=evidence['group'],evidence['date']
    return dict(meta=dict(group=group,date=day,title=group+'<br>'+day+' 群聊日报',
                         kicker='群聊日报',subtitle='可追溯的本地消息摘要',kind='群聊精华日报',
                         verified='摘录草稿 · 待人工归纳核验',lead='',tags=['本地消息','来源可查']),
                stats=[dict(value=str(count),label='条消息'),dict(value=str(len(rank)),label='位可识别发言人'),
                       dict(value=str(len(seen)),label='个可用链接'),dict(value=peak,label='峰值小时')],
                stories=[],insights=[],followups=[],links=links,
                summary=dict(text='当天没有可用消息。' if not count else '当日 %d 条消息，%d 人参与；以下是来源摘录，尚未进行 AI 语义归纳。'%(count,len(rank)),source_ids=[]),
                activity=dict(total=count,hours=hours,rank=[dict(name=n[1],n=v) for n,v in rank.most_common(10)],
                    unknown_sender_messages=sum(not m.get('known_sender',m['sender']!='未知') for m in messages)),
                sources=copy.deepcopy(messages),provenance=dict(mode='extractive',coverage=evidence['coverage'],
                   timezone=evidence['timezone'],available_range=evidence.get('available_range')),
                footer=['统计来自所选数据源；消息 ID、发言人和时间见 sources.json','摘录草稿，引用存在性已校验；观点与事实仍需人工复核'])


def extractive(evidence):
    d=base_data(evidence)
    # Cluster repeated/nearby content using token overlap; label as excerpts, never infer a consensus.
    groups=[]
    for m in evidence['messages']:
        text=clean_text(m['text'])
        if len(text)<12 or text.startswith(('<?xml','[图片]','[表情]')):
            continue
        grams=set(text[i:i+2] for i in range(len(text)-1))
        target=next((g for g in groups if len(grams & g['grams'])/max(1,min(len(grams),len(g['grams'])))>.45),None)
        if target is None:
            groups.append(dict(grams=grams,items=[m]))
        else:
            target['items'].append(m)
    groups.sort(key=lambda g:(len(g['items']),min(len(clean_text(m['text'])),200)),reverse=True)
    for g in groups[:5]:
        m=g['items'][0];text=clean_text(m['text']);ids=[x['id'] for x in g['items']]
        d['stories'].append(dict(no='%02d'%(len(d['stories'])+1),title='消息摘录：'+text[:36],
            body=text,background='按内容相似度聚合的原消息摘录，不代表群内共识。',
            points=[dict(who=x['sender'],text=clean_text(x['text'])[:220],source_ids=[x['id']]) for x in g['items'][:3]],
            controversy='尚未进行语义判断',conclusion=dict(type='待审核',text='请结合来源核查上下文'),
            quote=text[:100],quote_by=m['sender']+' ｜ '+m['time'][11:19]+' ｜ '+m['id'],
            quote_source_id=m['id'],source_ids=ids,evidence=len(ids)))
    d['summary']['source_ids']=[m['id'] for g in groups[:5] for m in g['items']]
    return d


def validate_review(data,evidence):
    expected=base_data(evidence)
    for k in ('group','date'):
        if data['meta'][k]!=expected['meta'][k]:raise ValueError('审核稿不能更改所选群和日期')
    if data.get('activity')!=expected['activity'] or data.get('stats')!=expected['stats']:
        raise ValueError('审核稿统计与原消息不一致')
    index={m['id']:m for m in evidence['messages']}
    def check_refs(obj,required=False):
        ids=obj.get('source_ids',[])
        if not isinstance(ids,list) or len(ids)!=len(set(ids)) or any(i not in index for i in ids):
            raise ValueError('来源 ID 无效或重复')
        if required and not ids:raise ValueError('内容缺少来源 ID')
        if 'evidence' in obj and obj['evidence']!=len(ids):raise ValueError('依据条数必须等于关联消息数')
        return ids
    for key in ('stories','insights','followups','links'):
        for item in data.get(key,[]):
            ids=check_refs(item,required=True)
            if item.get('quote'):
                qid=item.get('quote_source_id')
                if qid not in ids or item['quote'] not in clean_text(index[qid]['text']):
                    raise ValueError('引语必须逐字存在于关联原消息，不能把概括放进引号')
                if item.get('quote_by') != index[qid]['sender']+' ｜ '+index[qid]['time'][11:19]+' ｜ '+qid:
                    raise ValueError('引语署名必须与源消息姓名和时间一致')
            for point in item.get('points',[]):
                point_ids=check_refs(point,True)
                if not set(point_ids)<=set(ids):raise ValueError('观点来源必须属于所属话题')
                if point.get('who') not in {index[i]['sender'] for i in point_ids}:
                    raise ValueError('观点署名必须对应源消息')
            if key=='links':
                if item.get('url') not in {u for i in ids for u in urls(index[i]['text'])}:
                    raise ValueError('URL 不存在于关联原消息')
    check_refs(data.get('summary',{}),required=bool(evidence['messages']))
    if data.get('sources')!=expected['sources']:raise ValueError('审核稿不能替换原始证据')
    return True
