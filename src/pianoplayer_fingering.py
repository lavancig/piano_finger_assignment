"""Finger suggestions from the PianoPlayer library (lib/finger_assignment)."""

import sys
from pathlib import Path

LIBRARY = Path(__file__).resolve().parent.parent / "lib" / "finger_assignment"
CHORD_GAP = 0.05  # notes that start this close together (seconds) form one chord
PADDING = 10      # PianoPlayer looks nine notes ahead and treats the last ten differently


def _group_chords(notes):
    """Group notes that start together. Each group holds different pitches, low to high."""
    groups = []
    for note in sorted(notes, key=lambda n: (n.time, n.midi)):
        group = groups[-1] if groups else None
        if (group and note.time - group[0].time < CHORD_GAP and len(group) < 5
                and all(note.midi != other.midi for other in group)):
            group.append(note)
        else:
            groups.append([note])
    return [sorted(group, key=lambda n: n.midi) for group in groups]


def suggest_fingers(notes, side, size="M", depth=9, seconds_per_quarter=0.5):
    """Suggest a finger for each note of one hand.

    notes: objects with midi, time and duration (seconds).
    side: "left" or "right".
    Returns a list of (note, finger) pairs.
    """
    if not notes:
        return []
    if str(LIBRARY) not in sys.path:
        sys.path.insert(0, str(LIBRARY))
    from music21 import chord, note as m21note, stream
    from pianoplayer import scorereader
    from pianoplayer.hand import Hand

    # PianoPlayer drops a note that starts together with the one before it, unless
    # both belong to one chord object.
    part, ordered = stream.Part(), []
    for group in _group_chords(notes):
        pitches = [n.midi for n in group]
        element = m21note.Note(pitches[0]) if len(group) == 1 else chord.Chord(pitches)
        longest = max(n.duration for n in group)
        element.quarterLength = max(longest / seconds_per_quarter, 1 / 64)
        part.insert(group[0].time / seconds_per_quarter, element)
        ordered.extend(group)

    # PianoPlayer needs at least ten notes and gives the last one no finger. Add a
    # scale after the end, far enough away to have little effect. White keys that move
    # away from the thumb can be continued from any finger. A repeated pitch would
    # make the search very slow.
    end = ordered[-1].time / seconds_per_quarter
    outward = 1 if side == "right" else -1
    padding = [ordered[-1].midi + outward * i for i in range(1, 2 * PADDING + 1)]
    padding = [m for m in padding if m % 12 not in (1, 3, 6, 8, 10)][:PADDING]
    for i, midi in enumerate(padding, 1):
        extra = m21note.Note(midi)
        extra.quarterLength = 1
        part.insert(end + 4 * i, extra)

    score = stream.Score()
    score.append(part)
    sequence = scorereader.reader(score, beam=0)
    pitches = [n.midi for n in ordered] + padding
    if [n.pitch for n in sequence] != pitches:
        raise RuntimeError("PianoPlayer read the notes in an unexpected order.")

    hand = Hand(sequence, side=side, size=size)
    hand.depth = depth
    hand.verbose = False
    hand.generate()
    return [(note, item.fingering) for note, item in zip(ordered, sequence)
            if 1 <= item.fingering <= 5]
