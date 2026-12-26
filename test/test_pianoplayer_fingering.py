"""Tests for src/pianoplayer_fingering.py."""

import contextlib
import io
import sys
import unittest
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.pianoplayer_fingering import LIBRARY, suggest_fingers

Note = namedtuple("Note", "midi time duration")


@unittest.skipUnless((LIBRARY / "pianoplayer").is_dir(), "submodule lib/finger_assignment is missing")
class SuggestFingersTest(unittest.TestCase):
    def suggest(self, notes, side):
        with contextlib.redirect_stdout(io.StringIO()):
            result = suggest_fingers(notes, side)
        self.assertCountEqual([note for note, _ in result], notes)  # every note, once
        return {note: finger for note, finger in result}

    def test_chords_keep_all_notes(self):
        # Chord notes from a recording start a few milliseconds apart.
        chords = [(60, 64, 67), (62, 65, 69), (60, 64, 67), (59, 62, 67)]
        notes = [Note(m, i + 0.01 * k, 0.8) for i, c in enumerate(chords) for k, m in enumerate(c)]
        for side, sign in (("right", 1), ("left", -1)):
            fingers = self.suggest(notes, side)
            for i in range(len(chords)):
                low, mid, high = [sign * fingers[n] for n in notes[3 * i:3 * i + 3]]
                self.assertTrue(low < mid < high, f"{side} chord {i}: {low} {mid} {high}")

    def test_short_phrases(self):
        for count in (1, 2, 5, 9, 12):
            with self.subTest(count=count):
                self.suggest([Note(60 + i, 0.3 * i, 0.3) for i in range(count)], "right")

    def test_every_ending(self):
        # suggest() checks that no note is left without a finger, wherever the music stops.
        phrase = [52, (59, 66), 55, 64, 59, (50, 62), 58, 54, 61, (57, 64), 63, 49, 68]
        notes = [Note(m, 0.35 * i, 0.4) for i, p in enumerate(phrase)
                 for m in (p if isinstance(p, tuple) else (p,))]
        for side in ("left", "right"):
            for count in range(1, len(notes) + 1):
                with self.subTest(side=side, count=count):
                    self.suggest(notes[:count], side)

    def test_no_notes(self):
        self.assertEqual(suggest_fingers([], "left"), [])


if __name__ == "__main__":
    unittest.main()
