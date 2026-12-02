"""Reads beats.md, the beat sheet. The format is in references/beats-format.md.

Every script that reads beats.md uses this module, so they all agree on the
paragraph ids.

    ## <n>. <title>          a beat
    > text                   narration (one ">" line = one display line)
    >                        a blank ">" line ends a paragraph: a pause and a cue

Paragraph ids are "<beat>.<n>", counted in order inside each beat.
"""

import re
from pathlib import Path

BEAT = re.compile(r"##\s+(\d+)\.\s*(.*?)\s*$")
QUOTES = '"“”'


def clean(line):
    """One narration line as it is read: no quote marks, no Markdown code ticks."""
    return line.strip().strip(QUOTES).strip().replace("`", "")


def parse(path):
    """Returns (beats, paragraphs).

    beats: [{"beat": n, "title": str}]
    paragraphs: [{"id", "beat", "n", "lines": [str], "text": str}]
    """
    beats, paras, beat, buf = [], [], None, []

    def flush():
        if buf:
            n = sum(1 for p in paras if p["beat"] == beat) + 1
            paras.append(
                {
                    "id": f"{beat}.{n}",
                    "beat": beat,
                    "n": n,
                    "lines": list(buf),
                    "text": " ".join(buf),
                }
            )
            buf.clear()

    for line in Path(path).read_text().splitlines():
        m = BEAT.match(line)
        if m:
            flush()
            beat = int(m.group(1))
            title = re.sub(r"\s*\([^)]*\)\s*$", "", m.group(2))  # drop "(0:40 - 1:35)"
            beats.append({"beat": beat, "title": title})
        elif line.startswith(">") and beat is not None:
            t = clean(line[1:])
            if t:
                buf.append(t)
            else:
                flush()
        elif buf:
            flush()
    flush()
    return beats, paras


def words(text):
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", text)


def beat_of_shot(shot):
    """The beat number of a takes.json shot, from its beat_id ("03-inner-loop" -> 3)."""
    m = re.match(r"(\d+)", shot.get("beat_id", ""))
    return int(m.group(1)) if m else None
