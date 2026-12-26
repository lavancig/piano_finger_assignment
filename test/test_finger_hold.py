"""A finger that stays on its key must win from a finger that only passes by."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.video_fingers import assign_fingers, onset_frames
from src.video_notes import Keyboard

FPS, WHITE, KEY_X = 25, 16.0, 400.0


class FingerHoldTest(unittest.TestCase):
    def test_finger_that_stays_on_the_key(self):
        # From the sample video (F#6 at 118.4 s): finger 3 looks slightly closer
        # when the note starts. Then finger 3 moves away and finger 4 stays.
        keyboard = Keyboard(230, 340, 303, WHITE, {}, {90: KEY_X})
        note = {"midi": 90, "time": 2.0, "duration": 1.0}
        tracks = {}
        for frame in onset_frames([note], FPS):
            drift = 0.06 * (frame - 50)
            points = np.full((2, 21, 2), np.nan)
            points[1] = (KEY_X, 360)
            offsets = (-4.9, -2.5 - drift, -0.25 - drift, 0.33, 1.3)
            for finger, offset in enumerate(offsets):
                points[1, 4 * finger + 1:4 * finger + 5] = (KEY_X + offset * WHITE, 290)
            tracks[frame] = points
        self.assertTrue(assign_fingers([note], tracks, keyboard, FPS))
        self.assertEqual((note["hand"], note["finger"], note["fingerSource"]),
                         ("right", 4, "video"))


if __name__ == "__main__":
    unittest.main()
