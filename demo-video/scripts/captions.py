"""Captions from the script text, timed by the narration take's word times.

stitch.py collects one list of (start, end, text) on the output timeline while it
builds the video, then calls finish(): it writes <video>.srt and <video>.vtt next to
the video and adds the captions to the .mp4 as a soft subtitle track (mov_text), which
the viewer turns on or off. The picture is not changed.

The text is the paragraph from beats.md, not the transcript, so names are spelled
right. Each script word gets a time from the matching heard word; a word that was not
heard (a misheard name) takes a time between its neighbours.
"""

import difflib
import re
import subprocess
from pathlib import Path

import align

LINE = 42  # characters per caption line; two lines per caption
MIN_SHOW = 1.0  # seconds a caption stays up, at least
END_PAD = 0.3  # a caption stays this long after its last word, if there is time


def norm(word):
    return re.sub(r"[^a-z0-9]", "", word.lower())


JOIN = set(
    "and or but so to with without while when if that which because for from of in on "
    "into than then where who".split()
)


def chunks(words):
    """Splits a paragraph's words into captions of up to two lines.

    Each sentence is one caption if it fits. A longer sentence is cut into even pieces;
    each cut goes near its even point, best after punctuation, else before a joining
    word ("and", "to", ...). Short sentences in a row share a caption if they fit on
    one line ("Or get cheaper? Or get faster?")."""

    def size(a, b):  # characters of words[a:b]
        return len(" ".join(words[a:b]))

    sents, a = [], 0
    for k, w in enumerate(words):
        if re.search(r"[.?!]$", w) or k == len(words) - 1:
            if sents and size(sents[-1][0], k + 1) <= LINE:
                sents[-1] = (sents[-1][0], k + 1)
            else:
                sents.append((a, k + 1))
            a = k + 1
    out = []
    for a, b in sents:
        n = -(-size(a, b) // (2 * LINE))  # pieces
        cut = a
        for i in range(1, n):
            target = size(a, b) * i / n
            best = None
            for j in range(cut + 1, b):
                if size(cut, j) > 2 * LINE or size(j, b) > (n - i) * 2 * LINE:
                    continue
                cost = abs(size(a, j) - target)
                if re.search(r"[,;:—]$", words[j - 1]):
                    cost -= 25
                elif norm(words[j]) in JOIN:
                    cost -= 12
                if best is None or cost < best[0]:
                    best = (cost, j)
            j = best[1] if best else cut + 1
            out.append(list(range(cut, j)))
            cut = j
        out.append(list(range(cut, b)))
    return out


def two_lines(text):
    """Breaks a caption into two lines near the middle, after a comma if one is close."""
    if len(text) <= LINE:
        return text
    mid = len(text) // 2
    spaces = [m.start() for m in re.finditer(" ", text)]
    fits = [i for i in spaces if i <= LINE and len(text) - i - 1 <= LINE] or spaces
    cut = min(fits, key=lambda i: abs(i - mid) - (10 if text[i - 1] in ",;:—" else 0))
    return text[:cut] + "\n" + text[cut + 1 :]


def timed(text, heard, take_in, start, voice, keeps=None):
    """Captions for one paragraph: [(start, end, text)] on the output timeline.

    text: the script paragraph. heard: [[t0, t1, word, ...]] in recording seconds (from
    narration/map.json). take_in: the paragraph's in point in the recording. start: the
    group's start on the output timeline. voice: the paragraph's length.
    keeps: optional [(k0, k1), ...] kept sub-spans when fillers/stumbles were cut."""
    # An em dash with no spaces ("definition—we") is spaced, so a line can break there.
    words = re.sub(r"(?<=\S)—(?=\S)", " — ", text).split()
    if not words:
        return []
    n = len(words)
    t0 = [None] * n
    t1 = [None] * n
    to_rel = (
        (lambda t: align.remap_time(t, keeps)) if keeps else (lambda t: t - take_in)
    )
    if heard:
        sm = difflib.SequenceMatcher(
            None, [norm(w) for w in words], [norm(h[2]) for h in heard], autojunk=False
        )
        for blk in sm.get_matching_blocks():
            for i in range(blk.size):
                h = heard[blk.b + i]
                t0[blk.a + i], t1[blk.a + i] = to_rel(h[0]), to_rel(h[1])
    known = [i for i in range(n) if t0[i] is not None]
    if not known:
        t0 = [voice * i / n for i in range(n)]
        t1 = [voice * (i + 1) / n for i in range(n)]
    else:
        anchors = [(-1, 0.0)] + [(i, t0[i]) for i in known] + [(n, voice)]
        for (a, ta), (b, tb) in zip(anchors, anchors[1:]):
            for i in range(a + 1, b):
                t0[i] = ta + (tb - ta) * (i - a) / (b - a)
                t1[i] = t0[i]
    caps = []
    groups = chunks(words)
    for gi, g in enumerate(groups):
        s = t0[g[0]]
        e = max(t1[i] for i in g) + END_PAD
        if gi + 1 < len(groups):
            e = min(e, t0[groups[gi + 1][0]])
        e = min(max(e, s + MIN_SHOW), voice + END_PAD)
        caps.append(
            (start + max(0.0, s), start + e, two_lines(" ".join(words[i] for i in g)))
        )
    # No overlaps: a caption ends where the next begins.
    for k in range(len(caps) - 1):
        if caps[k][1] > caps[k + 1][0]:
            caps[k] = (caps[k][0], caps[k + 1][0], caps[k][2])
    return caps


def stamp(t, sep):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def finish(video, caps):
    """Writes video.srt and video.vtt and adds a subtitle track to video. Returns the
    .srt path."""
    video = Path(video)
    srt, vtt = video.with_suffix(".srt"), video.with_suffix(".vtt")
    srt.write_text(
        "".join(
            f"{k}\n{stamp(s, ',')} --> {stamp(e, ',')}\n{t}\n\n"
            for k, (s, e, t) in enumerate(caps, 1)
        )
    )
    vtt.write_text(
        "WEBVTT\n\n"
        + "".join(f"{stamp(s, '.')} --> {stamp(e, '.')}\n{t}\n\n" for s, e, t in caps)
    )
    tmp = video.with_name(video.stem + ".subs.mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(video),
            "-i",
            str(srt),
            "-map",
            "0",
            "-map",
            "1",
            "-c",
            "copy",
            "-c:s",
            "mov_text",
            "-metadata:s:s:0",
            "language=eng",
            "-metadata:s:s:0",
            "title=English",
            str(tmp),
        ],
        check=True,
    )
    tmp.replace(video)
    return srt
