#!/usr/bin/env python3
"""Regression test for the narration split (scripts/narration.py).

    python3 tests/test_narration.py                  # the synthetic take below
    python3 tests/test_narration.py FIXTURE.json...  # also saved real takes
    python3 tests/test_narration.py --save FIXTURE.json --project DIR TAKE

A fixture holds what narration.py reads from a take, so the test needs no audio and
no whisper: the script (beats.md text), the word times (the take's .runs.json cache)
and the 50 ms levels. It also holds the expected result: each paragraph's in, out,
takes, and DROPPED/ADDED sentences. The test runs the split and compares the result.
Cut times may move by TOL seconds.

--save writes a fixture from a project's take, with the project's current
narration/map.json as the expected result. Check that map.json by ear first (a
preview you accepted). A real fixture holds the script and a transcript of the
speaker: keep it in the project, not in a public repository.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import narration  # noqa: E402

TOL = 0.1  # seconds

SCRIPT = """## 1. Intro

> Hello and welcome to this short demo of the rig.
> It runs on your own laptop with a local build.
>
> Next we start the obstacle course for the agent.
> Every task gets a fresh copy of each site.
>

## 2. Close

> That is the whole loop from build to report today.
>
> Thanks for watching and see you next time.
"""


def synthetic():
    """A take with the traps of the 2026-12-02 take, built from the script above.

    - A teleprompter key press at 1.0 s: 0.4 s of sound with single spikes. whisper times the
      first word from the start of its run (1.0 s), but speech starts at 3.0 s.
    - 1.2 has a 1.2 s pause between its two sentences: not a re-read.
    - 2.1 starts, stops ("That is the whole"), pauses, and is read again in full.
    - 2.2 has an ad-lib sentence in the middle, a phrase of its own that the
      alignment leaves unplaced, inside the cut (the 2026-12-02 script edit).
    """
    words, speech = [], []
    t = 3.0

    def say(text, gap_after):
        nonlocal t
        start = t
        for w in text.split():
            words.append({"text": w, "t0": round(t, 3), "t1": round(t + 0.28, 3)})
            t += 0.3
        speech.append((start, t))
        t += gap_after

    say("Hello and welcome to this short demo of the rig.", 0.2)
    say("It runs on your own laptop with a local build.", 0.25)
    say("Next we start the obstacle course for the agent.", 1.2)
    say("Every task gets a fresh copy of each site.", 4.0)
    say("That is the whole", 1.2)
    say("That is the whole loop from build to report today.", 2.5)
    say("Thanks for watching.", 0.6)
    say("I really enjoyed making this little video for everyone.", 0.6)
    say("See you next time.", 3.0)
    words[0]["t0"] = 1.0  # whisper's drift to the start of the run
    n = int((t + 1.0) / 0.05)
    levels = [-65.0 + (k % 3) * 0.5 for k in range(n)]
    for a, b in speech:
        for k in range(int(a / 0.05), int(b / 0.05)):
            levels[k] = -30.0 + (k % 4)
    # The key press: 0.4 s of sound over the speech threshold, with single loud spikes
    # (speech holds its peak level for 3 windows or more).
    for i, lv in enumerate([-45, -28, -45, -46, -28, -45, -47, -29]):
        levels[20 + i] = float(lv)
    expected = {
        "1.1": {"in": 2.75, "out_before": speech[2][0] + 0.05, "takes": 1},
        "1.2": {"takes": 1},
        "2.1": {"in_after": speech[5][0] - 0.6, "takes": 2},
        "2.2": {"added": ["I really enjoyed making this little video for everyone."]},
    }
    return {"script": SCRIPT, "words": words, "levels": levels, "expected": expected}


def run(fixture):
    """Runs narration.main() on a fixture. Returns map.json's paragraphs."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "beats.md").write_text(fixture["script"])
        (root / "narration").mkdir()
        levels = fixture["levels"]
        floor = sorted(levels)[len(levels) // 10]
        narration.transcribe = lambda rec: fixture["words"]
        narration.levels_db = lambda rec: (levels, floor)
        narration.S["whisper_model"] = __file__  # main() checks that it exists
        argv = sys.argv
        sys.argv = ["narration.py", str(root / "take.mkv"), "--project", str(root)]
        try:
            narration.main()
        finally:
            sys.argv = argv
        return json.loads((root / "narration/map.json").read_text())["paragraphs"]


def check(name, fixture):
    got, fails = run(fixture), []
    for pid, want in fixture["expected"].items():
        r = got.get(pid)
        if r is None:
            fails.append(f"{pid}: MISSING")
            continue
        for key in ("in", "out"):
            if key in want and abs(r[key] - want[key]) > TOL:
                fails.append(f"{pid} {key}: {r[key]} (want {want[key]})")
        if "in_after" in want and r["in"] < want["in_after"]:
            fails.append(f"{pid} in: {r['in']} (want after {want['in_after']})")
        if "out_before" in want and r["out"] > want["out_before"]:
            fails.append(f"{pid} out: {r['out']} (want before {want['out_before']})")
            if key in want and r.get(key) != want[key]:
                fails.append(f"{pid} {key}: {r.get(key)} (want {want[key]})")
    print(f"{'FAIL' if fails else 'ok  '} {name}")
    for f in fails:
        print(f"     {f}")
    return not fails


def save(path, project, take):
    root = Path(project).resolve()
    narration.ROOT, narration.OUT = root, root / "narration"
    rec = Path(take).resolve()
    levels, _ = narration.levels_db(rec)
    m = json.loads((root / "narration/map.json").read_text())["paragraphs"]
    fixture = {
        "script": (root / "beats.md").read_text(),
        "words": narration.transcribe(rec),
        "levels": [round(x, 1) for x in levels],
        "expected": {
            pid: {k: r[k] for k in ("in", "out", "takes", "dropped", "added") if k in r}
            for pid, r in m.items()
        },
    }
    Path(path).write_text(json.dumps(fixture))
    print(f"{path}: {len(fixture['words'])} words, {len(m)} paragraphs")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("fixtures", nargs="*")
    ap.add_argument("--save", help="write a fixture from a project's take")
    ap.add_argument("--project", default=".")
    a = ap.parse_args()
    if a.save:
        if len(a.fixtures) != 1:
            sys.exit("usage: test_narration.py --save FIXTURE.json --project DIR TAKE")
        return save(a.save, a.project, a.fixtures[0])
    ok = check("synthetic take", synthetic())
    for f in a.fixtures:
        ok = check(f, json.loads(Path(f).read_text())) and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
