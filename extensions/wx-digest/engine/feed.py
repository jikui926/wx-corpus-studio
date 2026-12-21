"""Read a consistent, per-room view of wxbase plus local wxexport/2.1 snapshots."""
from contextlib import closing
from datetime import datetime
import json
import re

import corpus
import refresh


def exports(folder, slug, kind, expected, owners):
    if not folder.is_dir():
        return []
    # No glob interpolation or fuzzy name matching. Allow dated subdirectories.
    if not re.fullmatch(r"[^/\\\\:*?<>|\"\x00-\x1f]+", slug):
        raise ValueError("非法会话标识")
    name = f"wx_{slug}.json"
    paths = [folder / name]
    paths.extend(p / name for p in folder.iterdir()
                 if p.is_dir() and re.fullmatch(r"\d{4}-?\d{2}-?\d{2}", p.name))
    result = []
    room = expected
    for path in sorted(paths):
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError("导出文件越过目录边界")
        before = path.stat()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("导出文件正在更新，请重试")
        chats = data["chats"]
        if len(chats) != 1 or chats[0].get("kind") != kind:
            raise ValueError("单个文件只允许一个同类型会话")
        chat = chats[0]
        if room and chat.get("wxid") != room:
            raise ValueError("同标识导出对应多个会话")
        room = chat.get("wxid")
        if chat.get("count", len(chat["messages"])) != len(chat["messages"]):
            raise ValueError("导出数量不符")
        roster = chat["participants"]
        account = roster.get("me", {}).get("wxid")
        if account and expected and chat.get("wxid") == expected:
            owners.add(account)
        for m in chat["messages"]:
            p = roster.get(m.get("s"), {})
            q = m.get("q") or {}
            result.append(dict(sid=str(m.get("sid") or ""), ts=int(m["t"]), sq=m.get("sq"),
                sender_wxid=p.get("wxid", ""), sender_full=p.get("name", ""),
                text=m.get("c") or "", is_me=m.get("s") == "me",
                at_users=m.get("at") or [], quote_svrid=q.get("svrid"), quote_wx=q.get("wx")))
    return result


def snapshot(db, folder, groups, direct, day):
    start = int(datetime.combine(day, datetime.min.time(), corpus.BEIJING).timestamp())
    stop = start + 86400
    conn, _ = corpus._connect(db)
    rooms = []
    mapping = db.parent / "groups.json"
    groups_config = json.loads(mapping.read_text(encoding="utf-8-sig")) if mapping.exists() else []
    identities = {g["slug"].removeprefix("wx_"): g.get("wxid") for g in groups_config
                  if isinstance(g, dict) and "slug" in g}
    # Track commitments in a rolling 30-day context, scoped to this room.
    earliest = start - 30 * 86400
    with closing(conn):
        conn.execute("BEGIN")
        for slug, kind in [(s, "group") for s in groups] + [(s, "private") for s in direct]:
            rows = {}
            def add(row, imported):
                sid = str(row.get("sid") or "")
                if not sid or sid == "0":
                    raise ValueError("缺少稳定消息编号，无法安全合并")
                if not isinstance(row.get("at_users"), list):
                    raise ValueError("提及字段格式错误")
                row["sid"] = sid
                row["text"] = corpus.redact_media_keys(row.get("text") or "")
                if sid in rows:
                    prev = rows[sid]
                    if prev["ts"] != row["ts"] or (prev["sender_wxid"] and row["sender_wxid"]
                                                   and prev["sender_wxid"] != row["sender_wxid"]):
                        raise ValueError("消息编号冲突，请核对会话来源")
                    if not imported:
                        raise ValueError("分析库存在重复编号")
                    return
                row["new"] = imported
                rows[sid] = row

            for rec in conn.execute(
                    "SELECT sid,ts,sq,sender_wxid,sender_full,text,is_me,at_users,quote_svrid,quote_wx "
                    "FROM wx_messages WHERE chat_raw=? AND chat_type=? AND ts>=? AND ts<?",
                    (slug, kind, earliest, stop)):
                row = dict(rec)
                row["at_users"] = json.loads(row["at_users"] or "[]")
                add(row, False)
            latest = conn.execute("SELECT max(ts) FROM wx_messages WHERE chat_raw=? AND chat_type=?",
                                  (slug, kind)).fetchone()[0] or 0
            owners = set()
            expected = identities.get(slug) if kind == "group" else None
            if expected:
                delta, watermark, account = refresh.cached(db, slug, expected, earliest, stop)
                latest = max(latest, watermark)
                if account:
                    owners.add(account)
                for row in delta:
                    add(row, True)
            for row in exports(folder, slug, kind, expected, owners):
                latest = max(latest, row["ts"])
                if earliest <= row["ts"] < stop:
                    add(row, True)
            if len(owners) > 1:
                raise ValueError("导出和增量库的本人身份不一致")
            owner = next(iter(owners), None)
            if owner and not conn.execute(
                    "SELECT 1 FROM wx_membership WHERE room=? AND chat_type='group' AND wxid=?",
                    (slug, owner)).fetchone():
                owner = None
            if not latest:
                raise ValueError("会话不存在或类型不匹配，请核对精确标识")
            ordered = sorted(rows.values(), key=lambda r: (r["ts"], int(r["sq"] or 0), r["sid"]))
            rooms.append(dict(slug=slug, kind=kind, latest=latest, history=rows, owner=owner,
                              messages=[r for r in ordered if r["ts"] >= start]))
    return rooms
