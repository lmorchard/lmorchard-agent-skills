#!/usr/bin/env python3
"""Tests for second_opinion.py flagging logic."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import narration  # noqa: E402
import second_opinion  # noqa: E402


def test_needs_second_opinion():
    # Clean long paragraph -> no second opinion needed
    assert not second_opinion.needs_second_opinion(
        {"score": 0.95, "cover": 0.95, "dropped": [], "added": []},
        "This is a clean paragraph with plenty of content words.",
        narration.sentences,
        narration.norm_words,
    )
    # LOW score -> flagged
    assert second_opinion.needs_second_opinion(
        {"score": 0.42, "cover": 0.90, "dropped": [], "added": []},
        "This is a clean paragraph with plenty of content words.",
        narration.sentences,
        narration.norm_words,
    )
    # ADDED sentence -> flagged
    assert second_opinion.needs_second_opinion(
        {
            "score": 0.95,
            "cover": 0.95,
            "dropped": [],
            "added": ["Extra ad-lib sentence here."],
        },
        "This is a clean paragraph with plenty of content words.",
        narration.sentences,
        narration.norm_words,
    )
    # Short (< 4 content words) sentence -> flagged
    assert second_opinion.needs_second_opinion(
        {"score": 0.95, "cover": 0.95, "dropped": [], "added": []},
        "Thanks for watching!",
        narration.sentences,
        narration.norm_words,
    )


if __name__ == "__main__":
    test_needs_second_opinion()
    print("ok   test_second_opinion.py")
