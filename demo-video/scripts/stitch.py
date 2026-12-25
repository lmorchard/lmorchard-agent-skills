#!/usr/bin/env python3
"""Preview cut from takes/takes.json, timed to the narration when there is one.

    python3 stitch.py [--project DIR] [--theme light|dark] [--beat <beat_id>] [--no-narration]
                      [--no-loudnorm] [--no-music]

Run it from the project folder (or pass --project). Tuning values come from takes.json:
"timing", "audio", "pip" and "music" blocks over the defaults below.

Each shot is a list of segments. A segment with "cue": "<paragraph id>" starts a
group that runs until the next cue. When narration/map.json (from narration.py)
has that paragraph, the group plays the paragraph's audio, and the segment marked
"stretch" grows or shrinks so the picture lasts as long as the voice. Without a
map (or with --no-narration), the voice time is estimated from the paragraph's word
count at "narration.wpm" (shown as ~ in the report). A stretch segment with no
paragraph keeps its "duration". The cues are checked against beats.md first (cues.py).

PIP beats get a circle camera inset from the narration recording ("pip" in
takes.json: crop, size, margin, hold_opacity, fade). Between paragraphs its last
frame holds at hold_opacity; "pip.ring" puts an image under the circle. Talking-head
segments show the camera full frame, or inside "talking_head" {frame, box}. A shot's
"tag" slides a transparent image in on its first group (the name tag).
Writes out/preview-NN.mp4 (or out/<beat>-NN.mp4, a new number each build) and prints, per group, voice length,
fixed picture length and hold, so a picture that runs longer than the voice shows up.
With a narration take, it also writes captions from the beats.md text: out/<name>.srt,
out/<name>.vtt, and a soft subtitle track inside the .mp4 (captions.py).
"""

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import align
import beatsheet
import captions
import cues

CUT_FADE = 0.015


def keeps_for(p):
    return (
        align.keep_spans(p["in"], p["out"], p["cuts"])
        if p.get("cuts")
        else [(p["in"], p["out"])]
    )


def keeps_voice_len(keeps):
    if len(keeps) == 1:
        return keeps[0][1] - keeps[0][0]
    fades = sum(min(CUT_FADE, (b - a) * 0.4) for a, b in keeps[1:])
    return sum(b - a for a, b in keeps) - fades


def keeps_audio_filter(keeps, voice, total):
    if len(keeps) == 1:
        return f"[1:a]atrim=0:{voice:.3f},aresample=48000,apad,atrim=0:{total:.3f}[a]"
    k_min = keeps[0][0]
    n = len(keeps)
    splits = "".join(f"[ak{i}]" for i in range(n))
    parts = [f"[1:a]asplit={n}{splits}"]
    for i, (a, b) in enumerate(keeps):
        parts.append(
            f"[ak{i}]atrim=start={a - k_min:.3f}:end={b - k_min:.3f},asetpts=PTS-STARTPTS[as{i}]"
        )
    cur = "[as0]"
    for i in range(1, n):
        d = min(CUT_FADE, (keeps[i][1] - keeps[i][0]) * 0.4)
        nxt = "[am]" if i == n - 1 else f"[ax{i}]"
        parts.append(f"{cur}[as{i}]acrossfade=d={d:.3f}:c1=tri:c2=tri{nxt}")
        cur = nxt
    parts.append(f"[am]aresample=48000,apad,atrim=0:{total:.3f}[a]")
    return ";".join(parts)


def keeps_video_filter(keeps, live):
    """Returns (prefix_chains_with_semicolon_or_empty, input_pad, trim_prefix)."""
    if not keeps or len(keeps) == 1:
        return "", "[1:v]", f"trim=duration={live:.3f},"
    k_min = keeps[0][0]
    tail_ext = max(0.0, live - keeps_voice_len(keeps))
    n = len(keeps)
    splits = "".join(f"[vk{i}]" for i in range(n))
    parts = [f"[1:v]split={n}{splits}"]
    ins = []
    for i, (a, b) in enumerate(keeps):
        end = b + (tail_ext if i == n - 1 else 0.0)
        parts.append(
            f"[vk{i}]trim=start={a - k_min:.3f}:end={end - k_min:.3f},setpts=PTS-STARTPTS[vs{i}]"
        )
        ins.append(f"[vs{i}]")
    parts.append(f"{''.join(ins)}concat=n={n}:v=1:a=0[vk]")
    return ";".join(parts) + ";", "[vk]", ""


ROOT = Path.cwd()  # the project folder; main() sets it

# Tuning defaults. A project overrides them in takes.json: "timing", "audio", "pip".
TIMING = {
    "tail": 0.6,  # breath after each paragraph
    "end_live": 0.2,  # live video after the last word of a shot that fades out
    "min_hold": 0.5,  # shortest stretch segment
    "slate": "0x1e1e2e",  # background for letterboxing and placeholders
}
AUDIO = {
    "loudness": -14.0,  # target integrated loudness, LUFS (YouTube plays at -14)
    # Noise reduction runs before the compressor (which would raise the room noise too):
    # an 80 Hz high-pass for rumble, a light FFT denoiser (nr 12 sounded watery under the
    # voice), then a gate that lowers the gaps between words by up to 12 dB. The gate opens
    # at about -48 dB: over a quiet room's noise (about -62 dB), under speech (about -30 dB).
    "denoise": "highpass=f=80,afftdn=nr=6:nf=-55:tn=1,agate=threshold=0.004:range=0.25:ratio=3:attack=10:release=250",
    # The compressor narrows the gap between loud and soft words, so the voice can sit
    # louder before its peaks reach the limit.
    "compress": "acompressor=threshold=-30dB:ratio=3:attack=5:release=120:makeup=1",
}
PIP_DEFAULTS = {
    "crop": [840, 840, 440, 240],
    "size": 360,
    "margin": 40,
    "opacity": 1.0,
    "hold_opacity": 0.3,
    "fade": 0.4,
    "dip_min": 2.0,
}
SLATE, TAIL, END_LIVE, MIN_HOLD, LOUDNESS, VOICE_CHAIN = (
    TIMING["slate"],
    TIMING["tail"],
    TIMING["end_live"],
    TIMING["min_hold"],
    AUDIO["loudness"],
    "",
)


def configure(takes):
    """Apply the project's "timing" and "audio" blocks over the defaults."""
    global SLATE, TAIL, END_LIVE, MIN_HOLD, LOUDNESS, VOICE_CHAIN
    t = {**TIMING, **takes.get("timing", {})}
    au = {**AUDIO, **takes.get("audio", {})}
    SLATE, TAIL, END_LIVE, MIN_HOLD = (
        t["slate"],
        t["tail"],
        t["end_live"],
        t["min_hold"],
    )
    LOUDNESS = float(au["loudness"])
    VOICE_CHAIN = "".join(f"{f}," for f in (au["denoise"], au["compress"]) if f)


def run(args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def probe(path, entries, stream=None):
    args = ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0"]
    if stream:
        args += ["-select_streams", stream]
    return subprocess.run(
        args + [str(path)], capture_output=True, text=True, check=True
    ).stdout.strip()


def length(path):
    return float(probe(path, "format=duration"))


def vf(fps, w, h):
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={SLATE},fps={fps},format=yuv420p"


def enc(fps, w, h, duration, pre=""):
    return [
        "-vf",
        pre + vf(fps, w, h),
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "20",
        "-preset",
        "veryfast",
        "-t",
        f"{duration:.3f}",
    ]


def clip_path(seg, theme):
    src = ROOT / seg["source"].replace("{theme}", "-dark" if theme == "dark" else "")
    if not src.exists():
        sys.exit(f"missing clip: {src}")
    return src


def fixed_length(seg):
    if "in" in seg:
        return (seg["out"] - seg["in"]) / seg.get("speed", 1)
    return 0.0 if seg.get("stretch") else seg["duration"]


VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


def resolve_backdrop(seg, ctx):
    if seg.get("talking_head") and ctx.get("frame"):
        return {
            "file": ctx["frame"]["frame"],
            "box": ctx["frame"]["box"],
            "frame": ctx["frame"].get("overlay"),
        }
    return ctx.get("backdrop")


def backdrop_input(bd, dur, ctx):
    fps, w, h = ctx["fps"], ctx["w"], ctx["h"]
    bg_path = ROOT / bd["file"]
    if bg_path.suffix.lower() in VIDEO_EXTS:
        durs = ctx.setdefault("bg_durs", {})
        if bg_path not in durs:
            durs[bg_path] = length(bg_path)
        bg_dur = durs[bg_path]
        bg_t = ctx.get("bg_t", 0.0) % bg_dur
        loops = max(0, math.ceil((bg_t + dur + 0.2) / bg_dur) - 1)
        return (
            ["-stream_loop", str(loops), "-i", str(bg_path)],
            f"[0:v]trim=start={bg_t:.3f}:duration={dur + 0.2:.3f},setpts=PTS-STARTPTS,scale={w}:{h},fps={fps}[bg]",
        )
    return (
        ["-framerate", str(fps), "-loop", "1", "-i", str(bg_path)],
        f"[0:v]scale={w}:{h},fps={fps}[bg]",
    )


def render(seg, dur, ctx, dest):
    fps, w, h, theme, narr = ctx["fps"], ctx["w"], ctx["h"], ctx["theme"], ctx["narr"]
    bd = resolve_backdrop(seg, ctx)
    if bd:
        bx, by, bw, bh = bd.get("box", [0, 0, w, h])
        bg_args, bg_flt = backdrop_input(bd, dur, ctx)
        fit = f"scale={bw}:{bh}:force_original_aspect_ratio=decrease,pad={bw}:{bh}:(ow-iw)/2:(oh-ih)/2:color={SLATE},fps={fps}"
        if seg.get("talking_head") and narr and narr["video"]:
            live = min(dur, narr["live"])
            fg_args = ["-ss", f"{narr['in']:.3f}", "-i", str(narr["file"])]
            vpre, vpad, vtrim = keeps_video_filter(narr.get("keeps"), live)
            fg_flt = f"{vpre}{vpad}{vtrim}tpad=stop_mode=clone:stop_duration={dur - live + 0.1:.3f},{fit}[fg]"
        elif "placeholder" in seg or seg.get("talking_head"):
            fg_args = ["-f", "lavfi", "-i", f"color=c={SLATE}:s={bw}x{bh}:r={fps}"]
            fg_flt = f"[1:v]fps={fps}[fg]"
        elif "image" in seg:
            fg_args = [
                "-framerate",
                str(fps),
                "-loop",
                "1",
                "-i",
                str(ROOT / seg["image"]),
            ]
            fg_flt = f"[1:v]{fit}[fg]"
        elif "freeze_at" in seg:
            still = dest.with_suffix(".png")
            run(
                [
                    "-ss",
                    str(seg["freeze_at"]),
                    "-i",
                    str(clip_path(seg, theme)),
                    "-frames:v",
                    "1",
                    str(still),
                ]
            )
            fg_args = ["-framerate", str(fps), "-loop", "1", "-i", str(still)]
            fg_flt = f"[1:v]{fit}[fg]"
        else:
            speed = seg.get("speed", 1)
            pre = f"setpts=PTS/{speed}," if speed != 1 else ""
            fg_args = ["-ss", str(seg["in"]), "-i", str(clip_path(seg, theme))]
            fg_flt = f"[1:v]{pre}{fit},tpad=stop_mode=clone:stop_duration=0.2[fg]"
        ovr_args = []
        if bd.get("frame"):
            ovr_args = [
                "-framerate",
                str(fps),
                "-loop",
                "1",
                "-i",
                str(ROOT / bd["frame"]),
            ]
            comp = f"{bg_flt};{fg_flt};[bg][fg]overlay={bx}:{by}:eof_action=repeat[bf];[2:v]format=rgba[ovr];[bf][ovr]overlay=0:0:eof_action=repeat,format=yuv420p[v]"
        else:
            comp = f"{bg_flt};{fg_flt};[bg][fg]overlay={bx}:{by}:eof_action=repeat,format=yuv420p[v]"
        run(
            [
                *bg_args,
                *fg_args,
                *ovr_args,
                "-filter_complex",
                comp,
                "-map",
                "[v]",
                "-an",
                "-c:v",
                "libx264",
                "-crf",
                "20",
                "-preset",
                "veryfast",
                "-t",
                f"{dur:.3f}",
                str(dest),
            ]
        )
        return
    if seg.get("talking_head") and narr and narr["video"]:
        live = min(dur, narr["live"])  # then freeze, so a shot's end hold is still
        keeps = narr.get("keeps")
        if keeps and len(keeps) > 1:
            vpre, vpad, _ = keeps_video_filter(keeps, live)
            run(
                [
                    "-ss",
                    f"{narr['in']:.3f}",
                    "-i",
                    str(narr["file"]),
                    "-filter_complex",
                    f"{vpre}{vpad}tpad=stop_mode=clone:stop_duration={dur - live + 0.1:.3f},{vf(fps, w, h)}[v]",
                    "-map",
                    "[v]",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "20",
                    "-preset",
                    "veryfast",
                    "-t",
                    f"{dur:.3f}",
                    str(dest),
                ]
            )
        else:
            pre = f"trim=duration={live:.3f},tpad=stop_mode=clone:stop_duration={dur - live + 0.1:.3f},"
            run(
                [
                    "-ss",
                    f"{narr['in']:.3f}",
                    "-i",
                    str(narr["file"]),
                    *enc(fps, w, h, dur, pre),
                    str(dest),
                ]
            )
    elif "placeholder" in seg or seg.get("talking_head"):
        run(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c={SLATE}:s={w}x{h}:r={fps}",
                *enc(fps, w, h, dur),
                str(dest),
            ]
        )
    elif "image" in seg:
        run(
            [
                "-loop",
                "1",
                "-i",
                str(ROOT / seg["image"]),
                *enc(fps, w, h, dur),
                str(dest),
            ]
        )
    elif "freeze_at" in seg:
        still = dest.with_suffix(".png")
        run(
            [
                "-ss",
                str(seg["freeze_at"]),
                "-i",
                str(clip_path(seg, theme)),
                "-frames:v",
                "1",
                str(still),
            ]
        )
        run(["-loop", "1", "-i", str(still), *enc(fps, w, h, dur), str(dest)])
    else:
        speed = seg.get("speed", 1)
        pre = f"setpts=PTS/{speed}," if speed != 1 else ""
        run(
            [
                "-ss",
                str(seg["in"]),
                "-i",
                str(clip_path(seg, theme)),
                *enc(fps, w, h, dur, pre),
                str(dest),
            ]
        )


def circle_mask(size, dest):
    r = size / 2
    run(
        [
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={size}x{size},format=gray",
            "-vf",
            f"geq=lum='255*clip(({r - 1}-hypot(X-{r},Y-{r}))/2\\,0\\,1)'",
            "-frames:v",
            "1",
            str(dest),
        ]
    )


def pip_filter(pip, voice, total, first, last, dip, fade_in, corner="br", keeps=None):
    """Circle camera inset. While the voice plays it is at "opacity". With "dip", its
    last frame then holds at hold_opacity; without it the camera stays live and full
    to the group's end (a short gap, which the shot's crossfade covers). It fades fully
    in at the start of a beat and fully out at the end. "fade_in" raises it from hold
    opacity at the group's start (after a group that dipped)."""
    cw, ch, cx, cy = pip["crop"]
    size, m, f, hold = pip["size"], pip["margin"], pip["fade"], pip["hold_opacity"]
    half = f"[h0]colorchannelmixer=aa={hold}"
    if first:
        half += f",fade=t=in:st=0:d={f}:alpha=1"
    if last:
        half += f",fade=t=out:st={max(0, total - f):.3f}:d={f}:alpha=1"
    # The full layer sits on the hold layer; this alpha makes the two together equal "opacity".
    top = 1 - (1 - pip["opacity"]) / (1 - hold) if hold < 1 else 1.0
    full = f"[f0]colorchannelmixer=aa={top:.3f}"
    if fade_in or first:
        full += f",fade=t=in:st=0:d={f}:alpha=1"
    if dip:
        full += f",fade=t=out:st={voice:.3f}:d={f}:alpha=1"
    live = voice if dip else total
    vpre, vpad, _ = keeps_video_filter(keeps, live)
    # A ring (input 3, a square image wider than the circle) sits under the circle, so
    # it fades with it. Its extra width each side moves the inset by the same amount.
    pad = pip.get("ring_pad", 0) if pip.get("ring") else 0
    d = m - pad
    x = str(d) if corner in ("tl", "bl") else f"W-w-{d}"
    y = str(d) if corner in ("tl", "tr") else f"H-h-{d}"
    pos = f"x={x}:y={y}"
    circle = "[c][m]alphamerge"
    if pad:
        circle += f"[cm];[3:v]format=rgba[r];[r][cm]overlay={pad}:{pad}"
    return (
        f"{vpre}{vpad}crop={cw}:{ch}:{cx}:{cy},scale={size}:{size},fps=60,"
        f"tpad=stop_mode=clone:stop_duration={max(0.0, total - live) + 0.5:.3f},format=rgba[c];"
        f"[2:v]format=gray,scale={size}:{size}[m];{circle},split[h0][f0];"
        f"{half}[half];{full}[full];[0:v][half]overlay={pos}:eof_action=repeat[t1];[t1][full]overlay={pos}:eof_action=repeat[v]"
    )


def join_shot(shot, shot_parts, tmp, n):
    """One shot's groups as one file. With "crossfade" (seconds), each join is a
    dissolve with blended sound, which hides the jump cut between paragraphs."""
    d = shot.get("crossfade")
    if not d or len(shot_parts) < 2:
        lst = tmp / f"s{n:04d}.txt"
        lst.write_text("".join(f"file '{p}'\n" for p, _ in shot_parts))
        out = tmp / f"shot{n:04d}.mkv"
        run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
        return out
    args, chain, v, a, offset = [], [], "[0:v]", "[0:a]", 0.0
    for i, (p, total) in enumerate(shot_parts):
        args += ["-i", str(p)]
        if i == 0:
            offset = total - d
            continue
        chain.append(
            f"{v}[{i}:v]xfade=transition=fade:duration={d}:offset={offset:.3f}[v{i}]"
        )
        chain.append(f"{a}[{i}:a]acrossfade=d={d}[a{i}]")
        v, a = f"[v{i}]", f"[a{i}]"
        offset += total - d
    out = tmp / f"shot{n:04d}.mkv"
    run(
        [
            *args,
            "-filter_complex",
            ";".join(chain),
            "-map",
            v,
            "-map",
            a,
            "-c:v",
            "libx264",
            "-crf",
            "20",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "pcm_s16le",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(out),
        ]
    )
    return out


def loudnorm(src, dest, target, compress=True):
    """Compress the speech, measure its loudness (EBU R128), then apply one fixed gain
    to reach target, with a fast limiter for the few peaks that pass -1.5 dBFS. One gain
    for the whole cut keeps the level steady (loudnorm's own dynamic mode, which it
    falls back to when the gain is large, ramps the level up over the first seconds).
    The video stream is copied. Returns the measured loudness before the gain."""
    pre = VOICE_CHAIN if compress else ""
    res = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(src),
            "-vn",
            "-af",
            f"{pre}loudnorm=print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    err = res.stderr
    measured = float(json.loads(err[err.rindex("{") : err.rindex("}") + 1])["input_i"])
    aac = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    pcm = ["-c:a", "pcm_s16le", "-ac", "2", "-ar", "48000"]
    acodec = aac if dest.suffix == ".mp4" else pcm
    if not math.isfinite(measured):
        copy_a = aac if dest.suffix == ".mp4" else ["-c:a", "copy"]
        run(["-i", str(src), "-c:v", "copy", *copy_a, str(dest)])
        return measured
    gain = target - measured
    run(
        [
            "-i",
            str(src),
            "-c:v",
            "copy",
            "-af",
            f"{pre}volume={gain:.2f}dB,alimiter=limit=0.84:attack=2:release=60:level=disabled",
            *acodec,
            str(dest),
        ]
    )
    return measured


def mix_music(src, dest, music, total, spans):
    """A music bed under the voice. It plays at level_db (gain on the file) and fades
    in and out. During each narration span (start, end in output seconds) it drops by
    duck_db, with a ramp of duck_ramp seconds on each side."""
    lvl, fin, fout = (
        music.get("level_db", -10),
        music.get("fade_in", 1.5),
        music.get("fade_out", 4.0),
    )
    duck, r = music.get("duck_db", 18), music.get("duck_ramp", 0.4)
    # 1 inside a span, 0 well outside, a linear ramp between; the deepest span wins.
    terms = [
        f"min(clip((t-{a - r:.3f})/{r},0,1),clip(({b + r:.3f}-t)/{r},0,1))"
        for a, b in spans
    ]
    inside = terms[0] if terms else "0"
    for t in terms[1:]:
        inside = f"max({inside},{t})"
    gain = f"pow(10,({lvl}-{duck}*{inside})/20)"
    flt = (
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.3f},"
        f"volume='{gain}':eval=frame,"
        f"afade=t=in:st=0:d={fin},afade=t=out:st={max(0, total - fout):.3f}:d={fout}[m];"
        f"[0:a][m]amix=inputs=2:normalize=0:duration=first[a]"
    )
    run(
        [
            "-i",
            str(src),
            "-i",
            str(ROOT / music["file"]),
            "-filter_complex",
            flt,
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "pcm_s16le",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(dest),
        ]
    )


def groups(shot):
    out = []
    for seg in shot["segments"]:
        if seg.get("cue") or not out:
            out.append({"cue": seg.get("cue"), "segments": []})
        out[-1]["segments"].append(seg)
    return out


def main():
    global ROOT
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--project", default=".")
    ROOT = Path(pre.parse_known_args()[0].project).resolve()
    takes_file = ROOT / "takes/takes.json"
    if not takes_file.exists():
        sys.exit(f"no takes/takes.json in {ROOT}")
    takes = json.loads(takes_file.read_text())
    configure(takes)
    ap = argparse.ArgumentParser(description="Preview cut from takes/takes.json.")
    ap.add_argument(
        "--project", default=".", help="project folder (default: the current folder)"
    )
    ap.add_argument(
        "--theme",
        choices=["light", "dark"],
        default=takes.get("theme", takes.get("report_theme", "light")),
    )
    ap.add_argument("--beat", help="render one beat only")
    ap.add_argument(
        "--no-loudnorm", action="store_true", help="keep the recording's own level"
    )
    ap.add_argument("--no-music", action="store_true", help="leave out the music bed")
    ap.add_argument(
        "--no-narration", action="store_true", help="ignore narration/map.json"
    )
    ap.add_argument(
        "--scratch",
        action="store_true",
        help="use narration/scratch-map.json (TTS stand-in)",
    )
    a = ap.parse_args()
    fps, (w, h) = takes["fps"], takes["resolution"]
    shots = [s for s in takes["shots"] if not a.beat or s["beat_id"] == a.beat]
    if not shots:
        sys.exit(f"no beat {a.beat}")

    nmap, rec, rec_video = {}, None, False
    map_file = ROOT / (
        "narration/scratch-map.json" if a.scratch else "narration/map.json"
    )
    if map_file.exists() and not a.no_narration:
        m = json.loads(map_file.read_text())
        nmap, rec = m["paragraphs"], (ROOT / m["recording"])
        rec_video = bool(probe(rec, "stream=codec_type", "v:0"))
        kind = "scratch" if a.scratch else "narration"
        print(
            f"{kind}: {rec.name} ({len(nmap)} paragraphs){'' if rec_video else ', audio only'}"
        )

    # The beat sheet: check the cues, and estimate voice time for paragraphs with no take.
    est, texts = {}, {}
    if (ROOT / "beats.md").exists():
        _, paras = beatsheet.parse(ROOT / "beats.md")
        errors, warnings = cues.problems(ROOT, takes, paras)
        for line in warnings:
            print(f"WARNING: {line}")
        for line in errors:
            print(f"ERROR: {line}")
        if errors:
            print("(run cues.py check, or cues.py sync after a script edit)")
        rate = cues.wpm(takes)
        est = {p["id"]: cues.estimate(p["text"], rate) for p in paras}
        texts = {p["id"]: p["text"] for p in paras}

    pip_cfg = {**PIP_DEFAULTS, **takes.get("pip", {})}
    out_dir = ROOT / "out"
    out_dir.mkdir(exist_ok=True)
    print(f"{'group':38s} {'voice':>6} {'fixed':>6} {'hold':>6} {'total':>6}")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts, n, bg_durs = [], 0, {}
        spans, clock = (
            [],
            0.0,
        )  # narration spans on the output timeline, for music ducking
        caps = []  # (start, end, text) on the output timeline
        mask = tmp / "mask.png"
        circle_mask(pip_cfg["size"], mask)
        for shot in shots:
            gs = groups(shot)
            shot_parts, prev_dip = [], False
            for gi, g in enumerate(gs):
                p = nmap.get(g["cue"]) if g["cue"] else None
                keeps = keeps_for(p) if p else None
                voice = keeps_voice_len(keeps) if keeps else 0.0
                fixed = sum(fixed_length(s) for s in g["segments"])
                stretch = [s for s in g["segments"] if s.get("stretch")]
                # A shot's fade_out starts right after the last word (live for END_LIVE, then frozen).
                ends_shot = p and gi == len(gs) - 1 and shot.get("fade_out")
                end_hold = (
                    max(0.0, shot["fade_out"] + END_LIVE - TAIL) if ends_shot else 0
                )
                # No take for this paragraph: time the picture to the word-count estimate.
                guess = est.get(g["cue"]) if g["cue"] and not p else None
                if p and stretch:
                    hold = max(MIN_HOLD, voice + TAIL + end_hold - fixed)
                elif guess and stretch:
                    hold = max(MIN_HOLD, guess + TAIL - fixed)
                else:
                    hold = sum(s.get("duration", 0) for s in stretch)
                total = fixed + hold
                label = f"{shot['beat_id'][:30]} {g['cue'] or ''}"
                warn = (
                    "  picture longer than voice" if p and voice + TAIL < fixed else ""
                )
                if guess:
                    warn = "  picture longer than voice" if guess + TAIL < fixed else ""
                    vtxt = f"~{guess:5.1f}"
                else:
                    vtxt = f"{voice:6.1f}"
                print(f"{label:38s} {vtxt} {fixed:6.1f} {hold:6.1f} {total:6.1f}{warn}")

                narr = (
                    {
                        "file": rec,
                        "in": keeps[0][0],
                        "keeps": keeps,
                        "len": voice,
                        "video": rec_video,
                        "live": voice + (END_LIVE if ends_shot else TAIL),
                    }
                    if p
                    else None
                )
                g_start = (
                    clock
                    + sum(t for _, t in shot_parts)
                    - len(shot_parts) * (shot.get("crossfade") or 0)
                )
                bd = takes.get("backdrop")
                use_bd = (
                    bd
                    if (bd and shot.get("backdrop", shot["slot_type"] != "title"))
                    else None
                )
                ctx = {
                    "fps": fps,
                    "w": w,
                    "h": h,
                    "theme": a.theme,
                    "narr": narr,
                    "frame": takes.get("talking_head", {}).get("frame")
                    and takes["talking_head"],
                    "backdrop": use_bd,
                    "bg_durs": bg_durs,
                    "bg_t": g_start,
                }
                vids = []
                for seg in g["segments"]:
                    dur = hold if seg.get("stretch") else fixed_length(seg)
                    if dur <= 0:
                        continue
                    dest = tmp / f"v{n:04d}.mp4"
                    n += 1
                    render(seg, dur, ctx, dest)
                    ctx["bg_t"] += dur
                    vids.append(dest)
                lst = tmp / f"l{n:04d}.txt"
                lst.write_text("".join(f"file '{v}'\n" for v in vids))
                gvid = tmp / f"g{n:04d}.mp4"
                run(
                    [
                        "-f",
                        "concat",
                        "-safe",
                        "0",
                        "-i",
                        str(lst),
                        "-c",
                        "copy",
                        str(gvid),
                    ]
                )

                # Audio (the paragraph, or silence) and the PIP inset, for the whole group.
                part = tmp / f"p{n:04d}.mkv"
                args = ["-i", str(gvid)]
                pip = p and rec_video and shot["slot_type"].startswith("pip_")
                # A short gap after the voice keeps the PIP live and full (no dip to hold opacity).
                dip = pip and (
                    total - voice >= pip_cfg["dip_min"] or not shot.get("crossfade")
                )
                if p:
                    clip_span = (keeps[-1][1] - keeps[0][0]) + max(
                        0.0, (total - voice) if (pip and not dip) else 0.0
                    )
                    args += [
                        "-ss",
                        f"{keeps[0][0]:.3f}",
                        "-t",
                        f"{clip_span + 0.2:.3f}",
                        "-i",
                        str(rec),
                    ]
                    afilter = keeps_audio_filter(keeps, voice, total)
                else:
                    args += [
                        "-f",
                        "lavfi",
                        "-t",
                        f"{total:.3f}",
                        "-i",
                        "anullsrc=r=48000:cl=stereo",
                    ]
                    afilter = "[1:a]anull[a]"
                if pip:
                    # The mask and the held frame run past the group's end, so the PIP
                    # never ends a frame early (that showed as a one-frame blink at joins).
                    args += [
                        "-framerate",
                        str(fps),
                        "-loop",
                        "1",
                        "-t",
                        f"{total + 0.5:.3f}",
                        "-i",
                        str(mask),
                    ]
                    if pip_cfg.get("ring"):
                        args += [
                            "-framerate",
                            str(fps),
                            "-loop",
                            "1",
                            "-t",
                            f"{total + 0.5:.3f}",
                            "-i",
                            str(ROOT / pip_cfg["ring"]),
                        ]
                    corner = (
                        g["segments"][0].get("pip_corner")
                        or shot.get("pip_corner")
                        or pip_cfg.get("corner", "br")
                    )
                    vfilter = pip_filter(
                        pip_cfg,
                        voice,
                        total,
                        gi == 0,
                        gi == len(gs) - 1,
                        dip,
                        prev_dip,
                        corner,
                        keeps=keeps,
                    )
                    prev_dip = dip
                else:
                    vfilter = "[0:v]null[v]"
                # A shot's "tag" (a full-frame transparent image) slides in on its first group.
                tag = shot.get("tag") if gi == 0 else None
                if tag:
                    k = args.count("-i")
                    st, d = tag.get("start", 1.0), tag.get("duration", 5.0)
                    f, sl = tag.get("fade", 0.4), tag.get("slide", 60)
                    args += [
                        "-framerate",
                        str(fps),
                        "-loop",
                        "1",
                        "-t",
                        f"{total:.3f}",
                        "-i",
                        str(ROOT / tag["image"]),
                    ]
                    move = f"-{sl}*max(0\\,min(1\\,1-(t-{st})/{f}))"
                    vfilter = (
                        vfilter[:-3]
                        + f"[v1];[{k}:v]format=rgba,fade=t=in:st={st}:d={f}:alpha=1,"
                        f"fade=t=out:st={st + d - f:.3f}:d={f}:alpha=1[tg];"
                        f"[v1][tg]overlay=x='{move}':y=0:eval=frame:eof_action=pass[v]"
                    )
                # Shot fades: "fade_in" on a shot's first group, "fade_out" on its last.
                fades = []
                if gi == 0 and shot.get("fade_in"):
                    fades.append(("in", 0.0, shot["fade_in"]))
                if gi == len(gs) - 1 and shot.get("fade_out"):
                    fades.append(
                        ("out", max(0.0, total - shot["fade_out"]), shot["fade_out"])
                    )
                if fades:
                    vfilter = (
                        vfilter[:-3]
                        + "[v0];[v0]"
                        + ",".join(
                            f"fade=t={t}:st={st:.3f}:d={d}" for t, st, d in fades
                        )
                        + "[v]"
                    )
                    afilter = (
                        afilter[:-3]
                        + "[a0];[a0]"
                        + ",".join(
                            f"afade=t={t}:st={st:.3f}:d={d}" for t, st, d in fades
                        )
                        + "[a]"
                    )
                run(
                    [
                        *args,
                        "-filter_complex",
                        f"{vfilter};{afilter}",
                        "-map",
                        "[v]",
                        "-map",
                        "[a]",
                        "-c:v",
                        "libx264",
                        "-crf",
                        "20",
                        "-preset",
                        "veryfast",
                        "-c:a",
                        "pcm_s16le",
                        "-ac",
                        "2",
                        "-ar",
                        "48000",
                        "-t",
                        f"{total:.3f}",
                        str(part),
                    ]
                )
                # Each crossfade join pulls the group d seconds earlier (g_start computed above).
                if p:
                    spans.append((g_start, g_start + voice))
                    if g["cue"] in texts:
                        caps += captions.timed(
                            texts[g["cue"]],
                            p.get("aligned_words") or p.get("words"),
                            keeps[0][0],
                            g_start,
                            voice,
                            keeps=keeps if len(keeps) > 1 else None,
                        )
                shot_parts.append((part, total))
            parts.append(join_shot(shot, shot_parts, tmp, n))
            clock += sum(t for _, t in shot_parts) - (len(shot_parts) - 1) * (
                shot.get("crossfade") or 0 if len(shot_parts) > 1 else 0
            )
        listing = tmp / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        # A new numbered file per build, so a player never shows a stale copy.
        stem = a.beat or "preview"
        nums = [
            int(f.stem.rsplit("-", 1)[1])
            for f in out_dir.glob(f"{stem}-[0-9][0-9]*.mp4")
        ]
        out = out_dir / f"{stem}-{max(nums, default=0) + 1:02d}.mp4"
        if a.no_loudnorm:
            run(
                [
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(listing),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-ar",
                    "48000",
                    str(out),
                ]
            )
            print(f"{out}  {length(out):.1f}s")
            if caps:
                print(f"{captions.finish(out, caps)}  {len(caps)} captions, also .vtt")
        else:
            joined = tmp / "joined.mkv"
            run(
                [
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(listing),
                    "-c",
                    "copy",
                    str(joined),
                ]
            )
            music = takes.get("music")
            if music and not a.no_music and not (ROOT / music["file"]).exists():
                print(f"WARNING: no music file at {music['file']}: built without music")
                music = None
            if music and not a.no_music:
                # Voice first to a known level, then the bed under it, then the final level.
                voiced, mixed = tmp / "voiced.mkv", tmp / "mixed.mkv"
                before = loudnorm(joined, voiced, LOUDNESS - 2)
                mix_music(voiced, mixed, music, length(voiced), spans)
                loudnorm(mixed, out, LOUDNESS, compress=False)
            else:
                before = loudnorm(joined, out, LOUDNESS)
            print(
                f"{out}  {length(out):.1f}s  loudness {before:.1f} -> {LOUDNESS:.0f} LUFS"
                f"{'  + music' if music and not a.no_music else ''}"
            )
            if caps:
                print(f"{captions.finish(out, caps)}  {len(caps)} captions, also .vtt")


if __name__ == "__main__":
    main()
