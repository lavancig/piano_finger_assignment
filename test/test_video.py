"""Tests for reading notes and fingers from video, using a generated video."""

import json
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.note_writer import write_pianovision_json
from src.video_fingers import FRAMES_AFTER_ONSET, assign_fingers
from src.video_notes import Keyboard, extract_notes, is_black

WIDTH, HEIGHT, FPS, SPEED = 960, 540, 30, 6
KEYS_TOP, BLACK_BOTTOM, KEYS_BOTTOM = 270, 345, 385
WHITE = WIDTH / 52
# Real black keys are not centred between the white keys (offset in white key widths).
BLACK_OFFSET = {1: -0.12, 3: 0.12, 6: -0.16, 8: 0.0, 10: 0.16}
WHITES = [m for m in range(21, 109) if not is_black(m)]


def key_center(midi):
    if is_black(midi):
        return (WHITES.index(midi - 1) + 1 + BLACK_OFFSET[midi % 12]) * WHITE
    return (WHITES.index(midi) + 0.5) * WHITE


def make_video(path, notes, seconds):
    keys = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    keys[KEYS_TOP:KEYS_BOTTOM] = 210
    for i in range(53):
        keys[KEYS_TOP:KEYS_BOTTOM, min(WIDTH - 1, round(i * WHITE))] = 60
    for m in range(21, 109):
        if is_black(m):
            x = key_center(m)
            keys[KEYS_TOP:BLACK_BOTTOM, round(x - 0.33 * WHITE):round(x + 0.33 * WHITE)] = 15
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise unittest.SkipTest("this OpenCV build cannot write video")
    landing = KEYS_TOP - 5
    for f in range(int(seconds * FPS)):
        frame = keys.copy()
        for midi, start, duration in notes:
            bottom = landing + (f - start * FPS) * SPEED
            top = bottom - duration * FPS * SPEED
            half = (0.38 if is_black(midi) else 0.55) * WHITE
            x = key_center(midi)
            y0, y1 = max(0, round(top)), min(landing, round(bottom))
            if y1 > y0:
                frame[y0:y1, max(0, round(x - half)):round(x + half)] = (40, 200, 90)
        writer.write(frame)
    writer.release()


class ReadNotesTest(unittest.TestCase):
    def test_generated_video(self):
        notes = [
            (21, 2.0, 0.5), (108, 2.0, 0.5),                   # both ends of the keyboard
            (60, 2.5, 0.4), (64, 2.5, 0.4), (67, 2.5, 0.4),    # chord
            (61, 3.2, 0.3), (63, 3.6, 0.3), (66, 4.0, 0.3), (68, 4.4, 0.3), (70, 4.8, 0.3),
            (95, 3.2, 0.5),                                    # must not add A#6
            (72, 4.0, 0.4), (74, 4.0, 0.4),                    # must not add C#5
            (76, 5.0, 0.2), (76, 5.3, 0.2), (76, 5.6, 0.2),    # repeated key
            (52, 3.0, 2.5),                                    # long note
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "piano.mp4"
            make_video(path, notes, 8)
            found, _, _ = extract_notes(path, log=lambda text: None)
        expected = sorted(notes)
        actual = sorted((n["midi"], n["time"], n["duration"]) for n in found)
        self.assertEqual([n[0] for n in actual], [n[0] for n in expected])
        for (midi, start, duration), (_, true_start, true_duration) in zip(actual, expected):
            self.assertAlmostEqual(start, true_start, delta=0.05, msg=f"start of {midi}")
            self.assertAlmostEqual(duration, true_duration, delta=0.05, msg=f"length of {midi}")

    def test_missing_video(self):
        with self.assertRaises(ValueError):
            extract_notes("does_not_exist.mp4", log=lambda text: None)

    @unittest.skipUnless((ROOT / "data" / "videoplayback.mp4").exists(), "sample video is missing")
    def test_sample_video(self):
        found, _, _ = extract_notes(ROOT / "data" / "videoplayback.mp4", log=lambda text: None)
        # Checked by hand against the MIDI file of the piece: 1016 bars.
        self.assertEqual(len(found), 1016)
        self.assertEqual([n["midi"] for n in found[:6]], [52, 64, 59, 55, 64, 59])


class AssignFingersTest(unittest.TestCase):
    keyboard = Keyboard(KEYS_TOP, KEYS_BOTTOM, BLACK_BOTTOM, WHITE, {},
                        {m: key_center(m) for m in range(21, 109)})

    def track(self, note, side, finger):
        """Landmarks of one hand that rests on neighbouring keys, with one finger on the note."""
        points = np.full((2, 21, 2), np.nan)
        order = (np.arange(1, 6) - finger) * (1 if side == 1 else -1)
        for f in range(5):
            x = self.keyboard.key_x[note["midi"]] + order[f] * WHITE
            points[side, 4 * f + 1:4 * f + 5] = (x, BLACK_BOTTOM - 5)
        points[side, 0] = (self.keyboard.key_x[note["midi"]], KEYS_BOTTOM + 60)
        return points

    def test_fingers_seen_and_inferred(self):
        plan = [(48, 0, 5), (52, 0, 3), (55, 0, 1)] * 4 + [(72, 1, 1), (74, 1, 2), (76, 1, 3)] * 4
        notes = [{"midi": m, "time": 0.5 * i, "duration": 0.4} for i, (m, _, _) in enumerate(plan)]
        tracks = {}
        hidden = 10  # no hand is visible for this note
        for i, (note, (_, side, finger)) in enumerate(zip(notes, plan)):
            for d in FRAMES_AFTER_ONSET:
                empty = np.full((2, 21, 2), np.nan)
                tracks[round(note["time"] * FPS) + d] = \
                    empty if i == hidden else self.track(note, side, finger)
        self.assertTrue(assign_fingers(notes, tracks, self.keyboard, FPS))
        self.assertEqual([(n["midi"], n["hand"] == "right", n["finger"]) for n in notes],
                         [(m, side == 1, finger) for m, side, finger in plan])
        self.assertEqual([i for i, n in enumerate(notes) if n["fingerSource"] == "inferred"],
                         [hidden])

    def test_no_hands(self):
        notes = [{"midi": 60, "time": 1.0, "duration": 0.5}]
        self.assertFalse(assign_fingers(notes, {}, self.keyboard, FPS))
        self.assertNotIn("finger", notes[0])


class WriteJsonTest(unittest.TestCase):
    def test_loads_in_the_project(self):
        from src.json_loader import load_pianovision_json
        from src.musicxml_parser import parse_musicxml_to_notes

        notes = [{"midi": 52, "time": 1.0, "duration": 0.5, "hand": "left", "finger": 5},
                 {"midi": 64, "time": 1.0, "duration": 0.5, "hand": "left", "finger": 1},
                 {"midi": 78, "time": 2.013, "duration": 0.21, "hand": "right", "finger": 3}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.json"
            write_pianovision_json(notes, path, "test")
            json.loads(path.read_text(encoding="utf-8"))
            score, hands, fingers = load_pianovision_json(str(path))
        note_class = namedtuple("Note", "midi time duration velocity hand finger")
        loaded, hands, _ = parse_musicxml_to_notes(score, note_class, hands, fingers)
        self.assertEqual([(n.midi, hands[n.midi, n.time], n.finger) for n in loaded],
                         [(52, "left", 5), (64, "left", 1), (78, "right", 3)])
        self.assertAlmostEqual(loaded[2].time, 2.013, delta=0.005)


if __name__ == "__main__":
    unittest.main()
