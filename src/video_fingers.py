"""
Read the fingering of known notes from the hands in the video.

Steps:
1. Find both hands with MediaPipe at each note start and while the key is held.
2. For each note, compare the x position of every fingertip with the key. For a
   black key, also check that the finger reaches far enough up.
3. Pick the hand that is closest to the key.
4. For each hand, choose the finger sequence that fits the picture best over the
   whole piece. Unlikely movements add a small cost. This settles unclear notes.
"""

import itertools
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .video_notes import is_black

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")
MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "hand_landmarker.task"

HANDS = ("left", "right")
FRAMES_AFTER_ONSET = (0, 1, 2)
HOLD_SECONDS = 0.5    # also look at the hand this long while the key is held
MAX_COST = 6.0        # limit for one note, so one bad frame cannot dominate
TIP_SPREAD = 0.45     # expected fingertip error, in white key widths
CHORD_GAP = 0.05      # notes this close together (seconds) are one chord
RULED_OUT = 1000.0    # cost of any other finger when a person confirmed one


def _load_model(path):
    path = Path(path or MODEL_PATH)
    if not path.exists():
        print(f"  Downloading hand model to {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL, partial)
        partial.replace(path)
    return str(path)


def track_hands(info, keyboard, frame_numbers, model_path=None, workers=4):
    """Find hand landmarks. Returns {frame: array[hand, 21, xy]}, NaN where no hand is seen."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    model = _load_model(model_path)
    local, landmarkers = threading.local(), []
    top = keyboard.top
    bottom = min(info.height, keyboard.bottom + int(1.25 * (keyboard.bottom - top)))
    # Hands are often dark. Try a few brightness levels until both are found.
    levels = [(255 * (np.arange(256) / 255) ** g).astype(np.uint8) for g in (0.5, 0.35, 1.0)]
    zoom = max(1.0, 1700 / info.width)

    def detect(frame):
        if not hasattr(local, "landmarker"):
            local.landmarker = vision.HandLandmarker.create_from_options(
                vision.HandLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=model), num_hands=2,
                    min_hand_detection_confidence=0.2, min_hand_presence_confidence=0.2))
            landmarkers.append(local.landmarker)
        frame = cv2.resize(frame, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        points = np.full((2, 21, 2), np.nan)
        for level in levels:
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=level[frame])
            result = local.landmarker.detect(image)
            best = [0.0, 0.0]
            missing = np.isnan(points[:, 0, 0])
            for landmarks, kind in zip(result.hand_landmarks, result.handedness):
                side = 0 if kind[0].category_name == "Left" else 1
                if missing[side] and kind[0].score > best[side]:
                    best[side] = kind[0].score
                    points[side] = [(p.x * info.width, p.y * (bottom - top) + top)
                                    for p in landmarks]
            if not np.isnan(points).any():
                break
        return points

    wanted, tracks, pending = set(frame_numbers), {}, {}
    cap = cv2.VideoCapture(info.path)
    with ThreadPoolExecutor(workers) as pool:
        for number in range(max(wanted, default=-1) + 1):
            if not cap.grab():
                break
            if number in wanted:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                if info.scale != 1:
                    frame = cv2.resize(frame, (info.width, info.height),
                                       interpolation=cv2.INTER_AREA)
                pending[number] = pool.submit(detect, frame[top:bottom].copy())
                if len(pending) >= 8 * workers:  # keep memory use flat
                    first = next(iter(pending))
                    tracks[first] = pending.pop(first).result()
        for number, job in pending.items():
            tracks[number] = job.result()
    cap.release()
    for landmarker in landmarkers:
        landmarker.close()
    return tracks


def _note_frames(note, fps):
    """Frames that show who plays a note: its start, then every third frame of the hold.

    The playing finger stays on its key while the other fingers can move away. The end
    of the note is left out, because the finger may already be lifting.
    """
    start = int(round(note["time"] * fps))
    hold = int(min(HOLD_SECONDS, 0.7 * note["duration"]) * fps)
    return [start + d for d in (*FRAMES_AFTER_ONSET, *range(FRAMES_AFTER_ONSET[-1] + 2, hold + 1, 3))]


def onset_frames(notes, fps):
    return sorted({frame for n in notes for frame in _note_frames(n, fps)})


def _tip_distances(notes, tracks, keyboard, fps):
    """Compare fingertips with keys. Both results are [note, hand, finger].

    Returns the signed sideways distance to the key, and how far the finger falls
    short of a black key. The unit is one white key width.
    """
    out = np.full((len(notes), 2, 5), np.nan)
    short = np.zeros((len(notes), 2, 5))
    tips = [4, 8, 12, 16, 20]
    joints = [3, 7, 11, 15, 19]  # a bent finger can hide its tip below this joint
    for i, note in enumerate(notes):
        hands = [tracks[f] for f in _note_frames(note, fps) if f in tracks]
        if hands:
            hands = np.array(hands)
            seen = hands[:, :, tips, 0]
            height = np.minimum(hands[:, :, tips, 1], hands[:, :, joints, 1])
            for h in range(2):
                valid = seen[~np.isnan(seen[:, h, 0]), h]
                if len(valid):
                    x = np.median(valid, axis=0)
                    out[i, h] = (x - keyboard.key_x[note["midi"]]) / keyboard.white_width
                    if is_black(note["midi"]):
                        y = np.nanmedian(height[:, h], axis=0)
                        short[i, h] = np.maximum(
                            0, (y - keyboard.black_bottom) / keyboard.white_width - 0.4)
    return out, short


def _choose_hands(notes, distance):
    """Nearest hand for each note. Notes without a clear hand follow their neighbours."""
    reach = np.abs(np.where(np.isnan(distance), 99, distance)).min(axis=2)
    hands = np.where(reach.min(axis=1) < 1.2, reach.argmin(axis=1), -1)
    known = np.flatnonzero(hands >= 0)
    if not len(known):
        return None
    times = np.array([n["time"] for n in notes])
    pitch = np.array([n["midi"] for n in notes])
    result = hands.copy()
    for i in np.flatnonzero(hands < 0):
        # Near in pitch and time: one second counts as much as two semitones.
        gap = np.abs(pitch[known] - pitch[i]) + 2 * np.abs(times[known] - times[i])
        nearest = known[np.argsort(gap)[:5]]
        result[i] = int(round(hands[nearest].mean()))
    return result


def _move_cost(previous, current, side):
    """Cost of going from one chord to the next. Each chord is [(note, finger), ...]."""
    cost = 0.0
    for a, fa in previous:
        end = a["time"] + a["duration"]
        for b, fb in current:
            step = b["midi"] - a["midi"]
            if step == 0:
                if fa != fb and b["time"] - a["time"] < 1.0:
                    cost += 0.5
                continue
            if fa == fb:
                # One finger cannot hold a key and play another one.
                cost += 4.0 if end > b["time"] + 0.08 else 1.0 if b["time"] - end < 0.3 else 0.0
            elif b["time"] - end < 0.3:
                order = (fb - fa) * step * (1 if side == 1 else -1)
                if order < 0:  # fingers cross; this is easier with the thumb
                    cost += 1.0 if 1 in (fa, fb) else 1.5
                else:  # fingers squeezed together
                    cost += 0.5 * max(0, abs(fb - fa) - abs(step))
    return cost


def _best_sequence(notes, cost, side):
    """Viterbi search over the notes of one hand. cost is [note, finger]."""
    chords = []
    for i, note in enumerate(notes):
        if chords and note["time"] - notes[chords[-1][0]]["time"] < CHORD_GAP \
                and len(chords[-1]) < 5:
            chords[-1].append(i)
        else:
            chords.append([i])
    history, total, states = [], None, None
    for chord in chords:
        chord = sorted(chord, key=lambda i: notes[i]["midi"])
        options = list(itertools.combinations(range(1, 6), len(chord)))
        if side == 0:
            options = [o[::-1] for o in options]
        new_states = [[(notes[i], f) for i, f in zip(chord, o)] for o in options]
        local = np.array([sum(cost[i, f - 1] for i, f in zip(chord, o)) for o in options])
        if total is None:
            back, total = None, local
        else:
            moves = np.array([[_move_cost(p, c, side) for p in states] for c in new_states])
            back = (moves + total).argmin(axis=1)
            total = (moves + total).min(axis=1) + local
        states = new_states
        history.append((chord, options, back))
    fingers = np.zeros(len(notes), int)
    k = int(total.argmin())
    for chord, options, back in reversed(history):
        fingers[chord] = options[k]
        k = int(back[k]) if back is not None else 0
    return fingers


def assign_fingers(notes, tracks, keyboard, fps, fixed=None):
    """Add hand, finger, fingerSource and fingerConfidence to each note.

    fingerSource is "video" when a fingertip was seen at the key, and "inferred"
    when the choice rests on the surrounding notes. fingerConfidence (0-1) compares
    the chosen finger with the other fingers in the picture.
    fixed: {note index: finger} confirmed by a person. These get the source
    "confirmed", and the notes around them are chosen to fit.
    Returns False and leaves the notes unchanged when no hands were found.
    """
    fixed = fixed or {}
    distance, short = _tip_distances(notes, tracks, keyboard, fps)
    hands = _choose_hands(notes, distance)
    if hands is None:
        return False
    for side in range(2):
        index = np.flatnonzero(hands == side)
        if not len(index):
            continue
        own = [notes[i] for i in index]
        d = distance[index, side]
        reach = (short[index, side] / 0.3) ** 2 / 2
        unseen = np.isnan(d[:, 0])
        pitch = np.array([n["midi"] for n in own])
        bias, usual = np.zeros(5), np.zeros((len(own), 5))
        # The second pass corrects a steady offset per finger. It also uses the
        # finger this player normally takes for a key when the hand is not visible.
        for _ in range(2):
            cost = np.minimum(((d - bias) / TIP_SPREAD) ** 2 / 2 + reach, MAX_COST)
            cost[unseen] = usual[unseen]
            for j, i in enumerate(index):
                if i in fixed:
                    cost[j] = RULED_OUT
                    cost[j, fixed[i] - 1] = 0
            fingers = _best_sequence(own, cost, side)
            for j in np.flatnonzero(unseen):
                same = fingers[(pitch == pitch[j]) & ~unseen]
                count = np.bincount(same, minlength=6)[1:] + 0.3
                usual[j] = -np.log(count / count.sum())
            for f in range(5):
                errors = d[fingers == f + 1, f]
                errors = errors[np.abs(errors) < 1]
                if len(errors) >= 10:
                    bias[f] = np.clip(np.median(errors), -0.5, 0.5)
        for j, note in enumerate(own):
            if index[j] in fixed:
                note.update(hand=HANDS[side], finger=fixed[index[j]],
                            fingerSource="confirmed", fingerConfidence=1.0)
                continue
            weight = np.exp(-cost[j])
            f = fingers[j] - 1
            near = not np.isnan(d[j, f]) and abs(d[j, f] - bias[f]) < 1.0
            note["hand"] = HANDS[side]
            note["finger"] = int(fingers[j])
            note["fingerSource"] = "video" if near else "inferred"
            note["fingerConfidence"] = round(float(weight[f] / weight.sum()), 2)
    return True
