#!/usr/bin/env python3
"""A mic check before the narration take.

    python3 mic_check.py <test recording> [--play]

Record about 10 s in OBS: 3 s of silence, then a few sentences at reading volume.
This script reports:
  - the levels: peak, speech level (95th percentile of 50 ms RMS windows), noise
    floor (10th percentile), and the distance between speech and floor,
  - the audio format of the recording (a lossy format is a warning),
  - the audio filters on each OBS audio source, read from the current scene
    collection (a noise-suppression filter is a warning).
--play plays the recording raw (ffplay), so you can hear it with no processing.

The limits come from the 2026-12-02 take: peak -14.4 dBFS (about 6 dB low), speech
-29 dBFS, floor -67 dBFS. Fix each warning before the take: after the take, it
cannot be fixed.
"""

import argparse
import configparser
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import narration

PEAK_HIGH = -3.0  # a peak over this can clip on a louder word
PEAK_LOW = -12.0  # the target is -10 to -6 dBFS on the OBS meter
DISTANCE_MIN = 30.0  # speech over the noise floor, in dB
LOSSY = {"aac", "mp3", "opus", "vorbis", "ac3"}
OBS_DIRS = [
    Path.home() / "Library/Application Support/obs-studio",
    Path.home() / ".config/obs-studio",
]


def peak_db(recording):
    out = subprocess.run(
        [
            "ffmpeg",
            "-i",
            str(recording),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    ).stderr
    m = re.search(r"max_volume: (-?[\d.]+) dB", out)
    return float(m.group(1)) if m else None


def audio_format(recording):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name,sample_rate,channels",
            "-of",
            "json",
            str(recording),
        ],
        capture_output=True,
        text=True,
    ).stdout
    streams = json.loads(out or "{}").get("streams", [])
    return streams[0] if streams else None


def obs_filters():
    """[(source name, [filter ids])] for the audio sources of the current scene
    collection, or None if OBS settings are not found."""
    for d in OBS_DIRS:
        ini = d / "user.ini"
        if not ini.exists():
            ini = d / "global.ini"
        if not ini.exists():
            continue
        cfg = configparser.ConfigParser(strict=False, interpolation=None)
        cfg.read(ini)
        name = cfg.get("Basic", "SceneCollectionFile", fallback=None)
        name = (
            name.removesuffix(".json") if name else None
        )  # newer OBS keeps the suffix
        scenes = d / "basic/scenes" / f"{name}.json" if name else None
        if not scenes or not scenes.exists():
            continue
        data = json.loads(scenes.read_text())
        found = []
        for s in data.get("sources", []):
            if "audio" in s.get("id", "") or "input_capture" in s.get("id", ""):
                found.append(
                    (s.get("name"), [f.get("id", "") for f in s.get("filters", [])])
                )
        return scenes, found
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("recording")
    ap.add_argument("--play", action="store_true", help="play the recording raw")
    a = ap.parse_args()
    rec = Path(a.recording).resolve()
    if not rec.exists():
        sys.exit(f"no file {rec}")
    warn = []

    narration.OUT = Path(tempfile.mkdtemp())
    levels, floor = narration.levels_db(rec)
    speech = sorted(levels)[int(len(levels) * 0.95)]
    peak = peak_db(rec)
    print(f"peak       {peak:6.1f} dBFS   (target -10 to -6)")
    print(f"speech     {speech:6.1f} dBFS   (95th percentile, 50 ms RMS)")
    print(f"floor      {floor:6.1f} dBFS   (10th percentile)")
    print(
        f"distance   {speech - floor:6.1f} dB     (speech over floor, {DISTANCE_MIN:.0f} or more)"
    )
    if peak is not None and peak > PEAK_HIGH:
        warn.append(
            f"the peak is {peak:.1f} dBFS: lower the mixer gain, or a loud word clips"
        )
    if peak is not None and peak < PEAK_LOW:
        warn.append(
            f"the peak is {peak:.1f} dBFS: raise the mixer gain by about {-8 - peak:.0f} dB"
        )
    if speech - floor < DISTANCE_MIN:
        warn.append(
            "the room noise is close to the speech: move closer to the mic, or quiet the room"
        )

    fmt = audio_format(rec)
    if fmt:
        print(
            f"format     {fmt['codec_name']}, {fmt['sample_rate']} Hz, {fmt['channels']} ch"
        )
        if fmt["codec_name"] in LOSSY:
            warn.append(
                f"the audio is {fmt['codec_name']} (lossy). The cleanup raises a quiet voice by "
                "15 dB or more, and that can make codec artifacts audible. In OBS, set "
                "Output > Recording > Audio Encoder to FFmpeg PCM (advanced output mode)"
            )

    obs = obs_filters()
    if obs is None:
        print("obs        settings not found: check the mic's audio filters by hand")
    else:
        scenes, sources = obs
        print(f"obs        {scenes.name}")
        for name, filters in sources:
            print(f"  {name}: {', '.join(filters) or 'no filters'}")
            for f in filters:
                if "noise" in f:
                    warn.append(
                        f"OBS source '{name}' has a noise filter ({f}): turn it off"
                    )

    for w in warn:
        print(f"WARNING: {w}")
    if not warn:
        print("mic check OK")
    if a.play:
        subprocess.run(["ffplay", "-v", "error", "-nodisp", "-autoexit", str(rec)])


if __name__ == "__main__":
    main()
