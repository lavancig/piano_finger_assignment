"""Tests for the debug overlay."""

import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.note_writer import write_csv, write_pianovision_json
from src.video_overlay import COLORS, DOUBT, Painter, calibrate, load_notes, render
from test_video import make_video

NOTES = [
    {"midi": 60, "time": 2.0, "duration": 0.5, "hand": "left", "finger": 1,
     "fingerSource": "video", "fingerConfidence": 0.95},
    {"midi": 78, "time": 2.5, "duration": 0.4, "hand": "right", "finger": 3,
     "fingerSource": "inferred", "fingerConfidence": 0.3},
]


class LoadNotesTest(unittest.TestCase):
    def test_json_and_csv_agree(self):
        with tempfile.TemporaryDirectory() as folder:
            write_pianovision_json(NOTES, Path(folder) / "n.json", "test")
            write_csv(NOTES, Path(folder) / "n.csv")
            from_json, from_csv = load_notes(Path(folder) / "n.json"), load_notes(Path(folder) / "n.csv")
        self.assertEqual(len(from_json), 2)
        for a, b in zip(from_json, from_csv):
            self.assertAlmostEqual(a.pop("start"), b.pop("start"), places=3)
            self.assertAlmostEqual(a.pop("end"), b.pop("end"), places=3)
            self.assertEqual(a, b)

    def test_notes_without_fingers(self):
        plain = [{"midi": 60, "time": 1.0, "duration": 0.5}]
        with tempfile.TemporaryDirectory() as folder:
            write_csv(plain, Path(folder) / "n.csv")
            note = load_notes(Path(folder) / "n.csv")[0]
        self.assertIsNone(note["finger"])


class OverlayTest(unittest.TestCase):
    def test_outlines_match_the_bars(self):
        bars = [(n["midi"], n["time"], n["duration"]) for n in NOTES]
        bars += [(48 + i, 3.0 + 0.3 * i, 0.25) for i in range(12)]
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            make_video(folder / "v.mp4", bars, 8)
            write_csv(NOTES, folder / "n.csv")
            notes = load_notes(folder / "n.csv")
            keyboard, info, speed, landing = calibrate(folder / "v.mp4")
            painter = Painter(notes, keyboard, info.fps, speed, landing, 1.0)

            # Half a second before each note starts, its bar is above the keys.
            cap = cv2.VideoCapture(str(folder / "v.mp4"))
            frames = [cap.read()[1] for _ in range(120)]
            cap.release()
            for note, color in zip(notes, (COLORS["left"], DOUBT)):
                number = int(round((note["start"] - 0.5) * info.fps))
                bar = frames[number].max(axis=2) > 100
                x = int(round(keyboard.centers[note["midi"]]))
                rows = np.flatnonzero(bar[:int(landing), x])
                blank = np.zeros_like(frames[number])
                painter.bars(blank, number / info.fps)
                outline = np.flatnonzero((blank[:, x - 3] == color).all(axis=1))
                self.assertAlmostEqual(outline.min(), rows.min(), delta=8)
                self.assertAlmostEqual(outline.max(), rows.max(), delta=8)

            # Rendering a part of the video gives the right number of frames.
            hidden = {n: np.full((2, 21, 2), np.nan) for n in range(60, 90)}
            render(info, painter, hidden, folder / "out.mp4", 60, 90, 0.5, (640, 360))
            cap = cv2.VideoCapture(str(folder / "out.mp4"))
            count = 0
            while cap.read()[0]:
                count += 1
            rate = cap.get(cv2.CAP_PROP_FPS)
            cap.release()
        self.assertEqual(count, 30)
        self.assertAlmostEqual(rate, info.fps / 2, places=2)


if __name__ == "__main__":
    unittest.main()
