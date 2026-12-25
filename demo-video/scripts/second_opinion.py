#!/usr/bin/env python3
"""Optional non-Whisper second-opinion recognizer for flagged or short paragraphs.

    second_opinion.py [--model DIR] <audio-16k.wav> < jobs.json > results.json
    second_opinion.py --check

Uses sherpa-onnx Parakeet TDT when installed (in $CTC_VENV or active python3,
with model at $PARAKEET_MODEL or ~/.cache/demo-video/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8)
to transcribe only paragraphs that are LOW, have ADDED/DROPPED sentences, or
contain short (< 4 content words) sentences that compare() skips.
"""

import argparse
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

DEFAULT_VENV = Path(
    os.environ.get("CTC_VENV", Path.home() / ".cache/demo-video/align-venv")
)
DEFAULT_MODEL = Path(
    os.environ.get(
        "PARAKEET_MODEL",
        Path.home() / ".cache/demo-video/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    )
)


def venv_python():
    p = DEFAULT_VENV / "bin/python3"
    return p if p.exists() else None


def model_files(model_dir=DEFAULT_MODEL):
    d = Path(model_dir)
    tokens = d / "tokens.txt"
    if not tokens.exists():
        return None
    for suffix in (".int8.onnx", ".onnx"):
        enc = d / f"encoder{suffix}"
        dec = d / f"decoder{suffix}"
        joiner = d / f"joiner{suffix}"
        if enc.exists() and dec.exists() and joiner.exists():
            return {
                "encoder": str(enc),
                "decoder": str(dec),
                "joiner": str(joiner),
                "tokens": str(tokens),
            }
    return None


def available(model_dir=DEFAULT_MODEL):
    if model_files(model_dir) is None:
        return False
    if venv_python() is not None:
        res = subprocess.run(
            [str(venv_python()), "-c", "import sherpa_onnx"],
            capture_output=True,
        )
        return res.returncode == 0
    try:
        import sherpa_onnx  # noqa: F401

        return True
    except ImportError:
        return False


def needs_second_opinion(r, script_text, sentences_fn, norm_words_fn):
    """True when a paragraph is LOW, has DROPPED/ADDED, or has a short (<4 content words) sentence."""
    if min(r.get("score", 1.0), r.get("cover", 1.0)) < 0.5:
        return True
    if r.get("dropped") or r.get("added"):
        return True
    return any(len(norm_words_fn(s)) < 4 for s in sentences_fn(script_text))


def run_jobs(wav_path, jobs, model_dir=DEFAULT_MODEL):
    import numpy as np
    import sherpa_onnx

    mf = model_files(model_dir)
    if mf is None:
        raise FileNotFoundError(f"no Parakeet model in {model_dir}")
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=mf["encoder"],
        decoder=mf["decoder"],
        joiner=mf["joiner"],
        tokens=mf["tokens"],
        num_threads=4,
        model_type="nemo_transducer",
    )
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
            s = rec.create_stream()
            s.accept_waveform(sr, x)
            rec.decode_stream(s)
            out[job["id"]] = s.result.text.strip()
    return out


def transcribe_with_venv(wav_path, jobs, model_dir=DEFAULT_MODEL):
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
        help="check whether second-opinion runtime & model exist",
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
