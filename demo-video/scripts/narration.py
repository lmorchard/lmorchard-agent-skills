#!/usr/bin/env python3
"""Split one continuous narration recording into script paragraphs.

    python3 narration.py captures/<recording>.mkv [--project DIR]

Run it from the project folder (or pass --project). The project holds beats.md and
takes/takes.json; tuning values come from the "narration" block of takes.json.

1. Transcribes each run of speech (between measured pauses) with whisper.cpp,
   with word times. (whisper on the whole file drifts by seconds, and can drop a sentence.)
2. Aligns the words, in order, to the paragraphs (the "> " lines) of beats.md.
   The match is by shared words, so loose reading works.
3. If a paragraph was read more than once, the last take wins: a take starts again
   where the opening words of the paragraph come back after a pause.
4. Writes narration/map.json (paragraph id -> in/out seconds in the recording)
   and prints a report: the words heard for each paragraph and two match scores.
   score = the part of the heard words that is in the script. cover = the part of
   the script that was heard. DROPPED and ADDED lines name whole sentences that are
   in only one of the two (a skipped line, a bad cut, an ad-lib, a later script edit).

Paragraph ids are <beat>.<n>, for example 3.2 is the second paragraph of beat 3.
stitch.py reads narration/map.json.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import align as ctc_align
import beatsheet
import second_opinion

ROOT = Path.cwd()  # the project folder; main() sets it
OUT = ROOT / "narration"

STOP = set(
    """a an and are as at be but by for from has have i if in into is it its it's of on or so
that that's the their then there these this to was we we're were what when which while with you your
just our us can how all any not no do does did""".split()
)

# Tuning defaults. A project overrides them in the "narration" block of takes.json.
S = {
    "whisper_model": os.environ.get(
        "WHISPER_MODEL", str(Path.home() / ".cache/whisper.cpp/ggml-base.en.bin")
    ),
    "unit_gap": 0.35,  # a pause this long ends a phrase
    "restart_gap": 0.8,  # a re-read must start after a pause this long
    "junk_bias": 0.3,  # a phrase must share more than this share of words to count
    "skip_penalty": 1.0,  # cost of a paragraph that was not read
    "quiet_db": 12,  # a window this close to the noise floor is quiet
    "min_pause": 0.35,  # a quiet run this long is a pause
    "speech_db": 15,  # a window this far over the floor is sound (first/last word search)
    "speech_peak_db": 24,  # a run of sound that peaks this far over the floor is speech
    "elide": ["um", "uh"],  # fillers to detect and cut via CTC forced alignment
    "ctc_model": str(ctc_align.DEFAULT_MODEL),
    "parakeet_model": str(second_opinion.DEFAULT_MODEL),
}


def norm_words(text):
    return [
        w
        for w in re.findall(r"[a-z0-9]+", text.lower().replace("’", "'"))
        if w not in STOP
    ]


def same(a, b):
    return a == b or (len(a) > 4 and len(b) > 4 and a[:5] == b[:5])


def overlap(words, ref):
    if not words:
        return 0.0
    return sum(1 for w in words if any(same(w, r) for r in ref)) / len(words)


def sentences(text):
    return [t for t in re.split(r"(?<=[.?!])\s+", text.strip()) if t]


def compare(heard, script):
    """Both directions of the match: (cover, dropped, added).

    cover: the part of the script's words that was heard.
    Only sentences with 4 or more content words count (whisper mishears short ones).
    dropped: script sentences with under half their words heard (a bad cut, a skipped line).
    added: heard sentences with under half their words in the script (an ad-lib, or a
    script edit after the take).
    """
    hw, sw = norm_words(heard), norm_words(script)
    cover = overlap(sorted(set(sw)), hw) if sw else 1.0
    dropped = [
        t
        for t in sentences(script)
        if len(norm_words(t)) >= 4 and overlap(norm_words(t), hw) < 0.5
    ]
    added = [
        t
        for t in sentences(heard)
        if len(norm_words(t)) >= 4 and overlap(norm_words(t), sw) < 0.5
    ]
    return cover, dropped, added


def paragraphs():
    _, paras = beatsheet.parse(ROOT / "beats.md")
    return [
        {
            "id": p["id"],
            "beat": p["beat"],
            "text": p["text"],
            "words": set(norm_words(p["text"])),
            # the first sentence only: a later sentence after a pause is not a re-read
            "opening": norm_words(re.split(r"(?<=[.?!])\s", p["text"])[0])[:8],
        }
        for p in paras
    ]


def transcribe(recording):
    """Word times for the whole recording, from whisper.cpp run on each run of speech.

    whisper on the whole file drifts: word times ran up to 7 s off, both ways, and it
    once dropped a whole sentence. So each run of speech between real pauses (0.8 s or
    more, measured from the audio) is transcribed alone, and its word times are kept
    inside the run."""
    OUT.mkdir(exist_ok=True)
    key = hashlib.sha256(recording.read_bytes()).hexdigest()[:16]
    cache = OUT / f"{key}.runs.json"
    if not cache.exists():
        wav = OUT / f"{key}.wav"
        ffmpeg = ["ffmpeg", "-v", "error", "-y"]
        subprocess.run(
            ffmpeg
            + ["-i", str(recording), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
            check=True,
        )
        pauses = [p for p in silences(recording) if p[1] - p[0] >= S["restart_gap"]]
        edges = [0.0] + [x for p in pauses for x in p] + [None]
        runs = []
        for a, b in zip(edges[::2], edges[1::2]):
            if b is not None and b - a < 0.2:
                continue
            clip, js = OUT / f"{key}.run.wav", OUT / f"{key}.run"
            cut = ["-ss", f"{max(0.0, a - 0.1):.2f}"]
            if b is not None:
                cut += ["-to", f"{b + 0.1:.2f}"]
            subprocess.run(ffmpeg + ["-i", str(wav)] + cut + [str(clip)], check=True)
            subprocess.run(
                ["whisper-cli", "-m", S["whisper_model"], "-f", str(clip)]
                + ["-ml", "1", "-sow", "-oj", "-of", str(js), "-np"],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            out = Path(str(js) + ".json")
            words = json.loads(out.read_text())["transcription"]
            out.unlink()
            clip.unlink()
            off = max(0.0, a - 0.1)
            end = b if b is not None else float("inf")
            for t in words:
                text = t["text"].strip()
                if text and not text.startswith(("[", "(")):
                    t0 = min(max(a, off + t["offsets"]["from"] / 1000), end)
                    t1 = min(max(t0, off + t["offsets"]["to"] / 1000), end)
                    runs.append({"text": text, "t0": round(t0, 3), "t1": round(t1, 3)})
        wav.unlink()
        cache.write_text(json.dumps(runs, indent=1))
    return json.loads(cache.read_text())


def levels_db(recording):
    """RMS level of each 50 ms window, and the noise floor (10th percentile)."""
    import array
    import math
    import wave

    wav = OUT / "snap.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(recording),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(wav),
        ],
        check=True,
    )
    with wave.open(str(wav)) as w:
        sr, samples = w.getframerate(), array.array("h", w.readframes(w.getnframes()))
    wav.unlink()
    step = int(sr * 0.05)
    levels = []
    for i in range(0, len(samples) - step, step):
        win = samples[i : i + step]
        rms = math.sqrt(sum(x * x for x in win) / step) / 32768
        levels.append(20 * math.log10(rms) if rms > 0 else -120.0)
    return levels, sorted(levels)[len(levels) // 10]


def silences(recording):
    """Real pauses, from the audio: (start, end) pairs. A pause is 0.35 s or more of
    50 ms windows whose average (RMS) level is within 12 dB of the room's noise floor.
    (ffmpeg's silencedetect judges sample peaks, which missed quiet room tone.)"""
    levels, floor = levels_db(recording)
    quiet = [lv < floor + S["quiet_db"] for lv in levels]
    starts, ends, run_start = [], [], None
    for k, q in enumerate(quiet + [False]):
        if q and run_start is None:
            run_start = k
        elif not q and run_start is not None:
            if (k - run_start) * 0.05 >= S["min_pause"]:
                starts.append(run_start * 0.05)
                ends.append(k * 0.05)
            run_start = None

    def merge(spans, joins):
        out = []
        for a, b in spans:
            if out and joins(out[-1], (a, b)):
                out[-1] = (out[-1][0], b)
            else:
                out.append((a, b))
        return out

    # Pass 1: a gap under 0.3 s does not split a pause. Pass 2 runs on whole pauses:
    # between two silences of 1 s or more, a blip under 0.6 s is a click (OBS mute)
    # or a breath, not a word.
    spans = merge(zip(starts, ends), lambda p, q: q[0] - p[1] < 0.3)
    return merge(
        spans,
        lambda p, q: q[0] - p[1] < 0.6 and p[1] - p[0] >= 1.0 and q[1] - q[0] >= 1.0,
    )


def snap_in(t, pauses, back=3.0):
    """The real pause just before a word at t: the latest that ends in [t-back, t+0.5].
    (Word times come from short runs of speech, so they are close to true.)"""
    near = [p for p in pauses if t - back <= p[1] <= t + 0.5]
    return max(near, key=lambda p: p[1]) if near else None


def snap_out(t, pauses):
    """The real pause just after a word that ends at t."""
    near = [p for p in pauses if p[1] > t and p[0] >= t - 0.5]
    return min(near, key=lambda p: p[0]) if near else None


def phrases(words):
    units, cur = [], []
    for w in words:
        if cur and (
            w["t0"] - cur[-1]["t1"] >= S["unit_gap"]
            or re.search(r"[.?!]$", cur[-1]["text"])
        ):
            units.append(cur)
            cur = []
        cur.append(w)
    if cur:
        units.append(cur)
    return [
        {
            "t0": u[0]["t0"],
            "t1": u[-1]["t1"],
            "text": " ".join(w["text"] for w in u),
            "words": norm_words(" ".join(w["text"] for w in u)),
        }
        for u in units
    ]


def align(units, paras):
    """Monotonic alignment: each phrase goes to a paragraph at or after the last one, or to junk."""
    M = len(paras)
    NEG = float("-inf")
    best = [NEG] * (M + 1)  # index 0 = before the first paragraph
    best[0] = 0.0
    back = []
    for u in units:
        new, ptr = [NEG] * (M + 1), [None] * (M + 1)
        for j in range(M + 1):  # junk: stay at j
            if best[j] > new[j]:
                new[j], ptr[j] = best[j], ("junk", j)
        for j in range(1, M + 1):  # assign to paragraph j
            s = overlap(u["words"], paras[j - 1]["words"]) - S["junk_bias"]
            for jp in range(j + 1):
                if best[jp] == NEG:
                    continue
                skipped = max(0, j - jp - 1)
                v = best[jp] + s - S["skip_penalty"] * skipped
                if v > new[j]:
                    new[j], ptr[j] = v, ("take", jp)
        best = new
        back.append(ptr)
    j = max(
        range(M + 1),
        key=lambda k: best[k] - S["skip_penalty"] * (M - k) if best[k] != NEG else NEG,
    )
    assign = [None] * len(units)
    for i in range(len(units) - 1, -1, -1):
        kind, jp = back[i][j]
        assign[i] = j - 1 if kind == "take" else None
        j = jp if kind == "take" else j
    return assign


def main():
    global ROOT, OUT
    ap = argparse.ArgumentParser(
        description="Split a narration recording into script paragraphs."
    )
    ap.add_argument("recording")
    ap.add_argument(
        "--project", default=".", help="project folder (default: the current folder)"
    )
    a = ap.parse_args()
    ROOT = Path(a.project).resolve()
    OUT = ROOT / "narration"
    if not (ROOT / "beats.md").exists():
        sys.exit(f"no beats.md in {ROOT}")
    takes = ROOT / "takes/takes.json"
    if takes.exists():
        S.update(json.loads(takes.read_text()).get("narration", {}))
    if not Path(S["whisper_model"]).exists():
        sys.exit(
            f"no whisper model at {S['whisper_model']} (set WHISPER_MODEL or narration.whisper_model)"
        )
    recording = Path(a.recording).resolve()
    paras = paragraphs()
    words = transcribe(recording)
    units = phrases(words)
    assign = align(units, paras)
    pauses = silences(recording)

    result, report, spans = {}, [], {}
    for pi, p in enumerate(paras):
        idx = [i for i, a in enumerate(assign) if a == pi]
        if not idx:
            report.append((p["id"], None))
            continue
        # The last take: the last phrase after a pause that opens like the paragraph.
        start, takes = idx[0], 1
        for i in idx[1:]:
            gap = units[i]["t0"] - units[i - 1]["t1"]
            like_script = overlap(units[i]["words"][:6], p["opening"]) >= 0.5
            like_first = overlap(units[i]["words"][:6], units[idx[0]]["words"][:6])
            # Whisper's word times often hide a pause, so a near-exact repeat of the
            # first take's opening counts as a restart even with no measured gap.
            if (
                gap >= S["restart_gap"] and (like_script or like_first >= 0.6)
            ) or like_first >= 0.8:
                start, takes = i, takes + 1
        take = [i for i in idx if i >= start]
        first, last = take[0], take[-1]
        prev_end = units[first - 1]["t1"] if first > 0 else 0.0
        next_start = (
            units[last + 1]["t0"] if last + 1 < len(units) else units[last]["t1"] + 1.0
        )
        t_in = max(prev_end, units[first]["t0"] - 0.25)
        t_out = min(next_start, units[last]["t1"] + 0.35)
        pin = snap_in(units[first]["t0"], pauses)
        if pin:
            t_in = max(pin[0], pin[1] - 0.2)
        spans[p["id"]] = (first, last, pin, next_start)
        heard = " ".join(units[i]["text"] for i in take)
        score = overlap(norm_words(heard), p["words"])
        result[p["id"]] = {
            "in": round(t_in, 2),
            "out": round(t_out, 2),
            "score": round(score, 2),
            "takes": takes,
            "heard": heard,
        }
        report.append((p["id"], result[p["id"]]))

    # The paragraph ends at the first real pause after its last word. A sigh or a
    # click in the gap after it stays out.
    for pid, (first, last, pin, next_start) in spans.items():
        pout = snap_out(units[last]["t1"], pauses)
        r = result[pid]
        if pout and r["in"] < pout[0] <= next_start:
            r["out"] = round(min(pout[1], pout[0] + 0.3, next_start), 2)
    # The first paragraph has no phrase before it, and the last has none after it.
    # Their edges come from runs of sound that reach speech level (a peak 24 dB over the
    # floor): silence before the first word, and a quieter click or breath after the
    # last word (stopping the recording), stay out.
    if spans:
        levels, floor = levels_db(recording)
        runs = []
        for k, lv in enumerate(levels):
            if lv > floor + S["speech_db"]:
                if (
                    runs and k - runs[-1][-1] <= 3
                ):  # a dip of 0.1 s inside a word joins the run
                    runs[-1].append(k)
                else:
                    runs.append([k])
        # Speech holds its level: 3 windows in a row (0.15 s) at speech peak. A key
        # press (starting the teleprompter) has single, separate spikes.
        loud = [lv > floor + S["speech_peak_db"] for lv in levels]
        speech = [
            run
            for run in runs
            if any(loud[k] and loud[k + 1] and loud[k + 2] for k in run[:-2])
        ]
        r = result[min(spans, key=lambda k: spans[k][0])]
        # A run shorter than 0.2 s is a click (starting the recording), not a word.
        onset = [run for run in speech if len(run) >= 4 and run[0] * 0.05 >= r["in"]]
        if onset and onset[0][0] * 0.05 < r["out"]:
            r["in"] = round(max(r["in"], onset[0][0] * 0.05 - 0.25), 2)
        r = result[max(spans, key=lambda k: spans[k][0])]
        tail = [run for run in speech if run[0] * 0.05 > r["in"]]
        if tail:
            r["out"] = round(
                min(len(levels) * 0.05, (tail[-1][-1] + 1) * 0.05 + 0.25), 2
            )

    # Word times inside each take, for captions (stitch.py times the script text by them).
    # The two-way check reads everything inside the cut, which is what the viewer hears,
    # including phrases that the alignment did not place.
    script = {p["id"]: p["text"] for p in paras}
    for pid, r in result.items():
        r["words"] = [
            [w["t0"], w["t1"], w["text"]]
            for w in words
            if r["in"] <= w["t0"] < r["out"]
        ]
        # The take's own phrases count too: whisper can time a first word before the cut.
        t0, t1 = units[spans[pid][0]]["t0"], units[spans[pid][1]]["t1"]
        said = [
            w["text"]
            for w in words
            if t0 <= w["t0"] <= t1 or r["in"] <= w["t0"] < r["out"]
        ]
        cover, dropped, added = compare(" ".join(said), script[pid])
        r.update(cover=round(cover, 2), dropped=dropped, added=added)

    aligned_count = 0
    if result and recording.exists() and ctc_align.available(S["ctc_model"]):
        align_wav = OUT / "align.wav"
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(recording),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    str(ctc_align.SR),
                    str(align_wav),
                ],
                check=True,
            )
            jobs = [
                {
                    "id": pid,
                    "in": r["in"],
                    "out": r["out"],
                    "text": script[pid],
                    "words": r["words"],
                    "elide": S.get("elide", []),
                }
                for pid, r in result.items()
            ]
            aligned = ctc_align.align_with_venv(align_wav, jobs, S["ctc_model"])
            for pid, res in aligned.items():
                if res.get("aligned_words"):
                    result[pid]["aligned_words"] = res["aligned_words"]
                    result[pid]["align_score"] = res.get("align_score", 0.0)
                    aligned_count += 1
                if res.get("cuts"):
                    result[pid]["cuts"] = res["cuts"]
        finally:
            if align_wav.exists():
                align_wav.unlink()

    if result and recording.exists() and second_opinion.available(S["parakeet_model"]):
        so_jobs = [
            {"id": pid, "in": r["in"], "out": r["out"]}
            for pid, r in result.items()
            if second_opinion.needs_second_opinion(
                r, script[pid], sentences, norm_words
            )
        ]
        if so_jobs:
            so_wav = OUT / "so.wav"
            try:
                subprocess.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-y",
                        "-i",
                        str(recording),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        str(so_wav),
                    ],
                    check=True,
                )
                opinions = second_opinion.transcribe_with_venv(
                    so_wav, so_jobs, S["parakeet_model"]
                )
                for pid, txt in opinions.items():
                    if txt:
                        result[pid]["second_opinion"] = txt
            finally:
                if so_wav.exists():
                    so_wav.unlink()

    unmatched = [u["text"] for u, a in zip(units, assign) if a is None]
    (OUT / "map.json").write_text(
        json.dumps(
            {
                "recording": str(recording.relative_to(ROOT))
                if recording.is_relative_to(ROOT)
                else str(recording),
                "paragraphs": result,
                "unmatched": unmatched,
                # The script as it was when the take was split, so cues.py can tell
                # when beats.md changed after the take.
                "script": {p["id"]: p["text"] for p in paras},
            },
            indent=2,
        )
    )
    print(f"{'id':5} {'in':>7} {'out':>7} {'len':>5} {'score':>5} {'cover':>5}  heard")
    for pid, r in report:
        if r is None:
            print(
                f"{pid:5} {'—':>7} {'—':>7} {'—':>5} {'—':>5} {'—':>5}  MISSING: no words matched this paragraph"
            )
            continue
        flag = "  LOW" if min(r["score"], r["cover"]) < 0.5 else ""
        flag += f"  (take {r['takes']})" if r["takes"] > 1 else ""
        print(
            f"{pid:5} {r['in']:7.2f} {r['out']:7.2f} {r['out'] - r['in']:5.1f} {r['score']:5.2f} {r['cover']:5.2f}  {r['heard'][:70]}{flag}"
        )
        for t in r["dropped"]:
            print(f"{'':37}DROPPED (in the script, not heard): {t[:70]}")
        for t in r["added"]:
            print(f"{'':37}ADDED (heard, not in the script): {t[:70]}")
        if r.get("second_opinion"):
            print(f"{'':37}2ND OP (Parakeet): {r['second_opinion'][:70]}")
    if unmatched:
        print(
            f"\nnot placed ({len(unmatched)} phrases): "
            + " | ".join(t[:40] for t in unmatched[:8])
        )
    if aligned_count:
        print(f"ctc-align: {aligned_count}/{len(result)} paragraphs timed")
    print(f"\n{OUT / 'map.json'}")


if __name__ == "__main__":
    main()
