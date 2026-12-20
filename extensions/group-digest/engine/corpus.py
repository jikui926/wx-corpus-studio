"""Read-only adapters for wxbase.db and a documented messages JSON format."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import hashlib

BEIJING = timezone(timedelta(hours=8))


def redact_media_keys(text):
    # Export human-readable evidence, never embedded WeChat media decryption material.
    text = re.sub(r'(?i)(\b(?:\w*aeskey|encryptkey|authkey)\s*=\s*)(["\x27])[^"\x27]*\2',r'\1"[REDACTED]"',str(text or ''))
    text=re.sub(r'(?is)(<(?:\w*aeskey|encryptkey|authkey)[^>]*>).*?(</(?:\w*aeskey|encryptkey|authkey)>)',r'\1[REDACTED]\2',text)
    return re.sub(r'(?i)((?:[?&]|&amp;)(?:sign|signature|token|access_token|authkey|filekey|aeskey|key|ticket)=)[^&\s<>"\x27]*',r'\1[REDACTED]',text)


def parse_time(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, BEIJING)
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return dt.replace(tzinfo=BEIJING) if dt.tzinfo is None else dt.astimezone(BEIJING)


def resolve_group(groups, query):
    groups = sorted(set(groups))
    if query in groups:
        return query
    normalize = lambda s: re.sub(r'[^\w\u4e00-\u9fff]', '', s).replace('_','').casefold()
    exact = [g for g in groups if normalize(g) == normalize(query)]
    matches = exact or [g for g in groups if normalize(query) and normalize(query) in normalize(g)]
    if len(matches) != 1:
        raise ValueError('群名不存在或不唯一，请先用 list-groups 查询后传入完整名称')
    return matches[0]


def select_messages(messages, group, day, groups=None):
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError('日期必须为 YYYY-MM-DD')
    selected = resolve_group(groups or [m['group'] for m in messages], group)
    out, seen = [], {}
    for m in messages:
        if m['group'] != selected:
            continue
        dt = parse_time(m['time'])
        if dt.date().isoformat() != day:
            continue
        item = dict(id=str(m['id']),group=selected,sender=str(m.get('sender') or '未知'),
                    time=dt.isoformat(),text=redact_media_keys(m.get('text')))
        item['known_sender'] = bool(m.get('sender')) and m.get('sender') != '未知'
        item['sender_id'] = str(m.get('sender_id') or item['sender'])
        if not item['id']:
            raise ValueError('消息缺少稳定 ID')
        if item['id'] in seen:
            if seen[item['id']] != item:
                raise ValueError('同一消息 ID 对应不同内容')
            continue
        seen[item['id']] = item
        out.append(item)
    out.sort(key=lambda m:(m['time'],m['id']))
    return dict(schema_version=1,group=selected,date=day,timezone='Asia/Shanghai',messages=out,
                coverage='本地数据源当日可用消息，非微信实时同步保证')


def _connect(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('分析库不存在；请先在上游完成解密、导出和 build_db21')
    conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    cols = {r['name'] for r in conn.execute('pragma table_info(wx_messages)')}
    if not {'id','chat_raw','sender_full','text','ts_iso'} <= cols:
        conn.close()
        raise ValueError('需要 wxbase.db 的 wx_messages 表；不支持直接读取加密微信库')
    return conn, cols


def db_groups(path):
    conn, _ = _connect(path)
    try:
        return [dict(group=r[0],messages=r[1],first=r[2],last=r[3]) for r in conn.execute(
            'select chat_raw,count(*),min(ts_iso),max(ts_iso) from wx_messages group by chat_raw')]
    finally:
        conn.close()


def from_db(path, group, day):
    date.fromisoformat(day)
    conn, cols = _connect(path)
    try:
        names = [r[0] for r in conn.execute('select distinct chat_raw from wx_messages')]
        selected = resolve_group(names, group)
        start = datetime.combine(date.fromisoformat(day), datetime.min.time(), BEIJING)
        end = start + timedelta(days=1)
        if 'ts' in cols:
            rows = conn.execute('select * from wx_messages where chat_raw=? and ts>=? and ts<? order by ts,id',
                                (selected,int(start.timestamp()),int(end.timestamp()))).fetchall()
        else:
            # ISO strings can include offsets; coarse window, then exact timezone filtering below.
            rows = conn.execute('select * from wx_messages where chat_raw=? and ts_iso>=? and ts_iso<?',
                                (selected,(start-timedelta(days=1)).date().isoformat(),
                                 (end+timedelta(days=1)).date().isoformat())).fetchall()
        messages = [dict(id='db:%s'%r['id'],group=r['chat_raw'],sender=r['sender_full'],
                         sender_id=hashlib.sha256(str(r['sender_wxid'] or r['sender_full']).encode()).hexdigest()[:16] if 'sender_wxid' in cols else r['sender_full'],
                         time=r['ts'] if 'ts' in cols else r['ts_iso'],text=r['text']) for r in rows]
        ev = select_messages(messages,selected,day,groups=names)
        bounds = conn.execute('select min(ts_iso),max(ts_iso) from wx_messages where chat_raw=?',(selected,)).fetchone()
        ev['available_range'] = list(bounds)
        return ev
    finally:
        conn.close()


def from_json(path, group, day):
    obj = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = obj['messages'] if isinstance(obj,dict) else obj
    if not isinstance(rows,list):
        raise ValueError('消息 JSON 必须为列表或 {"messages": [...]}')
    return select_messages(rows,group,day)
