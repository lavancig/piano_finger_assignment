"""
Fingers that a person has confirmed, kept in a CSV file next to the video.

video_to_notes.py reads this file, so the answers survive a new run.
"""

import csv
from pathlib import Path

from .note_writer import note_name

MAX_SHIFT = 0.1  # seconds; note times can change a little between runs


def corrections_path(video):
    video = Path(video)
    return video.with_name(video.stem + "_corrections.csv")


def load_corrections(path):
    """Returns {(time, midi): finger}. A missing file gives an empty result."""
    path = Path(path)
    if not path.exists():
        return {}
    result = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            finger = int(row["finger"])
            if not 1 <= finger <= 5:
                raise ValueError(f"{path}: finger must be 1 to 5, found {finger}")
            result[float(row["time"]), int(row["midi"])] = finger
    return result


def save_corrections(corrections, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["time", "midi", "note", "finger"])
        for (time, midi), finger in sorted(corrections.items()):
            writer.writerow([time, midi, note_name(midi), finger])


def match_corrections(corrections, notes):
    """Find the note for each correction.

    Returns ({note index: finger}, [corrections without a note]).
    """
    fixed, unmatched = {}, []
    for (time, midi), finger in corrections.items():
        near = [(abs(n["time"] - time), i) for i, n in enumerate(notes) if n["midi"] == midi]
        distance, index = min(near, default=(MAX_SHIFT + 1, None))
        if distance <= MAX_SHIFT:
            fixed[index] = finger
        else:
            unmatched.append((time, midi, finger))
    return fixed, unmatched
