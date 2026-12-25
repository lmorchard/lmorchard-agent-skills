#!/usr/bin/env python3
"""Optional CTC forced aligner for exact word timing and sub-paragraph cut edges.

    align.py [--model DIR] <audio-16k.wav> < jobs.json > results.json
    align.py --check

Uses NeMo Conformer-Small CTC (onnxruntime + kaldi-native-fbank + numpy) over each
matched paragraph's audio slice [in, out] and ground-truth script text from beats.md.
Also detects configured fillers (e.g. "um", "uh") heard inside the paragraph and
places sub-paragraph cut edges at the quietest 10 ms frame in each dual-band gap
(broadband < -35 dB and > 3 kHz < -50 dB).

When the aligner venv or model is absent, narration.py falls back to per-run
whisper-cli timestamps.
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

DEFAULT_VENV = Path(
    os.environ.get("CTC_VENV", Path.home() / ".cache/demo-video/align-venv")
)
DEFAULT_MODEL = Path(
    os.environ.get(
        "CTC_MODEL",
        Path.home() / ".cache/demo-video/sherpa-onnx-nemo-ctc-en-conformer-small",
    )
)

SR = 16000
HOP = 0.04  # NeMo Conformer-Small 4x subsampling over 10 ms fbank frames
BIAS = 0.05  # measured late bias on CTC word starts (seconds)
TOKEN_TAIL = 0.15
LEAD = 0.06
FRAME = 0.01
PAUSE_FRAMES = 8  # 80 ms pause between words
QUIET = 10 ** (-35 / 20)
QUIET_HIGH = 10 ** (-50 / 20)
HIGH_HZ = 3000

ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def venv_python():
    p = DEFAULT_VENV / "bin/python3"
    return p if p.exists() else None


def model_file(model_dir=DEFAULT_MODEL):
    d = Path(model_dir)
    for name in ("model.onnx", "model.int8.onnx"):
        if (d / name).exists() and (d / "tokens.txt").exists():
            return d / name
    return None


def available(model_dir=DEFAULT_MODEL):
    if model_file(model_dir) is None:
        return False
    if venv_python() is not None:
        return True
    try:
        import kaldi_native_fbank  # noqa: F401
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401

        return True
    except ImportError:
        return False


def keep_spans(t_in, t_out, cuts):
    """Given [t_in, t_out] and sorted/unsorted cuts [[c0, c1], ...], return kept [(k0, k1), ...]."""
    if not cuts:
        return [(t_in, t_out)]
    merged = []
    for c0, c1 in sorted(cuts):
        c0, c1 = max(t_in, float(c0)), min(t_out, float(c1))
        if c1 <= c0:
            continue
        if merged and c0 <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], c1))
        else:
            merged.append((c0, c1))
    keeps = []
    cur = t_in
    for c0, c1 in merged:
        if c0 - cur >= 0.05:
            keeps.append((round(cur, 3), round(c0, 3)))
        cur = max(cur, c1)
    if t_out - cur >= 0.05:
        keeps.append((round(cur, 3), round(t_out, 3)))
    return keeps or [(t_in, t_out)]


def remap_time(t, keeps, fade=0.015):
    """Map recording timestamp t into spliced timeline of kept spans (with audio crossfade)."""
    pos = 0.0
    for i, (k0, k1) in enumerate(keeps):
        if i > 0:
            pos -= min(fade, (k1 - k0) * 0.4)
        if t <= k0:
            return max(0.0, pos)
        if t <= k1:
            return max(0.0, pos + (t - k0))
        pos += k1 - k0
    return max(0.0, pos)


def say_below_1000(n):
    out = []
    if n >= 100:
        out += [ONES[n // 100], "hundred"]
        n %= 100
        if not n:
            return out
    if n < 20:
        return out + [ONES[n]]
    return out + [TENS[n // 10]] + ([ONES[n % 10]] if n % 10 else [])


def say_number(n):
    if n == 0:
        return ["zero"]
    out = []
    for size, name in ((1_000_000, "million"), (1000, "thousand")):
        if n >= size:
            out += say_below_1000(n // size) + [name]
            n %= size
    return out + (say_below_1000(n) if n else [])


def spelled(word):
    m = re.fullmatch(
        r"[\"'(]*(\$?)(\d{1,3}(?:,\d{3})+|\d+)(%?)[.,;:!?\"')]*", word.strip()
    )
    if not m:
        return None
    dollar, digits, pct = m.groups()
    n = int(digits.replace(",", ""))
    if n >= 1_000_000_000:
        return None
    if (
        not dollar
        and not pct
        and "," not in digits
        and len(digits) == 4
        and 1100 <= n <= 2099
    ):
        hi, lo = divmod(n, 100)
        if hi == 20 and lo < 10:
            words = say_number(n)
        else:
            words = say_below_1000(hi) + (
                ["hundred"]
                if lo == 0
                else (["oh"] if lo < 10 else []) + say_below_1000(lo)
            )
    else:
        words = say_number(n)
    return words + (["dollars"] if dollar else []) + (["percent"] if pct else [])


def norm_tok(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


def load_runtime(model_dir=DEFAULT_MODEL):
    import kaldi_native_fbank as knf
    import numpy as np
    import onnxruntime as ort

    mfile = model_file(model_dir)
    if mfile is None:
        raise FileNotFoundError(f"no CTC model in {model_dir}")
    vocab = {}
    with open(Path(model_dir) / "tokens.txt", encoding="utf-8") as f:
        for line in f:
            sym, idx = line.rstrip("\n").rsplit(" ", 1)
            vocab[sym] = int(idx)
    sess = ort.InferenceSession(str(mfile), providers=["CPUExecutionProvider"])
    return knf, np, sess, vocab


def tokens_of(word, vocab, maxp):
    s = spelled(word)
    if s:
        return [t for w in s for t in tokens_of(w, vocab, maxp)]
    parts = re.findall(r"[a-z']+|\d+", word.lower().replace("’", "'"))
    out = []
    for part in parts:
        if part.isdigit():
            for sp in say_number(int(part)) if int(part) < 1_000_000_000 else ["zero"]:
                out.extend(tokens_of(sp, vocab, maxp))
            continue
        i = 0
        while i < len(part):
            for j in range(min(len(part), i + maxp), i, -1):
                piece = ("▁" if i == 0 else "") + part[i:j]
                if piece in vocab:
                    out.append(vocab[piece])
                    i = j
                    break
            else:
                out.append(vocab.get("<unk>", 0))
                i += 1
    return out


def logprobs(audio, knf, np, sess):
    opts = knf.FbankOptions()
    opts.frame_opts.dither = 0
    opts.frame_opts.snip_edges = False
    opts.frame_opts.samp_freq = SR
    opts.mel_opts.num_bins = 80
    fb = knf.OnlineFbank(opts)
    fb.accept_waveform(SR, (audio * 32768).tolist())
    fb.input_finished()
    nframes = fb.num_frames_ready
    if nframes == 0:
        return None
    f = np.stack([fb.get_frame(i) for i in range(nframes)]).astype(np.float32)
    f = (f - f.mean(0, keepdims=True)) / (f.std(0, keepdims=True) + 1e-5)
    x = f.T[None]
    return sess.run(
        None, {"audio_signal": x, "length": np.array([x.shape[2]], np.int64)}
    )[0][0]


def viterbi(lp, toks, blank_id, np):
    S = 2 * len(toks) + 1
    lab = np.full(S, blank_id)
    lab[1::2] = toks
    skip = np.zeros(S, bool)
    for s in range(3, S, 2):
        skip[s] = lab[s] != lab[s - 2]
    T = lp.shape[0]
    NEG = -1e30
    dp = np.full(S, NEG)
    back = np.zeros((T, S), np.int8)
    best_end, best_t, best_s = NEG, 0, 0
    for t in range(T):
        e = lp[t, lab]
        stay = dp
        one = np.concatenate(([NEG], dp[:-1]))
        two = np.where(skip, np.concatenate(([NEG, NEG], dp[:-2])), NEG)
        fresh = np.full(S, NEG)
        fresh[:2] = 0.0
        cand = np.stack([stay, one, two, fresh])
        arg = cand.argmax(0)
        dp = cand[arg, np.arange(S)] + e
        back[t] = arg
        for s in (S - 1, S - 2):
            if dp[s] > best_end:
                best_end, best_t, best_s = dp[s], t, s
    path = []
    t, s = best_t, best_s
    while t >= 0:
        path.append((t, s))
        a = back[t, s]
        if a == 3:
            break
        s -= (0, 1, 2)[a]
        t -= 1
    path.reverse()
    return path


def split_bands(audio, sr, np):
    if len(audio) < 2:
        return np.stack([audio, audio])
    a = np.exp(-2 * np.pi * HIGH_HZ / sr)
    n = 1 << (len(audio) - 1).bit_length()
    z = np.exp(-2j * np.pi * np.fft.rfftfreq(n))
    y = np.fft.irfft(
        np.fft.rfft(audio.astype(np.float64), n) * a * (1 - z) / (1 - a * z), n
    )[: len(audio)]
    return np.stack([audio, y.astype(np.float32)])


def frame_levels(seg, frames, n, np):
    return np.sqrt(np.mean(seg[:, : frames * n].reshape(2, frames, n) ** 2, axis=2))


def quiet_flags(bands, sr, lo, hi, off_t, np):
    n = int(FRAME * sr)
    s0 = max(0, int((lo - off_t) * sr))
    s1 = min(bands.shape[1], int((hi - off_t) * sr))
    if s1 <= s0:
        return np.array([], dtype=bool)
    seg = bands[:, s0:s1]
    frames = seg.shape[1] // n
    if not frames:
        return np.array([], dtype=bool)
    lv = frame_levels(seg, frames, n, np)
    return (lv[0] < QUIET) & (lv[1] < QUIET_HIGH)


def pauses(qflags):
    runs, start = [], None
    for k, q in enumerate(list(qflags) + [False]):
        if q and start is None:
            start = k
        elif not q and start is not None:
            if k - start >= PAUSE_FRAMES:
                runs.append((start, k))
            start = None
    return runs


def quiet_after(bands, sr, t, cap, off_t, np):
    q = quiet_flags(bands, sr, t + 0.03, cap, off_t, np)
    p = pauses(q)
    return t + 0.03 + p[0][0] * FRAME if p else min(t + TOKEN_TAIL, cap)


def quietest_between(bands, sr, lo, hi, off_t, np):
    if hi - lo < 2 * FRAME:
        return (lo + hi) / 2
    n = int(FRAME * sr)
    s0 = max(0, int((lo - off_t) * sr))
    s1 = min(bands.shape[1], int((hi - off_t) * sr))
    seg = bands[:, s0:s1]
    frames = seg.shape[1] // n
    if frames < 1:
        return (lo + hi) / 2
    rms = np.sum(frame_levels(seg, frames, n, np), axis=0)
    return lo + (int(np.argmin(rms)) + 0.5) * FRAME


def align_segment(audio, off_t, script_text, heard_words, elide_set, rt):
    """Align script_text (plus optional heard fillers from elide_set) against audio[off_t..]."""
    knf, np, sess, vocab = rt
    blank_id = len(vocab) - 1
    maxp = max(len(s) for s in vocab)

    script_words = re.sub(r"(?<=\S)—(?=\S)", " — ", script_text).split()
    if not script_words:
        return {"aligned_words": [], "cuts": [], "align_score": 0.0}

    # Splice heard fillers (e.g. "um", "uh") into their script positions so CTC times them too.
    items = [{"text": w, "filler": False} for w in script_words]
    if heard_words and elide_set:
        sm = difflib.SequenceMatcher(
            None,
            [norm_tok(w) for w in script_words],
            [norm_tok(h[2]) for h in heard_words],
            autojunk=False,
        )
        inserts = []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag in ("insert", "replace"):
                for j in range(j1, j2):
                    htok = heard_words[j][2]
                    if norm_tok(htok) in elide_set:
                        inserts.append((i1, {"text": htok, "filler": True}))
        for pos, obj in reversed(inserts):
            items.insert(pos, obj)

    lp = logprobs(audio, knf, np, sess)
    if lp is None or lp.shape[0] < 2:
        return {"aligned_words": [], "cuts": [], "align_score": 0.0}

    toks, owner = [], []
    for k, it in enumerate(items):
        for tk in tokens_of(it["text"], vocab, maxp):
            toks.append(tk)
            owner.append(k)

    raw = [None] * len(items)
    if toks and lp.shape[0] >= len(toks):
        path = viterbi(lp, toks, blank_id, np)
        frames, scores = {}, {}
        for t, s in path:
            if s % 2:
                k = owner[s // 2]
                frames.setdefault(k, []).append(t)
                scores.setdefault(k, []).append(float(lp[t, toks[s // 2]]))
        for k in frames:
            f = frames[k]
            raw[k] = (
                off_t + f[0] * HOP,
                off_t + (f[-1] + 1) * HOP,
                float(np.mean(scores[k])),
            )

    dur_end = off_t + len(audio) / SR
    bands = split_bands(audio, SR, np)

    starts, prev = [], off_t
    for r in raw:
        if r is not None:
            prev = max(prev, r[0] - BIAS)
        starts.append(prev if r is not None else None)

    spans = [None] * len(items)
    nxt = dur_end
    for k in range(len(items) - 1, -1, -1):
        r = raw[k]
        if r is None:
            continue
        last = r[1] - HOP
        end = (
            quiet_after(bands, SR, last, max(last, nxt), off_t, np)
            if nxt > last
            else r[1]
        )
        spans[k] = (starts[k], max(starts[k], min(end, nxt)), r[2])
        nxt = starts[k]

    # Fill punctuation / symbols without BPE tokens between neighbors.
    for k in range(len(spans)):
        if spans[k] is None:
            before = next(
                (spans[j][1] for j in range(k - 1, -1, -1) if spans[j] is not None),
                off_t,
            )
            after = next(
                (spans[j][0] for j in range(k + 1, len(spans)) if spans[j] is not None),
                before,
            )
            spans[k] = (before, max(before, after), None)

    aligned_words = []
    cuts = []
    scores_list = []
    for k, it in enumerate(items):
        t0, t1, sc = spans[k]
        if it["filler"]:
            prev_end = next(
                (spans[j][1] for j in range(k - 1, -1, -1) if not items[j]["filler"]),
                off_t,
            )
            next_start = next(
                (
                    spans[j][0]
                    for j in range(k + 1, len(items))
                    if not items[j]["filler"]
                ),
                dur_end,
            )
            c0 = quietest_between(
                bands, SR, max(off_t, prev_end - 0.03), max(t0, prev_end), off_t, np
            )
            c1 = quietest_between(
                bands,
                SR,
                min(t1, next_start),
                min(dur_end, next_start + 0.03),
                off_t,
                np,
            )
            if c1 > c0 + 0.03:
                cuts.append([round(c0, 3), round(c1, 3)])
        else:
            entry = [round(t0, 3), round(t1, 3), it["text"]]
            if sc is not None:
                entry.append(round(sc, 2))
                scores_list.append(sc)
            aligned_words.append(entry)

    mean_score = round(sum(scores_list) / len(scores_list), 2) if scores_list else 0.0
    return {"aligned_words": aligned_words, "cuts": cuts, "align_score": mean_score}


def run_jobs(wav_path, jobs, model_dir=DEFAULT_MODEL):
    """Run alignment across jobs [{id, in, out, text, words, elide}, ...] in one model session."""
    import numpy as np

    rt = load_runtime(model_dir)
    out = {}
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        nframes = w.getnframes()
        for job in jobs:
            t0 = max(0.0, float(job["in"]) - 0.1)
            t1 = min(nframes / sr, float(job["out"]) + 0.1)
            s0, s1 = int(t0 * sr), int(t1 * sr)
            w.setpos(s0)
            x = (
                np.frombuffer(w.readframes(max(0, s1 - s0)), dtype=np.int16).astype(
                    np.float32
                )
                / 32768
            )
            elide = {norm_tok(e) for e in job.get("elide", []) if norm_tok(e)}
            out[job["id"]] = align_segment(
                x, t0, job["text"], job.get("words", []), elide, rt
            )
    return out


def align_with_venv(wav_path, jobs, model_dir=DEFAULT_MODEL):
    """Run jobs via $CTC_VENV/bin/python3 if needed, or in-process if deps are importable."""
    try:
        return run_jobs(wav_path, jobs, model_dir)
    except ImportError:
        py = venv_python()
        if py is None:
            raise
        res = subprocess.run(
            [
                str(py),
                str(Path(__file__).resolve()),
                "--model",
                str(model_dir),
                str(wav_path),
            ],
            input=json.dumps(jobs),
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(res.stdout)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("wav", nargs="?")
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument(
        "--check",
        action="store_true",
        help="check whether aligner runtime & model exist",
    )
    a = ap.parse_args()
    if a.check:
        ok = available(a.model)
        print("ok" if ok else "missing")
        sys.exit(0 if ok else 1)
    if not a.wav:
        ap.error("wav path required unless --check")
    jobs = json.load(sys.stdin)
    print(json.dumps(run_jobs(a.wav, jobs, a.model)))


if __name__ == "__main__":
    main()
