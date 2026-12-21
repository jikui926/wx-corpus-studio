"""Incremental import from an existing plain SQLite mirror. Never opens client files."""
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

import corpus


def home():
    return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'WechatCorpusPlus'


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=8)


def decode(raw):
    if not raw:
        return ''
    if isinstance(raw, str):
        return raw
    if raw.startswith(bytes.fromhex('28b52ffd')):
        import zstandard
        raw = zstandard.ZstdDecompressor().decompress(raw, max_output_size=8388608)
    return raw.decode('utf8', errors='replace')


def parse(rec, names, me):
    sid, ts, seq, user, kind, content, source = rec
    source = decode(source)
    at = re.search(r'<atuserlist>\s*([^<]+)</atuserlist>', source)
    raw = decode(content)
    raw = raw.removeprefix((user or '') + ':\n')
    quote = re.search(r'<refermsg>(.*?)</refermsg>', raw, re.S)
    fields = dict(re.findall(r'<(\w+)>([^<]*)</\w+>', quote[1])) if quote else {}
    kind_id = kind & 65535
    root = str(Path(__file__).resolve().parents[3])
    if root not in sys.path:
        sys.path.insert(0, root)
    import appmsg
    import message
    content = message.decode_message_content(content)
    text = ''
    if kind_id == 49:
        app = appmsg.parse_app_message(content, kind)
        detail = app['summary'].replace('\n', ' ')[:500]
        text = f"[{app['label']}]" + (' ' + detail if detail else '')
    elif kind_id in (10000, 10002):
        user = ''
        text = message.parse_system_message(content, default_event='recall' if kind_id == 10002 else '')['text'][:500].replace('\n', ' ')
    elif kind_id == 1 and not content.startswith('<'):
        text = content[:500].replace('\n', ' ')
        if user and text.startswith((user + ':', user + '：')):
            text = text[len(user)+1:].lstrip(' \t\u2005\u3000')
    return dict(sid=str(sid), ts=ts, sq=seq, sender_wxid=user or '',
                sender_full=names.get(user, ''), text=corpus.redact_media_keys(text),
                is_me=bool(user and user == me), at_users=at[1].strip().split(',') if at else [],
                quote_svrid=fields.get('svrid'), quote_wx=fields.get('chatusr'))


def refresh(db, directory, state, slug):
    if not re.fullmatch(r'[\w.-]+', slug):
        raise ValueError('invalid slug')
    doc = json.loads((db.parent/'exports21'/f'wx_{slug}.json').read_text(encoding='utf-8-sig'))
    chat, = doc['chats']
    me = chat['participants']['me']['wxid']
    selected = json.loads((db.parent/'groups.json').read_text(encoding='utf-8-sig'))
    if not me or chat['kind'] != 'group' or not any(
            g.get('on') and g['slug'].removeprefix('wx_') == slug and
            g['wxid'] == chat['wxid'] for g in selected):
        raise ValueError('scope changed')
    with closing(connect(db)) as base:
        anchors = base.execute("SELECT sid,ts FROM wx_messages WHERE chat_type='group' AND chat_raw=? "
                               "AND sid IS NOT NULL ORDER BY ts DESC LIMIT 3", (slug,)).fetchall()
        if len(anchors) < 3:
            raise ValueError('missing anchors')
        names = dict(base.execute("SELECT wxid,name FROM wx_membership WHERE room=? AND chat_type='group'", (slug,)))
        if me not in names:
            raise ValueError('unverified identity')
        base_ids = {r[0] for r in base.execute("SELECT sid FROM wx_messages WHERE chat_raw=? AND chat_type='group'", (slug,))}
    # Bind only to the account already identified in the export.
    if not directory.parents[1].name.startswith(me + '_') and directory.parents[1].name != me:
        raise ValueError('account mismatch')
    matches = []
    for path in directory.glob('message_*.db'):
        if not re.fullmatch(r'message_\d+\.db', path.name):
            continue
        with closing(connect(path)) as source:
            for table, in source.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                if not re.fullmatch('Msg_[a-fA-F0-9]+', table):
                    continue
                if all(source.execute(f'SELECT 1 FROM {table} WHERE server_id=? AND create_time=?',
                                      pair).fetchone() for pair in anchors):
                    matches.append((path, table))
    if len(matches) != 1:
        raise ValueError('expected one matching room')
    path, table = matches[0]
    state.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(state/'increment.db', timeout=12)) as dest, dest, closing(connect(path)) as src:
        dest.execute("CREATE TABLE IF NOT EXISTS changes(room TEXT, sid TEXT, ts INTEGER, data TEXT, PRIMARY KEY(room,sid))")
        dest.execute("CREATE TABLE IF NOT EXISTS progress(room TEXT PRIMARY KEY, account TEXT, target TEXT, "
                     "checked INTEGER, latest INTEGER, additions INTEGER)")
        dest.execute("BEGIN IMMEDIATE")
        prev = dest.execute("SELECT account,target FROM progress WHERE room=?", (slug,)).fetchone()
        if prev and prev != (me, chat['wxid']):
            raise ValueError('binding changed')
        known = base_ids | {r[0] for r in dest.execute("SELECT sid FROM changes WHERE room=?", (slug,))}
        src.execute("BEGIN")
        if not all(src.execute(f'SELECT 1 FROM {table} WHERE server_id=? AND create_time=?',
                               pair).fetchone() for pair in anchors):
            raise ValueError('source changed')
        # Compare IDs instead of trusting a time cursor. Includes delayed and same-second messages.
        added = latest = 0
        for local_id, sid, ts in src.execute(f"SELECT local_id,server_id,create_time FROM {table}"):
            latest = max(latest, ts)
            if str(sid) in known:
                continue
            if not sid:
                raise ValueError('missing stable ID')
            rec = src.execute(f"SELECT server_id,create_time,sort_seq,user_name,local_type,"
                              f"message_content,source FROM {table} LEFT JOIN Name2Id ON "
                              "Name2Id.rowid=real_sender_id WHERE local_id=?", (local_id,)).fetchone()
            item = parse(rec, names, me)
            dest.execute("INSERT INTO changes VALUES (?,?,?,?)", (slug, str(sid), ts, json.dumps(item)))
            added += 1
        dest.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,unixepoch(),?,?)",
                     (slug, me, chat['wxid'], latest, added))
    return added, latest


def cached(db, slug, expected, earliest, stop):
    root = home()
    profile = root/'source.json'
    if not profile.is_file() or not (root/'increment.db').is_file():
        return [], 0, None
    cfg = json.loads(profile.read_text(encoding='utf8'))
    if Path(cfg['db']).resolve() != db.resolve() or cfg['group'] != slug:
        return [], 0, None
    with closing(connect(root/'increment.db')) as c:
        row = c.execute("SELECT latest,account,target FROM progress WHERE room=?", (slug,)).fetchone()
        if not row or row[2] != expected:
            raise ValueError('增量库与目标群绑定不符')
        return [json.loads(r[0]) for r in c.execute(
            'SELECT data FROM changes WHERE room=? AND ts>=? AND ts<?', (slug, earliest, stop))], row[0], row[1]


def main():
    root = home()
    now = datetime.now(corpus.BEIJING)
    status = dict(checked=now.isoformat(), ok=False)
    try:
        cfg = json.loads((root/'source.json').read_text(encoding='utf8'))
        count, latest = refresh(Path(cfg['db']), Path(cfg['mirror']), root, cfg['group'])
        status.update(ok=True, added=count, latest=datetime.fromtimestamp(latest, corpus.BEIJING).isoformat(),
                      stale=now.timestamp()-latest > 86400)
    except Exception as exc:
        status['error'] = type(exc).__name__
    if root.is_dir():
        tmp = root/f'refresh-{os.getpid()}.tmp'
        tmp.write_text(json.dumps(status), encoding='utf8')
        tmp.replace(root/'status.json')
    print(json.dumps(status))
    return 0 if status['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
