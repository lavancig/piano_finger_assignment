"""Tests for src/raw_midi_loader.py."""

import sys
import tempfile
import unittest
from pathlib import Path

import mido

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.raw_midi_loader import load_midi_with_exact_timings


class TempoTest(unittest.TestCase):
    def load(self, *tracks):
        mid = mido.MidiFile(ticks_per_beat=480)
        for messages in tracks:
            mid.tracks.append(mido.MidiTrack(messages))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.mid"
            mid.save(path)
            return load_midi_with_exact_timings(str(path))

    @staticmethod
    def tempo(value, time=0):
        return mido.MetaMessage("set_tempo", tempo=value, time=time)

    @staticmethod
    def notes(count):
        out = []
        for _ in range(count):
            out.append(mido.Message("note_on", note=60, velocity=80, time=0))
            out.append(mido.Message("note_off", note=60, velocity=0, time=480))
        return out

    def check(self, notes, expected):
        self.assertEqual(len(notes), len(expected))
        for note, (start, duration) in zip(notes, expected):
            self.assertAlmostEqual(note["time"], start, places=6)
            self.assertAlmostEqual(note["duration"], duration, places=6)

    def test_default_tempo(self):
        notes, bpm, _ = self.load(self.notes(2))
        self.assertAlmostEqual(bpm, 120)
        self.check(notes, [(0, 0.5), (0.5, 0.5)])

    def test_tempo_change_in_another_track(self):
        # The tempo halves after one beat, so the second beat lasts one second.
        notes, bpm, total = self.load([self.tempo(500000), self.tempo(1000000, 480)],
                                      self.notes(3))
        self.assertAlmostEqual(bpm, 120)
        self.check(notes, [(0, 0.5), (0.5, 1.0), (1.5, 1.0)])
        self.assertAlmostEqual(total, 2.5)

    def test_tempo_change_during_a_note(self):
        notes, _, _ = self.load([self.tempo(500000), self.tempo(1000000, 240)], self.notes(1))
        self.check(notes, [(0, 0.75)])


if __name__ == "__main__":
    unittest.main()
