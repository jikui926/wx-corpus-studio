"""Cross-check a bound plaintext group and installed reports after an exclusive calendar day."""
import argparse
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "extensions/wx-digest/engine"
sys.path.insert(0, str(ENGINE))
import corpus
import feed
import refresh


def verify(after):
    cfg = json.loads((refresh.home() / "source.json").read_text(encoding="utf8"))
    db = Path(cfg["db"])
    slug = cfg["group"]
    cutoff = int(datetime.combine(after + timedelta(days=1), datetime.min.time(),
                                  corpus.BEIJING).timestamp())
    with closing(refresh.connect(db)) as con:
        anchors = con.execute("SELECT sid,ts FROM wx_messages WHERE chat_type='group' AND chat_raw=? "
                              "AND sid IS NOT NULL ORDER BY ts DESC LIMIT 3", (slug,)).fetchall()
    if len(anchors) != 3:
        raise ValueError("missing anchors")
    matches = []
    for path in Path(cfg["mirror"]).glob("message_*.db"):
        if not re.fullmatch(r"message_\d+\.db", path.name):
            continue
        with closing(refresh.connect(path)) as source:
            source.execute("BEGIN")
            for name, in source.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                if not re.fullmatch("Msg_[a-fA-F0-9]+", name):
                    continue
                if all(source.execute(f"SELECT 1 FROM {name} WHERE server_id=? AND create_time=?",
                                      pair).fetchone() for pair in anchors):
                    matches.append(source.execute(
                        f"SELECT CAST(server_id AS TEXT),create_time FROM {name} WHERE create_time>=?",
                        (cutoff,)).fetchall())
    if len(matches) != 1:
        raise ValueError("ambiguous group")
    records = matches[0]
    print("source_rows", len(records))
    if not records:
        print("BLOCKED: no new plaintext messages; ingestion and report checks skipped")
        return 3
    if len(dict(records)) != len(records) or any(not sid or sid == "0" for sid, _ in records):
        raise ValueError("unstable ids")
    days = {}
    for sid, stamp in records:
        day = datetime.fromtimestamp(stamp, corpus.BEIJING).date()
        days.setdefault(day, {})[sid] = stamp
    for day, expected in sorted(days.items()):
        room, = feed.snapshot(db, db.parent / "exports21", [slug], [], day)
        actual = {m["sid"]: m["ts"] for m in room["messages"]}
        if expected != actual:
            raise ValueError("source and report input differ")
    print("matched_rows", len(records))
    with tempfile.TemporaryDirectory() as t:
        for day in sorted(days):
            reports = {}
            for mode in ("group", "personal", "both"):
                run = subprocess.run([sys.executable, "-X", "utf8", "-B", ENGINE/"brief.py", mode,
                                      "--group", slug, "--date", str(day), "--out", t, "--db", db],
                                     capture_output=True, encoding="utf8", timeout=180)
                if run.returncode:
                    raise ValueError("report failed")
                out = Path(run.stdout.splitlines()[0])
                reports[mode] = {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*.md")}
            if (set(reports["group"]) != {"groups/group-01/group.md"} or
                    set(reports["personal"]) != {"private/personal.md"} or
                    {**reports["group"], **reports["personal"]} != reports["both"]):
                raise ValueError("report isolation or parity failed")
    print("verified_days", len(days))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--after", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    try:
        result = verify(args.after)
    except Exception as exc:
        print("FAILED", type(exc).__name__)
        result = 2
    sys.exit(result)
