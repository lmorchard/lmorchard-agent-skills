#!/usr/bin/env python3
"""Generate a stand-in TTS narration track and map from beats.md using macOS `say`.

    python3 scratch.py [--project DIR] [--voice Samantha] [--rate 168] [--still PATH]

Writes narration/scratch.wav (or narration/scratch.mkv when a still portrait image
is given or found at assets/scratch-head.png) and narration/scratch-map.json.
Use with `stitch.py --scratch` (or `make scratch`) to preview pacing and captions
before recording a real take.
"""

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import beatsheet


def wav_duration(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", default=".", help="project folder (default: cwd)")
    ap.add_argument(
        "--voice", default="Daniel", help="macOS say voice (default: Daniel)"
    )
    ap.add_argument(
        "--rate",
        type=int,
        default=None,
        help="speaking rate in WPM (default: takes.json narration.wpm or 168)",
    )
    ap.add_argument(
        "--still",
        default=None,
        help="optional portrait image for talking-head / PIP stand-in",
    )
    a = ap.parse_args()

    root = Path(a.project).resolve()
    beats_file = root / "beats.md"
    if not beats_file.exists():
        sys.exit(f"no beats.md in {root}")

    rate = a.rate
    takes_file = root / "takes/takes.json"
    if rate is None and takes_file.exists():
        rate = json.loads(takes_file.read_text()).get("narration", {}).get("wpm", 168)
    rate = rate or 168

    still = Path(a.still) if a.still else (root / "assets/scratch-head.png")
    if not still.is_absolute():
        still = root / still
    has_still = still.exists()

    _, paras = beatsheet.parse(beats_file)
    out_dir = root / "narration"
    out_dir.mkdir(exist_ok=True)

    gap = 0.5
    clock = 0.0
    paragraphs = {}
    script = {}

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        gap_wav = tmp / "gap.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-t",
                str(gap),
                "-i",
                "anullsrc=r=48000:cl=stereo",
                "-c:a",
                "pcm_s16le",
                str(gap_wav),
            ],
            check=True,
        )
        concat_parts = []
        for i, p in enumerate(paras):
            aiff = tmp / f"p{i:03d}.aiff"
            wav = tmp / f"p{i:03d}.wav"
            subprocess.run(
                ["say", "-v", a.voice, "-r", str(rate), "-o", str(aiff), p["text"]],
                check=True,
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(aiff),
                    "-ac",
                    "2",
                    "-ar",
                    "48000",
                    "-c:a",
                    "pcm_s16le",
                    str(wav),
                ],
                check=True,
            )
            dur = wav_duration(wav)
            t_in = round(clock, 2)
            t_out = round(clock + dur, 2)
            ws = p["text"].split()
            step = dur / max(1, len(ws))
            word_times = [
                [round(t_in + k * step, 3), round(t_in + (k + 1) * step, 3), w]
                for k, w in enumerate(ws)
            ]
            paragraphs[p["id"]] = {
                "in": t_in,
                "out": t_out,
                "score": 1.0,
                "cover": 1.0,
                "takes": 1,
                "heard": p["text"],
                "words": word_times,
                "dropped": [],
                "added": [],
            }
            script[p["id"]] = p["text"]
            concat_parts.append(wav)
            concat_parts.append(gap_wav)
            clock += dur + gap

        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{w}'\n" for w in concat_parts))
        scratch_wav = out_dir / "scratch.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(lst),
                "-c",
                "copy",
                str(scratch_wav),
            ],
            check=True,
        )

    rec_path = scratch_wav
    if has_still:
        scratch_mkv = out_dir / "scratch.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-framerate",
                "30",
                "-loop",
                "1",
                "-i",
                str(still),
                "-i",
                str(scratch_wav),
                "-shortest",
                "-c:v",
                "libx264",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "copy",
                str(scratch_mkv),
            ],
            check=True,
        )
        rec_path = scratch_mkv

    map_file = out_dir / "scratch-map.json"
    map_file.write_text(
        json.dumps(
            {
                "recording": str(rec_path.relative_to(root)),
                "paragraphs": paragraphs,
                "unmatched": [],
                "script": script,
            },
            indent=2,
        )
    )
    print(
        f"{rec_path}  ({clock:.1f}s, {len(paras)} paragraphs, voice={a.voice}@{rate}wpm)"
    )
    print(map_file)


if __name__ == "__main__":
    main()
