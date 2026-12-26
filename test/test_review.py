"""Tests for confirmed fingers and the review of doubtful notes."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.corrections import load_corrections, match_corrections, save_corrections
from src.note_writer import write_pianovision_json
from src.review import BACKSPACE, SPACE, FingerModel, NotesFile, Review
from src.video_fingers import assign_fingers, onset_frames
from src.video_notes import Keyboard, VideoInfo

FPS, WHITE = 25, 16.0
KEYS = {m: 100.0 + 9 * (m - 48) for m in range(48, 90)}


def keyboard():
    return Keyboard(230, 340, 303, WHITE, dict(KEYS), dict(KEYS))


def example():
    """Six right-hand notes. Fingers 3 and 4 are equally close to the third one."""
    notes = [{"midi": m, "time": 1.0 + 0.5 * i, "duration": 0.4}
             for i, m in enumerate((72, 74, 76, 74, 72, 74))]
    tracks = {}
    for i, note in enumerate(notes):
        near = {72: 1, 74: 2, 76: 3.5}[note["midi"]]
        points = np.full((2, 21, 2), np.nan)
        points[1] = (KEYS[note["midi"]], 380)
        for finger in range(1, 6):
            x = KEYS[note["midi"]] + (finger - near) * WHITE
            points[1, 4 * finger - 3 + 0:4 * finger + 1] = (x, 320)
        for frame in onset_frames([note], FPS):
            tracks[frame] = points
    return notes, tracks


class StillClips:
    """Stands in for the video."""

    def __init__(self, notes):
        self.info = VideoInfo("", FPS, 200, 854, 480)
        self.step, self.failed, self.width, self.top, self.bottom = 1, False, 234, 164, 406
        self.left = {i: 200 for i in range(len(notes))}
        self.numbers = {i: [int(n["time"] * FPS) + d for d in range(-3, 8)]
                        for i, n in enumerate(notes)}
        self.frames = {(i, f): np.zeros((242, 234, 3), np.uint8)
                       for i, frames in self.numbers.items() for f in frames}


class CorrectionsTest(unittest.TestCase):
    def test_save_load_and_match(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "c.csv"
            self.assertEqual(load_corrections(path), {})
            save_corrections({(1.5, 60): 3, (9.0, 61): 2}, path)
            corrections = load_corrections(path)
        self.assertEqual(corrections, {(1.5, 60): 3, (9.0, 61): 2})
        notes = [{"midi": 60, "time": 1.2}, {"midi": 60, "time": 1.52}, {"midi": 61, "time": 1.5}]
        self.assertEqual(match_corrections(corrections, notes), ({1: 3}, [(9.0, 61, 2)]))


class FixedFingerTest(unittest.TestCase):
    def test_confirmed_finger_is_used(self):
        for finger in (3, 4, 5):
            notes, tracks = example()
            assign_fingers(notes, tracks, keyboard(), FPS, {2: finger})
            self.assertEqual([n["finger"] for n in notes], [1, 2, finger, 2, 1, 2])
            self.assertEqual((notes[2]["fingerSource"], notes[2]["fingerConfidence"]),
                             ("confirmed", 1.0))


class ReviewTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.json, self.csv = Path(folder.name) / "n.json", Path(folder.name) / "c.csv"
        notes, self.tracks = example()
        assign_fingers(notes, self.tracks, keyboard(), FPS)
        write_pianovision_json(notes, self.json, "test")

    def open(self, indexes=(2, 3)):
        file, corrections = NotesFile(self.json), load_corrections(self.csv)
        fixed = match_corrections(corrections, file.notes)[0]
        model = FingerModel(file.notes, self.tracks, keyboard(), FPS, fixed)
        return Review(file, model, StillClips(file.notes), (keyboard(), FPS, 4.0, 225.0),
                      self.tracks, list(indexes), corrections, self.csv)

    def saved(self):
        track = json.loads(self.json.read_text(encoding="utf-8"))["tracksV2"]["right"][0]
        return [(n["finger"], n["fingerSource"]) for n in track["notes"]]

    def test_answers_are_saved(self):
        before = self.saved()
        review = self.open()
        self.assertEqual(review.picture().dtype, np.uint8)
        review.press(ord("4"))
        self.assertEqual(review.position, 1)
        self.assertEqual(load_corrections(self.csv), {(2.0, 76): 4})  # saved at once
        review.press(SPACE)
        self.assertTrue(review.done)
        review.file.save()
        self.assertEqual(self.saved(), before[:2] + [(4, "confirmed")] + before[3:])

    def test_change_and_remove_an_answer(self):
        before = self.saved()
        review = self.open()
        review.press(ord("4"))
        review.press(BACKSPACE)
        review.press(ord("5"))
        self.assertEqual(load_corrections(self.csv), {(2.0, 76): 5})
        review.file.save()

        review = self.open()  # a new session can still remove it
        self.assertEqual(review.notes[2]["finger"], 5)
        review.press(ord("0"))
        review.file.save()
        self.assertEqual(load_corrections(self.csv), {})
        self.assertEqual(self.saved(), before)

    def test_edits_from_elsewhere_are_kept(self):
        data = json.loads(self.json.read_text(encoding="utf-8"))
        data["tracksV2"]["right"][0]["notes"][4]["finger"] = 3
        self.json.write_text(json.dumps(data), encoding="utf-8")
        review = self.open()
        review.press(ord("4"))
        review.file.save()
        self.assertEqual([finger for finger, _ in self.saved()], [1, 2, 4, 2, 3, 2])


if __name__ == "__main__":
    unittest.main()
