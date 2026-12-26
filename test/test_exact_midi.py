"""Check that a real MIDI file loads with exact, unrounded timings."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.midi_loader import load_midi

SAMPLE = ROOT / "data" / "Comptine d`un autre ete - Yann Tiersen.mid"


@unittest.skipUnless(SAMPLE.exists(), "sample MIDI file is missing")
class ExactMidiTest(unittest.TestCase):
    def test_sample_file(self):
        notes, tempo = load_midi(str(SAMPLE))
        self.assertAlmostEqual(tempo, 140, places=1)
        self.assertEqual(len(notes), 1065)
        # At 140 BPM an eighth note lasts 60 / 140 / 2 seconds.
        self.assertAlmostEqual(notes[2]["time"], 60 / 140 / 2, places=4)
        self.assertAlmostEqual(notes[2]["duration"], 60 / 140 / 2, places=4)


if __name__ == "__main__":
    unittest.main()
