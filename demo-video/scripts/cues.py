#!/usr/bin/env python3
"""Keeps the cues in takes/takes.json in step with the paragraphs of beats.md.

    python3 cues.py [--project DIR] check                # the default
    python3 cues.py [--project DIR] sync [--write] [--from OLD_BEATS_MD]

Paragraph ids count paragraphs in order ("3.2" is the second paragraph of beat 3),
so adding or removing a paragraph renumbers the ones after it.

check: lists each paragraph with its word count, estimated voice time and cue, then
the problems: a paragraph with no cue (its voice will not play), a cue with no
paragraph, a cue in the wrong beat's shot, beats.md changed since the last sync, and
a narration map split from an older script. Exits 1 if there is an error.

sync: compares beats.md with takes/script.lock.json (the script at the last sync) by
shared words, in order, and plans the cue changes:
  - a kept paragraph keeps its picture: its cue gets the new id,
  - a removed paragraph: a talking-head group goes; other pictures join the group
    before them,
  - a new paragraph: a talking-head segment in a talking-head shot, or else a
    placeholder slate that says "new paragraph". Replace it with real picture.
It prints the plan. --write applies it to takes.json and writes the lock.
With no lock, --from takes the old script from a file (for example
`git show HEAD:beats.md > /tmp/old.md`); if the cues already match, sync only
writes the lock.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import beatsheet

WPM = 160  # default speaking rate; takes.json "narration": {"wpm": ...} overrides it
LOCK = "takes/script.lock.json"
STOP = set(
    "a an and are as at be but by for from has have i if in into is it its of on or so "
    "that the their then there these this to was we were what when which while with "
    "you your just our us can how all not no do".split()
)


def dump(obj, indent=0, width=100):
    """JSON with small objects and lists on one line, as people write takes.json."""
    flat = json.dumps(obj, ensure_ascii=False, separators=(", ", ": "))
    if not isinstance(obj, (dict, list)) or indent + len(flat) <= width:
        return flat
    pad, inner = " " * indent, " " * (indent + 2)
    if isinstance(obj, dict):
        items = [
            f"{inner}{json.dumps(k, ensure_ascii=False)}: {dump(v, indent + 2, width)}"
            for k, v in obj.items()
        ]
        return "{\n" + ",\n".join(items) + f"\n{pad}}}"
    items = [f"{inner}{dump(v, indent + 2, width)}" for v in obj]
    return "[\n" + ",\n".join(items) + f"\n{pad}]"


def wordset(text):
    return {
        w
        for w in re.findall(r"[a-z0-9]+", text.lower().replace("’", "'"))
        if w not in STOP
    }


def similarity(a, b):
    a, b = wordset(a), wordset(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def wpm(takes):
    return takes.get("narration", {}).get("wpm", WPM)


def estimate(text, rate):
    return len(beatsheet.words(text)) / rate * 60


def cue_segments(takes):
    """[(shot, segment)] for every segment that starts a cue group, in order."""
    return [(s, g) for s in takes["shots"] for g in s["segments"] if g.get("cue")]


def picture(shot, segs, i):
    """A short description of a cue group's picture."""
    seg = segs[i]
    if seg.get("talking_head"):
        return "talking head"
    if "placeholder" in seg:
        return f"PLACEHOLDER: {seg['placeholder']}"
    return seg.get("what") or Path(seg.get("source") or seg.get("image", "")).name


def problems(root, takes, paras):
    """Returns (errors, warnings) as lists of strings."""
    errors, warnings = [], []
    ids = [p["id"] for p in paras]
    cues = cue_segments(takes)
    seen = {}
    for shot, seg in cues:
        c = seg["cue"]
        if c in seen:
            errors.append(f"cue {c} appears twice ({seen[c]} and {shot['beat_id']})")
        seen[c] = shot["beat_id"]
        if c not in ids:
            errors.append(f"cue {c} ({shot['beat_id']}) has no paragraph in beats.md")
        elif int(c.split(".")[0]) != beatsheet.beat_of_shot(shot):
            errors.append(f"cue {c} is in shot {shot['beat_id']}, a different beat")
    for p in paras:
        if p["id"] not in seen:
            errors.append(
                f"paragraph {p['id']} has no cue in takes.json: its voice will not play"
            )
    lock = root / LOCK
    if lock.exists():
        old = json.loads(lock.read_text())["paragraphs"]
        if old != {p["id"]: p["text"] for p in paras}:
            warnings.append("beats.md changed since the last sync: run cues.py sync")
    else:
        warnings.append(f"no {LOCK} yet: run cues.py sync --write once the cues match")
    nmap = root / "narration/map.json"
    if nmap.exists():
        m = json.loads(nmap.read_text())
        script = m.get("script")
        if script is None:
            warnings.append(
                "narration/map.json has no script record (split before cues.py)"
            )
        else:
            now = {p["id"]: p["text"] for p in paras}
            changed = sorted(
                (set(script) ^ set(now))
                | {k for k in script.keys() & now.keys() if script[k] != now[k]},
                key=lambda k: [int(x) for x in k.split(".")],
            )
            if changed:
                warnings.append(
                    "narration/map.json is from an older script; changed: "
                    + ", ".join(changed)
                    + ". The take may not say what beats.md says."
                )
    return errors, warnings


def check(root, takes, paras, quiet=False):
    errors, warnings = problems(root, takes, paras)
    if not quiet:
        rate = wpm(takes)
        pics = {}
        for shot in takes["shots"]:
            for i, seg in enumerate(shot["segments"]):
                if seg.get("cue"):
                    pics[seg["cue"]] = (
                        shot["beat_id"],
                        picture(shot, shot["segments"], i),
                    )
        print(
            f"{'id':5} {'words':>5} {'~sec':>5}  {'shot':28} picture  |  opening words"
        )
        total_w = 0
        for p in paras:
            n = len(beatsheet.words(p["text"]))
            total_w += n
            shot, pic = pics.get(p["id"], ("—", "NO CUE"))
            print(
                f"{p['id']:5} {n:5d} {estimate(p['text'], rate):5.1f}  {shot[:28]:28} {pic[:34]:34} | {p['text'][:40]}"
            )
        print(
            f"\n{len(paras)} paragraphs, {total_w} words, about {total_w / rate:.1f} min of voice at {rate} wpm"
        )
    for w in warnings:
        print(f"WARNING: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    if not quiet and not errors:
        print("cues match beats.md")
    return errors


def match(old, new, threshold=0.3):
    """Order-preserving best match of old to new paragraphs. Returns {old_id: (new_id, sim)}."""
    n, m = len(old), len(new)
    sim = [[similarity(o["text"], w["text"]) for w in new] for o in old]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            take = sim[i][j] + best[i + 1][j + 1] if sim[i][j] >= threshold else -1
            best[i][j] = max(take, best[i + 1][j], best[i][j + 1])
    out, i, j = {}, 0, 0
    while i < n and j < m:
        if sim[i][j] >= threshold and best[i][j] == sim[i][j] + best[i + 1][j + 1]:
            out[old[i]["id"]] = (new[j]["id"], sim[i][j])
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def plan_and_apply(takes, old, new):
    """Changes takes (in place). Returns lines that describe the plan."""
    lines = []
    mapping = match(old, new)
    kept_new = {v[0] for v in mapping.values()}
    removed = [o["id"] for o in old if o["id"] not in mapping]
    added = [p for p in new if p["id"] not in kept_new]
    for o in old:
        if o["id"] in mapping:
            nid, s = mapping[o["id"]]
            if nid != o["id"]:
                lines.append(f"renumber {o['id']} -> {nid}  (same words: {s:.2f})")
            elif o["text"] != next(p["text"] for p in new if p["id"] == nid):
                lines.append(f"keep     {nid}  (text edited, same words: {s:.2f})")

    for shot in takes["shots"]:
        segs, out, drop_group, lead = shot["segments"], [], False, False
        for k, seg in enumerate(segs):
            c = seg.get("cue")
            if c:
                drop_group = False
                if c in removed:
                    # The group: this segment and the ones up to the next cue.
                    end = next(
                        (x for x in range(k + 1, len(segs)) if segs[x].get("cue")),
                        len(segs),
                    )
                    group = segs[k:end]
                    if all(g.get("talking_head") for g in group):
                        lines.append(f"remove   {c}  (talking-head group dropped)")
                        drop_group = True
                        continue
                    seg = {x: y for x, y in seg.items() if x != "cue"}
                    if any(o.get("cue") for o in out):
                        lines.append(
                            f"remove   {c}  (its picture joins the group before it)"
                        )
                    else:
                        lead = True  # the next cue moves up to the shot's first segment
                        lines.append(
                            f"remove   {c}  (its picture joins the group after it)"
                        )
                elif c in mapping:
                    seg = {**seg, "cue": mapping[c][0]}
            elif drop_group:
                continue
            out.append(seg)
        if lead:
            k = next((i for i, g in enumerate(out) if g.get("cue")), None)
            if k is not None:
                cue = out[k].pop("cue")
                out[0] = {"cue": cue, **out[0]}
        shot["segments"] = out

    for p in added:
        shots = [s for s in takes["shots"] if beatsheet.beat_of_shot(s) == p["beat"]]
        if not shots:
            lines.append(
                f"add      {p['id']}  NO SHOT for beat {p['beat']}: add one by hand"
            )
            continue
        prev = f"{p['beat']}.{p['n'] - 1}" if p["n"] > 1 else None
        shot = next(
            (
                s
                for s in shots
                if prev and any(g.get("cue") == prev for g in s["segments"])
            ),
            shots[0],
        )
        segs = shot["segments"]
        if prev and any(g.get("cue") == prev for g in segs):
            k = next(i for i, g in enumerate(segs) if g.get("cue") == prev)
            at = next(
                (x for x in range(k + 1, len(segs)) if segs[x].get("cue")), len(segs)
            )
        else:
            at = next((i for i, g in enumerate(segs) if g.get("cue")), len(segs))
        if shot.get("slot_type") == "talking_head_full":
            seg = {"cue": p["id"], "talking_head": True, "stretch": True, "duration": 4}
            lines.append(f"add      {p['id']}  talking head in {shot['beat_id']}")
        else:
            seg = {
                "cue": p["id"],
                "placeholder": f"new paragraph {p['id']}",
                "stretch": True,
                "duration": 4,
            }
            lines.append(
                f"add      {p['id']}  PLACEHOLDER slate in {shot['beat_id']}: give it real picture"
            )
        segs.insert(at, seg)
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", default=".")
    ap.add_argument("command", nargs="?", default="check", choices=["check", "sync"])
    ap.add_argument("--write", action="store_true", help="sync: apply the plan")
    ap.add_argument(
        "--from", dest="old", help="sync: the old beats.md, when there is no lock"
    )
    a = ap.parse_args()
    root = Path(a.project).resolve()
    takes_file = root / "takes/takes.json"
    takes = json.loads(takes_file.read_text())
    _, paras = beatsheet.parse(root / "beats.md")

    if a.command == "check":
        sys.exit(1 if check(root, takes, paras) else 0)

    lock = root / LOCK
    if a.old:
        _, old = beatsheet.parse(a.old)
    elif lock.exists():
        old = [
            {"id": k, "text": v}
            for k, v in json.loads(lock.read_text())["paragraphs"].items()
        ]
    else:
        if problems(root, takes, paras)[0]:
            sys.exit(
                f"no {LOCK} and the cues do not match: fix them by hand once, or pass --from"
            )
        old = paras
    lines = plan_and_apply(takes, old, paras)
    print("\n".join(lines) if lines else "no cue changes")
    errors, _ = problems(root, takes, paras)
    for e in errors:
        print(f"ERROR after sync: {e}")
    if not a.write:
        print("\n(dry run: pass --write to apply)")
        return
    if errors:
        sys.exit("not written: fix the errors above first")
    takes_file.write_text(dump(takes) + "\n")
    lock.write_text(
        json.dumps(
            {"paragraphs": {p["id"]: p["text"] for p in paras}},
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    print(f"wrote {takes_file.relative_to(root)} and {LOCK}")


if __name__ == "__main__":
    main()
