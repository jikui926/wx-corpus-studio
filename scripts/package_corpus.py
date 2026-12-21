"""Build the standalone skill from a fixed set of source files, never runtime state."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import argparse

ROOT = Path(__file__).resolve().parents[1]
NAME = "wechat-corpus-toolkit-plus"
FILES = (
    "SKILL.md", "agents/openai.yaml", "message.py", "appmsg.py", "LICENSE", "extensions/wx-digest/LICENSE",
    "extensions/group-digest/LICENSE", "extensions/wx-digest/data/messages_sample.json",
    *(f"extensions/wx-digest/engine/{name}.py"
      for name in ("cli", "corpus", "llm", "report", "summarize", "brief", "feed", "refresh")),
    "wxlocal/build_db21.py",
    *(f"wxlocal/analyze/{name}.py" for name in
      ("_common", "build_graph", "group_dossier", "person_dossier", "dm_profile")),
)


POSTER = (
    "extensions/wx-digest/engine/poster.py", "extensions/group-digest/requirements.txt",
    *(f"extensions/group-digest/engine/{name}.py" for name in
      ("browser_lock", "build_full", "colors", "contrast", "corpus", "daily", "digest",
       "fontutil", "probe", "render", "render_full", "shot", "themes", "validation")),
)


def package(dest, core=False):
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as archive:
        for relative in FILES + (() if core else POSTER):
            path = ROOT / relative
            if path.resolve() != path:
                raise ValueError(f"Refusing redirected source: {relative}")
            archive.write(path, f"{NAME}/{relative}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / (NAME + ".zip"))
    parser.add_argument("--core", action="store_true", help="省略海报引擎，保留双日报")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("输出已存在，请用 --out 指定新的 ZIP 路径")
    package(args.out, args.core)
    print(f"{args.out} ({len(FILES) + (0 if args.core else len(POSTER))} files)")
