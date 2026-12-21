"""Read-only adapters for wxbase.db, chatlog-keeper JSON and standard messages JSON.

Design notes
------------
- wxbase.db is always opened read-only (URI mode=ro + PRAGMA query_only=ON).
- Evidence items are normalized to: id / group / group_label / sender / sender_id /
  time (ISO 8601, Asia/Shanghai) / text / known_sender.
- Message ids are stable per source: ``db:sid:<sid>`` for wxbase.db when the server id is
  present and unique (falls back to ``db:<rowid>``), ``ck:<index>`` for chatlog-keeper
  exports, ``js:<id>`` for standard JSON. Every db message also carries ``rowid`` so the
  poster bridge can map ids back to group-digest's ``db:<rowid>``.
- Media decryption material embedded in message text is redacted before export.
  (redact_media_keys is adapted from extensions/group-digest/engine/corpus.py, MIT.)
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))
GROUP_FILTER = "(chat_type IS NULL OR chat_type='group')"
PRIVATE_FILTER = "chat_type='private'"


def redact_media_keys(text):
    """Strip embedded media keys / tokens before a message leaves the evidence layer."""
    text = re.sub(
        r'(?i)(\b(?:\w*aeskey|encryptkey|authkey)\s*=\s*)(["\x27])[^"\x27]*\2',
        r'\1"[REDACTED]"', str(text or ''))
    text = re.sub(
        r'(?is)(<(?:\w*aeskey|encryptkey|authkey)[^>]*>).*?(</(?:\w*aeskey|encryptkey|authkey)>)',
        r'\1[REDACTED]\2', text)
    return re.sub(
        r'(?i)((?:[?&]|&amp;)(?:sign|signature|token|access_token|authkey|filekey|aeskey|key|ticket)=)[^&\s<>"\x27]*',
        r'\1[REDACTED]', text)


def parse_time(value):
    """Parse unix seconds / unix ms / ISO string into Beijing time."""
    # wxsummary accepts chatlog-keeper epoch seconds encoded as JSON strings.
    if isinstance(value, str) and re.fullmatch(r'\d{10}(?:\.\d+)?|\d{13}', value.strip()):
        value = float(value)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, BEIJING)
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return dt.replace(tzinfo=BEIJING) if dt.tzinfo is None else dt.astimezone(BEIJING)


def parse_day(value):
    """Validate a YYYY-MM-DD string."""
    try:
        d = date.fromisoformat(str(value))
    except ValueError:
        raise ValueError('日期必须为 YYYY-MM-DD')
    if d.isoformat() != str(value):
        raise ValueError('日期必须为 YYYY-MM-DD')
    return d


def _norm_name(s):
    return re.sub(r'[^\w\u4e00-\u9fff]', '', str(s or '')).replace('_', '').casefold()


def resolve_name(names, query):
    """Resolve a group query against candidate names (exact, normalized exact, unique substring)."""
    names = sorted(set(names))
    if query in names:
        return query
    q = _norm_name(query)
    exact = [n for n in names if _norm_name(n) == q]
    matches = exact or [n for n in names if q and q in _norm_name(n)]
    if len(matches) != 1:
        raise ValueError('群名不存在或不唯一，请先用 list-groups 查询后传入完整名称')
    return matches[0]


def _resolve_group(names, labels, query):
    """Resolve against slugs first, then against human-readable labels."""
    try:
        return resolve_name(names, query)
    except ValueError:
        pass
    by_label = {}
    for slug in names:
        by_label.setdefault(labels.get(slug, slug), []).append(slug)
    label = resolve_name(list(by_label), query)
    candidates = by_label[label]
    if len(candidates) != 1:
        raise ValueError('群名对应多个会话，请传入完整 slug')
    return candidates[0]


def _connect(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('分析库不存在：%s（请先完成解密、导出和 build_db21，或改用 --messages）' % path)
    conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    cols = {r['name'] for r in conn.execute('pragma table_info(wx_messages)')}
    if not {'id', 'chat_raw', 'sender_full', 'text', 'ts_iso'} <= cols:
        conn.close()
        raise ValueError('需要 wxbase.db 的 wx_messages 表；不支持直接读取加密微信库')
    return conn, cols


def _labels_from_conn(conn):
    labels = {}
    tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    if 'wx_membership' in tables:
        for r in conn.execute("select room, display, chat_type from wx_membership group by room"):
            d = r['display'] or r['room']
            labels[r['room']] = ('私聊·' + d) if r['chat_type'] == 'private' else d
    return labels


def db_groups(path, include_direct=False):
    """List conversations available in wxbase.db with message counts and range."""
    conn, _ = _connect(path)
    try:
        labels = _labels_from_conn(conn)
        where = '' if include_direct else 'where ' + GROUP_FILTER
        rows = conn.execute(
            "select chat_raw, chat_type, count(*) as n, min(ts_iso) as first, max(ts_iso) as last "
            "from wx_messages %s group by chat_raw order by n desc" % where).fetchall()
        return [dict(group=r['chat_raw'], label=labels.get(r['chat_raw'], r['chat_raw']),
                     chat_type=r['chat_type'] or 'group', messages=r['n'],
                     first=r['first'], last=r['last']) for r in rows]
    finally:
        conn.close()


def _iso_from_ts(ts):
    return datetime.fromtimestamp(int(ts), BEIJING).isoformat()


def _stable_ids(rows, cols):
    """Prefer server ids (stable across rebuilds); fall back to rowid when missing/duplicated."""
    sid_counts = {}
    if 'sid' in cols:
        for r in rows:
            s = str(r['sid'] or '').strip()
            if s:
                sid_counts[s] = sid_counts.get(s, 0) + 1
    ids = []
    for r in rows:
        s = str(r['sid'] or '').strip() if 'sid' in cols else ''
        ids.append('db:sid:%s' % s if s and sid_counts.get(s) == 1 else 'db:%s' % r['id'])
    return ids


def from_db(path, group, start_day, end_day=None, include_direct=False):
    """Read one conversation between two Beijing dates (both inclusive) from wxbase.db."""
    start = parse_day(start_day)
    end = parse_day(end_day or start_day)
    if end < start:
        raise ValueError('结束日期不能早于开始日期')

    conn, cols = _connect(path)
    try:
        labels = _labels_from_conn(conn)
        where = '' if include_direct else 'where ' + GROUP_FILTER
        rows = conn.execute("select distinct chat_raw from wx_messages %s" % where).fetchall()
        names = [r[0] for r in rows]
        try:
            slug = _resolve_group(names, labels, group)
        except ValueError:
            if not include_direct:
                all_names = [r[0] for r in conn.execute(
                    "select distinct chat_raw from wx_messages").fetchall()]
                try:
                    _resolve_group(all_names, labels, group)
                except ValueError:
                    raise
                raise ValueError('该会话是私聊，需要加 --include-direct 才会包含')
            raise

        start_dt = datetime.combine(start, datetime.min.time(), BEIJING)
        end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), BEIJING)
        scope = '' if include_direct else ' AND ' + GROUP_FILTER
        if 'ts' in cols:
            rows = conn.execute(
                "select * from wx_messages where chat_raw=? and ts>=? and ts<?" + scope + " order by ts, id",
                (slug, int(start_dt.timestamp()), int(end_dt.timestamp()))).fetchall()
        else:
            rows = conn.execute(
                "select * from wx_messages where chat_raw=? and ts_iso>=? and ts_iso<?" + scope,
                (slug, (start - timedelta(days=1)).isoformat(), (end + timedelta(days=2)).isoformat())).fetchall()

        ctype = None
        messages = []
        ids = _stable_ids(rows, cols)
        for idx, r in enumerate(rows):
            if 'ts' in cols and r['ts'] is not None:
                ts = int(r['ts'])
                dt = datetime.fromtimestamp(ts, BEIJING)
            else:
                dt = parse_time(r['ts_iso'])
                ts = int(dt.timestamp())
            if not (start_dt <= dt < end_dt):
                continue
            if 'chat_type' in cols and r['chat_type']:
                ctype = r['chat_type']
            text = redact_media_keys(r['text'])
            sender = r['sender_full'] or '未知'
            wxid = (r['sender_wxid'] if 'sender_wxid' in cols else '') or sender
            messages.append(dict(
                id=ids[idx], rowid=r['id'], group=slug, group_label=labels.get(slug, slug),
                sender=sender, sender_id=hashlib.sha256(str(wxid).encode()).hexdigest()[:16],
                known_sender=bool(r['sender_full']), ts=ts,
                time=dt.isoformat(), text=text))

        messages.sort(key=lambda m: (m['ts'], _id_num(m['id'])))
        bounds = conn.execute(
            "select min(ts_iso) as a, max(ts_iso) as b from wx_messages where chat_raw=?" + scope, (slug,)).fetchone()
        label = start.isoformat() if start == end else '%s ~ %s' % (start.isoformat(), end.isoformat())
        return dict(
            schema_version=1, source='wxbase.db', group=slug, group_label=labels.get(slug, slug),
            chat_type=ctype or 'group', date=label, start=start.isoformat(), end=end.isoformat(),
            timezone='Asia/Shanghai', messages=_strip_ts(messages),
            coverage='本地数据源可用消息，非微信实时同步保证',
            available_range=[bounds['a'], bounds['b']] if bounds else None)
    finally:
        conn.close()


def _id_num(mid):
    tail = str(mid).split(':')[-1]
    return int(tail) if tail.isdigit() else 0


def _strip_ts(messages):
    """Keep the public evidence shape free of the internal sort key."""
    return [{k: v for k, v in m.items() if k != 'ts'} for m in messages]


def _is_chatlog_records(records):
    return bool(records) and isinstance(records[0], dict) and 'chat_room' in records[0] and 'ts' in records[0]


def is_chatlog_json(path):
    """True when the JSON file is a chatlog-keeper export (not supported by --poster)."""
    try:
        rows = _load_json_rows(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    return _is_chatlog_records(rows)


def _load_json_rows(path):
    obj = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = obj.get('messages') if isinstance(obj, dict) else obj
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError('消息 JSON 必须为列表或 {"messages": [...]}')
    return rows


def json_groups(path, include_direct=False):
    """List conversations available in a chatlog-keeper or standard messages JSON."""
    return _json_groups(_load_json_rows(path), include_direct)


def _json_groups(rows, include_direct):
    if _is_chatlog_records(rows):
        agg = {}
        for rec in rows:
            is_group = bool(rec.get('is_group_chat', False) or rec.get('conversation_type') == 'group')
            if not is_group and not include_direct:
                continue
            key = rec.get('conversation_id') or rec.get('chat_room') or ''
            if not key:
                continue
            item = agg.setdefault(key, dict(group=key, label=rec.get('chat_room') or key,
                                            chat_type='group' if is_group else 'private',
                                            messages=0, first=None, last=None))
            dt = parse_time(rec.get('ts', 0))
            item['messages'] += 1
            iso = dt.isoformat()
            item['first'] = min(item['first'], iso) if item['first'] else iso
            item['last'] = max(item['last'], iso) if item['last'] else iso
        return sorted(agg.values(), key=lambda x: -x['messages'])

    agg = {}
    for m in rows:
        for k in ('id', 'group', 'sender', 'time', 'text'):
            if k not in m:
                raise ValueError('标准消息 JSON 缺少字段：%s' % k)
        if not include_direct and m.get('chat_type') == 'private':
            continue
        key = m['group']
        item = agg.setdefault(key, dict(group=key, label=m.get('group_label') or key,
                                        chat_type=m.get('chat_type') or 'group',
                                        messages=0, first=None, last=None))
        iso = parse_time(m['time']).isoformat()
        item['messages'] += 1
        item['first'] = min(item['first'], iso) if item['first'] else iso
        item['last'] = max(item['last'], iso) if item['last'] else iso
    return sorted(agg.values(), key=lambda x: -x['messages'])


def from_json(path, group, start_day, end_day=None, include_direct=False):
    """Read one conversation between two Beijing dates from chatlog-keeper or standard JSON."""
    rows = _load_json_rows(path)
    groups = _json_groups(rows, include_direct)
    def resolve(items):
        return _resolve_group([g['group'] for g in items], {g['group']: g['label'] for g in items}, group)
    try:
        slug = resolve(groups)
    except ValueError:
        if include_direct:
            raise
        resolve(_json_groups(rows, True))
        raise ValueError('该会话是私聊，需要加 --include-direct 才会包含')
    item = next(g for g in groups if g['group'] == slug)
    return _json_evidence(item, enumerate(rows), _is_chatlog_records(rows),
                          parse_day(start_day), parse_day(end_day or start_day), include_direct)


def json_batch(path, start, end, include_direct, select):
    """Read once, retaining original file offsets for chatlog-keeper citations."""
    rows = _load_json_rows(path)
    groups = _json_groups(rows, include_direct)
    items = {g['group']: g for g in groups}
    buckets = {slug: [] for slug in select(groups)}
    keeper = _is_chatlog_records(rows)
    for idx, row in enumerate(rows):
        slug = (row.get('conversation_id') or row.get('chat_room')) if keeper else row['group']
        if slug in buckets:
            buckets[slug].append((idx, row))
    results = []
    for slug, bucket in buckets.items():
        ev = _json_evidence(items[slug], bucket, keeper, start, end, include_direct)
        if ev['messages']:
            results.append(ev)
    return results


def _json_evidence(item, indexed, keeper, start, end, include_direct):
    if end < start:
        raise ValueError('结束日期不能早于开始日期')
    start_dt = datetime.combine(start, datetime.min.time(), BEIJING)
    end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), BEIJING)
    label = start.isoformat() if start == end else '%s ~ %s' % (start.isoformat(), end.isoformat())
    slug, ctype, display = item['group'], item['chat_type'], item['label']
    if keeper:
        messages = []
        for idx, rec in indexed:
            key = rec.get('conversation_id') or rec.get('chat_room') or ''
            if key != slug:
                continue
            is_group = bool(rec.get('is_group_chat', False) or rec.get('conversation_type') == 'group')
            if not is_group and not include_direct:
                continue
            dt = parse_time(rec.get('ts', 0))
            if not (start_dt <= dt < end_dt):
                continue
            sender = rec.get('sender') or '未知'
            wxid = rec.get('sender_wxid') or sender
            messages.append(dict(
                id='ck:%d' % idx, group=slug, group_label=display,
                sender=sender, sender_id=hashlib.sha256(str(wxid).encode()).hexdigest()[:16],
                known_sender=bool(rec.get('sender')), ts=int(dt.timestamp()),
                time=dt.isoformat(), text=redact_media_keys(rec.get('content', ''))))
        messages.sort(key=lambda m: (m['ts'], _id_num(m['id'])))
        return dict(
            schema_version=1, source='chatlog-keeper', group=slug, group_label=display,
            chat_type=ctype, date=label, start=start.isoformat(), end=end.isoformat(),
            timezone='Asia/Shanghai', messages=_strip_ts(messages),
            coverage='导出 JSON 内的可用消息，非微信实时同步保证', available_range=None)

    messages = []
    for _, m in indexed:
        if m['group'] != slug:
            continue
        if m.get('chat_type') == 'private' and not include_direct:
            continue
        dt = parse_time(m['time'])
        if not (start_dt <= dt < end_dt):
            continue
        sender = str(m.get('sender') or '未知')
        sender_id = str(m.get('sender_id') or sender)
        messages.append(dict(
            id='js:%s' % m['id'], group=slug, group_label=m.get('group_label') or display,
            sender=sender, sender_id=hashlib.sha256(sender_id.encode()).hexdigest()[:16],
            known_sender=bool(m.get('sender')), ts=int(dt.timestamp()),
            time=dt.isoformat(), text=redact_media_keys(m.get('text', ''))))
    messages.sort(key=lambda m: (m['ts'], _id_num(m['id'])))
    return dict(
        schema_version=1, source='messages.json', group=slug, group_label=display,
        chat_type=ctype, date=label, start=start.isoformat(), end=end.isoformat(),
        timezone='Asia/Shanghai', messages=_strip_ts(messages),
        coverage='消息 JSON 内的可用消息，非微信实时同步保证', available_range=None)
