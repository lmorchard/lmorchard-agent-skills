#!/usr/bin/env python3
"""Release a preview: copy it with its captions to a release name, and tag the commit.

    python3 release.py <preview number> [--project DIR]

Copies out/preview-NN.mp4, .srt and .vtt to release/<name>-vN.mp4, .srt and .vtt.
<name> is takes.json "release": {"name": ...} (default: the project folder's name).
N is one more than the highest release so far. Then it tags the commit <name>-vN.

It refuses if a tracked file has changes that are not committed: the tag must
point at the settings that made the cut.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("preview", type=int)
    ap.add_argument("--project", default=".")
    a = ap.parse_args()
    root = Path(a.project).resolve()

    src = root / f"out/preview-{a.preview:02d}.mp4"
    if not src.exists():
        sys.exit(f"no {src.relative_to(root)}")
    if git(root, "status", "--porcelain", "--untracked-files=no").strip():
        sys.exit(
            "tracked files have changes: commit them first, so the tag matches the cut"
        )

    takes = json.loads((root / "takes/takes.json").read_text())
    name = takes.get("release", {}).get("name") or root.name
    out = root / "release"
    out.mkdir(exist_ok=True)
    done = [
        int(m.group(1))
        for f in out.glob(f"{name}-v*.mp4")
        if (m := re.fullmatch(rf"{re.escape(name)}-v(\d+)\.mp4", f.name))
    ]
    stem = f"{name}-v{max(done, default=0) + 1}"
    if git(root, "tag", "--list", stem).strip():
        sys.exit(f"tag {stem} exists already")

    copied = []
    for ext in (".mp4", ".srt", ".vtt"):
        f = src.with_suffix(ext)
        if f.exists():
            shutil.copy2(f, out / f"{stem}{ext}")
            copied.append(f"release/{stem}{ext}")
        elif ext != ".mp4":
            print(f"WARNING: no {f.relative_to(root)}: released without it")
    git(root, "tag", "-a", stem, "-m", f"{stem}: out/preview-{a.preview:02d}.mp4")
    print("\n".join(copied))
    print(f"tagged {stem} at {git(root, 'rev-parse', '--short', 'HEAD').strip()}")


if __name__ == "__main__":
    main()
