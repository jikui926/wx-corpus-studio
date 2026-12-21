"""Exercise the actual standalone ZIP without site packages or live data."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CLI = "extensions/wx-digest/engine/cli.py"
BRIEF = "extensions/wx-digest/engine/brief.py"
BUILD = "wxlocal/build_db21.py"


class Standalone(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        archive = self.root / "skill.zip"
        self.call(ROOT / "scripts/package_corpus.py", "--out", archive)
        with ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            z.extractall(self.root)
        self.root /= "wechat-corpus-toolkit-plus"
        self.db = self.root / "wxlocal/wxbase.db"
        self.exports = self.root / "wxlocal/exports21"
        self.exports.mkdir()

    def call(self, *args, fail=False):
        p = subprocess.run([sys.executable, "-B", "-S", "-X", "utf8", *args],
                           cwd=self.root, capture_output=True, encoding="utf8", timeout=20)
        self.assertEqual(p.returncode != 0, fail, p.stderr + p.stdout)
        return p.stdout

    def seed(self):
        rows = json.loads((self.root / "extensions/wx-digest/data/messages_sample.json")
                          .read_text(encoding="utf8"))["messages"][:3]
        self.rows = rows
        (self.root / "input.json").write_text(json.dumps(rows), encoding="utf8")
        people = {r["sender"]: dict(name=r["sender"], wxid="id" + str(i))
                  for i, r in enumerate(rows)}
        messages = [dict(t=int(datetime.fromisoformat(r["time"]).timestamp()),
                         s=r["sender"], sid=r["id"], sq=i, c=r["text"], ty="text")
                    for i, r in enumerate(rows)]
        for name, data in {
            "cards": {}, "membership": {"demo": dict(display=rows[0]["group"],
                kind="group", members=list(people.values()))},
            "wx_demo": dict(chats=[dict(kind="group", participants=people, messages=messages)])
        }.items():
            (self.exports / (name + ".json")).write_text(json.dumps(data), encoding="utf8")
        self.call(BUILD)

    def daily(self, mode, *more, fail=False):
        out = self.root / "reports"
        self.call(BRIEF, mode, "--date", "2026-12-19", "--group", "demo",
                  "--out", out, *more, fail=fail)
        if not fail:
            return sorted(out.glob(f"*-{mode}-*"))[-1]

    def test_personal_and_isolation(self):
        self.seed()
        with closing(sqlite3.connect(self.db)) as db:
            for name, kind, text, mine, at, quote, sid in [
                ("demo", "group", "请你明天确认报价？", 0, '["owner"]', None, "4"),
                ("demo", "group", "我来整理选题", 1, None, None, "5"),
                ("demo", "group", "已经发过了", 1, None, "5", "6"),
                ("demo", "group", "保密 CANARY_PHONE 13900000000", 0, None, None, "7"),
                ("other", "group", "如何做 OTHER_ONLY_CANARY？", 0, None, None, "8"),
                ("direct", "private", "请问 DM_ONLY_CANARY？", 0, None, None, "9")]:
                db.execute("INSERT INTO wx_messages(chat_raw,chat_type,text,ts,is_me,sender_wxid,"
                           "sender_full,at_users,quote_svrid,sid) VALUES(?,?,?,1797638400+?,?,?,?,?,?,?)",
                           (name, kind, text, int(sid), mine, "owner" if mine else "other",
                            "NAME_CANARY", at, quote, sid))
            db.commit()
        g = self.daily("group")
        p = self.daily("personal", "--direct", "direct")
        b = self.daily("both", "--direct", "direct", "--group", "other")
        self.assertFalse((g/"private").exists())
        self.assertFalse((p/"groups").exists())
        group = (g/"groups/group-01/group.md").read_text(encoding="utf8")
        self.assertNotIn("CANARY", group)
        self.assertEqual(group, (b/"groups/group-01/group.md").read_text(encoding="utf8"))
        personal = (p/"private/personal.md").read_text(encoding="utf8")
        for key in ["DM_ONLY_CANARY", "定向请求", "时间线索 明天", "有完成或撤销回复，待复核（1）"]:
            self.assertIn(key, personal)
        self.assertNotIn("OTHER_ONLY_CANARY", personal)
        self.daily("group", "--direct", "direct", fail=True)
        self.daily("group", "--group", "direct", fail=True)

    def test_cross_day_identity_and_closure(self):
        self.seed()
        exports = self.exports/"wx_demo.json"
        data = json.loads(exports.read_text(encoding="utf8"))
        chat = data["chats"][0]
        chat["wxid"] = "group-demo"
        chat["participants"]["me"] = dict(wxid="owner")
        exports.write_text(json.dumps(data), encoding="utf8")
        (self.db.parent/"groups.json").write_text(json.dumps([dict(slug="demo", wxid="group-demo")]))
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("INSERT INTO wx_membership(room,chat_type,wxid) VALUES('demo','group','owner')")
            for sid, ts, text, who, ref, at in [
                ("a", 1797552001, "请你明天发报价？", "peer", None, '["owner"]'),
                ("b", 1797552002, "我明天整理资料", "owner", None, None),
                ("c", 1797638403, "已经发了", "peer", "b", None),
                ("d", 1797638404, "请大家报名？", "peer", None, '["owner"]'),
                ("e", 1797638405, "已完成", "owner", "a", None),
                ("f", 1797638406, "还没完成", "owner", "b", None)]:
                db.execute("INSERT INTO wx_messages(chat_raw,chat_type,sid,ts,text,sender_wxid,"
                           "quote_svrid,at_users) VALUES('demo','group',?,?,?,?,?,?)",
                           (sid, ts, text, who, ref, at))
            db.commit()
        report = (self.daily("personal")/"private/personal.md").read_text(encoding="utf8")
        self.assertIn("已匹配本人身份", report)
        self.assertIn("本人待办候选，逐项确认（1）", report)
        self.assertIn("有完成或撤销回复，待复核（1）", report)
        self.assertIn("本人承诺", report)
        self.assertIn("来源 e", report)
        (self.db.parent/"tasks.local.json").write_text('{"demo":{"b":"done"}}')
        follow = (self.daily("personal")/"private/personal.md").read_text(encoding="utf8")
        self.assertIn("人工确认完成（1）", follow)
        self.assertIn("本人待办候选，逐项确认（0）", follow)
        (self.db.parent/"identities.json").write_text('{"me":["other"]}')
        self.daily("personal", fail=True)

    def test_export_overlay(self):
        self.seed()
        old = self.daily("personal")
        text = (old/"private/personal.md").read_text(encoding="utf8")
        self.assertIn("未确认本人身份", text)
        data = json.loads((self.exports/"wx_demo.json").read_text(encoding="utf8"))
        folder = self.exports/"2026-12-19"
        folder.mkdir()
        latest = folder/"wx_demo.json"
        data["chats"][0]["messages"].append(dict(sid="add", s="me", t=1797638400, c="我明天整理方案"))
        latest.write_text(json.dumps(data), encoding="utf8")
        for _ in range(2):
            report = (self.daily("both")/"private/personal.md").read_text(encoding="utf8")
            self.assertIn("4 条", report)
            self.assertEqual(report.count("本人承诺"), 1)
        latest.write_text("{", encoding="utf8")
        self.daily("both", fail=True)
        self.assertEqual(json.loads(self.call(CLI, "list-groups"))[0]["messages"], 3)

    def test_core_without_poster(self):
        archive = self.root/"core.zip"
        self.call(ROOT/"scripts/package_corpus.py", "--core", "--out", archive)
        with ZipFile(archive) as z:
            self.assertFalse(any(n.endswith("poster.py") for n in z.namelist()))
            z.extractall(self.root/"core")
        self.seed()
        self.call(self.root/"core"/self.root.name/BRIEF, "both", "--db", self.db,
                  "--date", "2026-12-19", "--group", "demo", "--out", self.root/"reports")

    def test_sources_and_analysis(self):
        self.seed()
        self.assertIn("--poster", self.call(CLI, "date", "--help"))
        self.assertEqual(json.loads(self.call(CLI, "list-groups"))[0]["messages"], 3)
        for option, source, prefix in [("--messages", "input.json", "js:"),
                                       ("--db", self.db, "db:sid:")]:
            self.call(CLI, "date", "2026-12-19", option, source, "--out", "test.md")
            md = (self.root / "test.md").read_text(encoding="utf8")
            self.assertIn("3 条消息", md)
            for r in self.rows:
                self.assertIn(prefix + r["id"], md)
                self.assertIn(r["text"], md)
        self.assertIn("消息 3", self.call("wxlocal/analyze/group_dossier.py", "--group", "demo"))
        before = self.db.read_bytes()
        self.call("wxlocal/analyze/build_graph.py", "--help")
        self.assertEqual(before, self.db.read_bytes())
        self.call("wxlocal/analyze/build_graph.py")
        self.assertIn(self.rows[0]["sender"], self.call("wxlocal/analyze/person_dossier.py",
                                                       self.rows[0]["sender"]))
        self.call("wxlocal/analyze/dm_profile.py", "--list")

    def test_private_scope(self):
        self.seed()
        data = json.loads((self.exports / "wx_demo.json").read_text(encoding="utf8"))
        data["chats"][0]["kind"] = "private"
        (self.exports / "wx_dm.json").write_text(json.dumps(data), encoding="utf8")
        self.call(BUILD, "--rebuild")
        self.assertEqual(len(json.loads(self.call(CLI, "list-groups"))), 1)
        self.assertEqual(len(json.loads(self.call(CLI, "list-groups", "--include-direct"))), 2)
        result = json.loads(self.call("wxlocal/analyze/dm_profile.py", "dm", "--json"))
        self.assertEqual(result["n"], 3)
        with closing(sqlite3.connect(self.db)) as db:
            db.executemany("INSERT INTO wx_membership(room, name, chat_type) VALUES (?, '同名', 'private')",
                           [('dm',), ('dm_two',)])
            db.commit()
        self.call("wxlocal/analyze/dm_profile.py", "同名", fail=True)

    def test_rollback_and_rerun(self):
        self.seed()
        self.call(BUILD)
        bad = self.exports / "wx_z.json"
        bad.write_text("{", encoding="utf8")
        for flags in [(), ("--rebuild",), ("--append",)]:
            self.call(BUILD, *flags, fail=True)
            with closing(sqlite3.connect(self.db)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                self.assertEqual(db.execute("SELECT sid,text FROM wx_messages ORDER BY id").fetchall(),
                                 [(r["id"], r["text"]) for r in self.rows])
        bad.write_text("{}", encoding="utf8")
        self.call(BUILD, fail=True)
        self.assertEqual(json.loads(self.call(CLI, "list-groups"))[0]["messages"], 3)


if __name__ == "__main__":
    unittest.main()
