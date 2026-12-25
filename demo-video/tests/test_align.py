#!/usr/bin/env python3
"""Tests for CTC forced alignment helpers, sub-paragraph cut remapping, and runtime."""

import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import align  # noqa: E402
import captions  # noqa: E402


def test_keep_spans_and_remap():
    keeps = align.keep_spans(10.0, 20.0, [[12.0, 12.6], [15.5, 16.0]])
    assert keeps == [(10.0, 12.0), (12.6, 15.5), (16.0, 20.0)], keeps
    # Before first cut
    assert abs(align.remap_time(11.0, keeps, fade=0.015) - 1.0) < 1e-6
    # Inside second keep (2.0s first keep - 0.015 fade + 1.4s into second keep)
    assert abs(align.remap_time(14.0, keeps, fade=0.015) - (2.0 - 0.015 + 1.4)) < 1e-6
    # Overlapping / edge cuts merge cleanly
    merged = align.keep_spans(0.0, 5.0, [[1.0, 2.0], [1.8, 2.5]])
    assert merged == [(0.0, 1.0), (2.5, 5.0)], merged


def test_captions_with_keeps():
    keeps = [(10.0, 13.0), (13.8, 17.0)]
    heard = [
        [10.2, 10.7, "Hello"],
        [10.8, 11.4, "world"],
        [14.0, 14.8, "again"],
    ]
    caps = captions.timed("Hello world again.", heard, 10.0, 5.0, 6.185, keeps=keeps)
    assert len(caps) == 1, caps
    s, e, txt = caps[0]
    assert txt == "Hello world again."
    assert abs(s - 5.2) < 0.02, s
    assert e > s + 1.0


def test_spelled_numbers():
    assert align.spelled("42") == ["forty", "two"]
    assert align.spelled("2026") == ["twenty", "twenty", "six"]
    assert align.spelled("2,500") == ["two", "thousand", "five", "hundred"]
    assert align.spelled("45%") == ["forty", "five", "percent"]


def test_live_ctc_aligner():
    if not align.available():
        print("skip live CTC aligner test (runtime/model not installed)")
        return
    # Synthesize 2 s of silence + quiet tone at 16 kHz just to exercise ONNX + fbank + dual-band
    import math
    import struct

    with tempfile.TemporaryDirectory() as d:
        wav_path = Path(d) / "test.wav"
        sr = 16000
        samples = [
            int(1000 * math.sin(2 * math.pi * 440 * i / sr))
            if 0.3 * sr <= i <= 1.2 * sr
            else 0
            for i in range(2 * sr)
        ]
        with wave.open(str(wav_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        res = align.align_with_venv(
            wav_path,
            [
                {
                    "id": "1.1",
                    "in": 0.0,
                    "out": 2.0,
                    "text": "hello world",
                    "words": [],
                    "elide": [],
                }
            ],
        )
        words = res["1.1"]["aligned_words"]
        assert len(words) == 2 and [w[2] for w in words] == ["hello", "world"], words
        assert 0.0 <= words[0][0] <= words[0][1] <= words[1][1] <= 2.0, words


if __name__ == "__main__":
    test_keep_spans_and_remap()
    test_captions_with_keeps()
    test_spelled_numbers()
    test_live_ctc_aligner()
    print("ok   test_align.py")
