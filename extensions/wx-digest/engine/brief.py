"""Local dual reports. Only a sanitized single-room view reaches the public renderer."""
import argparse
from collections import defaultdict
import subprocess
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import time

import cli
import corpus
import feed
import summarize


def clean(text):
    return " ".join(str(text or "").split())


def public_view(room, day, title):
    people, items = {}, []
    for i, row in enumerate(room["messages"], 1):
        who = row["sender_wxid"] or row["sender_full"]
        alias = people.setdefault(who, f"成员{len(people)+1}") if who else "未知"
        text = clean(row["text"])
        if re.search(r"别外传|勿外传|不外传|不要转发|保密|仅限内部|密码|验证码|secret|token|密钥", text, re.I):
            text = "【敏感内容已省略】"
        text = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+|@\S+|wxid_\w+|(?:\d[ -]?){7,}", "【已隐去】", text, flags=re.I)
        text = re.sub(r"[<>\[\]\x60*_#|]", "", text)
        items.append(dict(id=f"js:{i}", group=title, group_label=title,
                          sender=alias, sender_id=alias, known_sender=bool(who),
                          time=datetime.fromtimestamp(row["ts"], corpus.BEIJING).isoformat(),
                          text=text))
    return dict(source="messages.json", group=title, group_label=title, messages=items,
                date=day, chat_type="group", coverage="本地快照", available_range=None)


def group_report(ev, output, theme, by):
    result = summarize.extractive_group(ev)
    lines = [f"# {ev['group_label']}日报 · {ev['date']}", "", "仅供本群审核，以下为快照摘录，未确认全天同步。",
             "", result["summary"], "", "## 讨论摘录"]
    for point in result["points"]:
        lines.append("- " + point["text"])
    if not result["points"]:
        lines.append("没有足够的可读正文。")
    output.mkdir(parents=True)
    (output / "group.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    if theme:
        import poster
        with tempfile.TemporaryDirectory() as tmp:
            sign = poster.make_signoff(ev, ev["date"], compiled_by=by, source_label=ev["group_label"]+" · 本地快照")
            rendered = poster.render_poster(ev, result, ev["date"], "messages", Path(tmp)/"unused.json",
                                             tmp, theme=theme, signoff=sign)
            shutil.copyfile(rendered["png"], output / "group.png")


def private_report(rooms, day, mine, decisions=None):
    lines = [f"# 个人日报 · {day}", "", "仅本人查看。回看前 30 天及当天，按原消息编号追踪，本地规则筛选，不能确认完整同步或任务完成情况。"]
    sections = defaultdict(list)
    decisions = decisions or {}
    for room in rooms:
        rows = room["history"]
        me = mine | {r["sender_wxid"] for r in rows.values() if r["is_me"] and r["sender_wxid"]}
        owner = room.get("owner")
        if owner and me and owner not in me:
            raise ValueError("本人身份有冲突，请核对账号")
        if owner:
            me.add(owner)
        label = room["slug"]
        lines.append(f"- {label} · {len(room['messages'])} 条" +
                     (" · 已匹配本人身份" if me else " · 未确认本人身份，仅列候选"))
        tasks = {}
        ordered = sorted(rows.values(), key=lambda m: (m["ts"], int(m["sq"] or 0), m["sid"]))
        for row in ordered:
            when = datetime.fromtimestamp(row["ts"], corpus.BEIJING)
            today = when.date() == day
            text = clean(row["text"])
            if not text:
                continue
            ref = str(row["quote_svrid"] or "")
            original = rows.get(ref, {})
            own = bool(row["is_me"] or row["sender_wxid"] in me)
            addressed = bool(me.intersection(row["at_users"]) or row["quote_wx"] in me
                             or original.get("is_me") or original.get("sender_wxid") in me
                             or room["kind"] == "private")
            question = re.search(r"[?？]|请问|麻烦|能否|帮我|请你|请发|可否|需要你|请确认|请提供|请安排|能不能", text)
            if re.search(r"@所有人|@全体成员|请大家|所有同学", text):
                addressed = False
            promise = re.search(r"(?:我来|我负责|我(?:会|稍后|明天|今天|晚上|一会|待会|下午|马上|等下).{0,20}(?:发|给|做|整理|联系|回复|交|处理|确认|安排|跟进|检查|测试|提交))", text)
            done = re.search(r"已经发|已完成|已发|已处理|搞定|不用了|取消", text)
            if re.search(r"不负责|不承诺|不一定|没法|无法|做不到|我来不了|我来问", text):
                promise = False
            stamp = when.strftime("%m-%d %H:%M")
            evidence = f"{label} · {stamp} · {clean(row['sender_full']) or '未知'} · {text[:160]}（来源 {row['sid']}）"
            due = re.search(r"(?:明天|后天|今晚|今天|本周|下周|周[一二三四五六日]|\d{1,2}月\d{1,2}日)(?:上午|下午|晚上)?(?:\d{1,2}点)?", text)
            timing = f"时间线索 {due.group()} · " if due else "期限待核 · "
            if re.search(r"未完成|没完成|还没|尚未|未处理|能否取消|取消吗", text) or question:
                done = False
            if own and promise and ref in tasks and not question and not done:
                tasks.pop(ref)
            if done and ref in tasks and (own or row["sender_wxid"] and
                                          row["sender_wxid"] == original.get("sender_wxid")):
                previous = tasks.pop(ref)
                if today:
                    sections["有完成或撤销回复，待复核"].append(previous + " → " + evidence)
            elif own and ref in tasks and not original.get("is_me") and not promise and not question and not re.search(r"还没|未完成|未处理|尚未", text):
                previous = tasks.pop(ref)
                if today:
                    sections["已回复，结果待核"].append(previous + " → " + evidence)
            elif own and promise and not done and not question:
                tasks[row["sid"]] = "本人承诺 · " + timing + evidence
            elif not own and addressed and question and not done:
                tasks[row["sid"]] = "定向请求 · " + timing + evidence
            elif not today:
                continue
            elif not own and addressed:
                sections["提及、引用与私聊"].append(evidence)
            elif question:
                sections["需求与提问线索，不代表本人任务"].append(evidence)
            elif re.search(r"方案|决定|确定|结论|通知|截止|定于", text):
                sections["决定和通知线索"].append(evidence)
            if not today:
                continue
            if re.search(r"建议|可以考虑|不妨|要不|推荐", text) and not question:
                sections["建议与推荐，非决定"].append(evidence)
            if re.search(r"报价|预算|采购|合作|付费|供应商", text):
                sections["商业机会线索"].append(evidence)
            if re.search(r"教程|选题|怎么做|如何|痛点", text):
                sections["选题线索"].append(evidence)
            if re.search(r"https?://", text):
                sections["资料线索"].append(evidence)
        for sid, detail in tasks.items():
            decision = decisions.get(label, {}).get(sid, "pending")
            title = {"pending": "本人待办候选，逐项确认", "open": "已确认待办",
                     "done": "人工确认完成", "cancel": "已取消或排除"}[decision]
            sections[title].append(detail)
    for title in ["已确认待办", "本人待办候选，逐项确认", "已回复，结果待核", "人工确认完成", "已取消或排除", "有完成或撤销回复，待复核", "提及、引用与私聊",
                  "决定和通知线索", "建议与推荐，非决定", "需求与提问线索，不代表本人任务", "商业机会线索", "选题线索", "资料线索"]:
        entries = sections[title]
        lines.extend(["", f"## {title}（{len(entries)}）"])
        lines.extend("- " + item.replace("<", "＜").replace("![", "！［") for item in entries)
    return "\n".join(lines) + "\n"


def run(args, previous=None):
    day = corpus.parse_day(args.date) if args.date else datetime.now(corpus.BEIJING).date()
    _, db = cli._source_kind(args)
    folder = Path(args.exports) if args.exports else db.parent / "exports21"
    if args.exports and not folder.is_dir():
        raise ValueError("指定的导出目录不存在")
    rooms = feed.snapshot(db, folder, args.group, args.direct, day)
    missing = [i for i, r in enumerate(rooms, 1) if not r["messages"]]
    if args.mode == "personal" and missing and all(
            rooms[i-1]["history"] and rooms[i-1]["latest"] >=
            datetime.combine(day, datetime.min.time(), corpus.BEIJING).timestamp() for i in missing):
        missing = []
    if missing:
        print(f"请求日期 {day} 无匹配的会话序号 {missing}，本批未生成。", file=sys.stderr)
        for i in missing:
            print("最后可见时间", datetime.fromtimestamp(rooms[i-1]["latest"], corpus.BEIJING), file=sys.stderr)
        return 3, previous
    mine = set()
    decisions = {}
    if args.mode != "group":
        state = Path(args.decisions) if args.decisions else db.parent/"tasks.local.json"
        if state.exists() or args.decisions:
            decisions = json.loads(state.read_text(encoding="utf-8-sig"))
        identity = Path(args.identity) if args.identity else db.parent / "identities.json"
        if identity.exists() or args.identity:
            values = json.loads(identity.read_text(encoding="utf-8-sig"))["me"]
            if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() for x in values):
                raise ValueError("本人身份配置格式错误")
            mine = set(values)
    signature = hashlib.sha256(json.dumps([str(day), sorted(mine), rooms, decisions], sort_keys=True).encode()).digest()
    if previous == signature:
        return 0, previous
    root = Path(args.out).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        batch = Path(temp) / "batch"
        batch.mkdir()
        if args.mode != "personal":
            for n, room in enumerate(rooms, 1):
                if room["kind"] == "group":
                    title = args.title or "本群"
                    group_report(public_view(room, str(day), title), batch/"groups"/f"group-{n:02d}",
                                 args.theme, args.compiled_by)
        if args.mode != "group":
            (batch/"private").mkdir()
            (batch/"private"/"personal.md").write_text(private_report(rooms, day, mine, decisions), encoding="utf8")
        target = root / f"{day}-{args.mode}-{datetime.now():%H%M%S%f}"
        batch.rename(target)
    print(target, flush=True)
    print("快照记录", sum(len(r["messages"]) for r in rooms), "其中来自增量来源",
          sum(m["new"] for r in rooms for m in r["messages"]), flush=True)
    return 0, signature


def main():
    cli._utf8_stdio()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["group", "personal", "both"])
    p.add_argument("--group", action="append", default=[], help="精确群标识，可重复")
    p.add_argument("--direct", action="append", default=[], help="仅个人报使用的私聊标识，可重复")
    p.add_argument("--date")
    p.add_argument("--db")
    p.set_defaults(messages=None)
    p.add_argument("--exports")
    p.add_argument("--identity")
    p.add_argument("--decisions", help="本地人工确认状态 JSON，仅个人报")
    p.add_argument("--out", required=True)
    p.add_argument("--theme", choices=["01", "02", "03", "04", "auto"])
    p.add_argument("--title", help="单群可公开标题")
    p.add_argument("--compiled-by", default="群聊整理")
    p.add_argument("--watch", type=int, help="前台每隔 N 秒重读，数据不变不重复出报")
    a = p.parse_args()
    if a.title and (len(a.group) != 1 or not re.fullmatch(r"[\w ·-]{1,32}", a.title)):
        p.error("标题仅限单群，最长 32 字")
    if a.theme and cli.poster_mod is None:
        p.error("请使用含海报组件的完整版")
    if a.mode == "group" and (a.direct or a.identity or a.decisions):
        p.error("群报拒绝私聊和身份参数")
    if a.mode == "personal" and a.theme:
        p.error("海报仅适用于群报")
    if not a.group and (a.mode != "personal" or not a.direct):
        p.error("请指定会话")
    if len(set(a.group+a.direct)) != len(a.group+a.direct):
        p.error("会话重复或会话类型冲突")
    if a.watch is not None and a.watch < 10:
        p.error("检查间隔至少 10 秒")
    previous = None
    while True:
        try:
            code, previous = run(a, previous)
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, ImportError, RuntimeError, subprocess.TimeoutExpired, AttributeError, OverflowError) as e:
            print("生成失败", type(e).__name__, str(e)[:160] if type(e) is ValueError else "请检查输入、依赖或文件状态", file=sys.stderr)
            code = 2
        if not a.watch:
            return code
        time.sleep(a.watch)


if __name__ == "__main__":
    sys.exit(main())
