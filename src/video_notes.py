"""
Read notes from a falling-notes piano video.

The picture is expected to show a full, front-on keyboard at the bottom and note
bars that fall towards it at a constant speed. Timing comes from the bars, so the
video does not need an audio stream.

Steps:
1. Average the keyboard and locate the black keys. This gives an x position for
   each MIDI note.
2. Measure how fast the bars fall.
3. Shift every pixel row in time by its distance to the keyboard and average the
   rows. A bar then becomes a clean block whose edges are the note start and end.
4. Read the blocks key by key.
"""

from dataclasses import dataclass

import cv2
import numpy as np

BLACK_PITCH_CLASSES = {1, 3, 6, 8, 10}
FULL_KEYBOARD_LOWEST = 21  # A0
OVERSAMPLE = 4             # time steps per video frame
MAX_WIDTH = 960            # larger videos are scaled down to this width
SCAN_ROWS = 60             # pixel rows kept from the upper half of the picture


def is_black(midi):
    return midi % 12 in BLACK_PITCH_CLASSES


@dataclass
class Keyboard:
    top: int            # first pixel row of the keys, also where bars land
    bottom: int         # last pixel row of the keys
    black_bottom: int   # last pixel row of the black keys
    white_width: float  # pixels
    centers: dict       # midi -> x of the falling-bar lane
    key_x: dict         # midi -> x of the physical key


@dataclass
class VideoInfo:
    path: str
    fps: float
    frames: int
    width: int
    height: int
    scale: float = 1.0  # size used for analysis relative to the original video


def open_video(path):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {path}")
    info = VideoInfo(str(path), cap.get(cv2.CAP_PROP_FPS), 0,
                     int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                     int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    return cap, info


def scan_video(path, background_step=50):
    """Decode once.

    Returns the brightness of some rows in the upper half, their y positions, a
    sample of full frames, and the video info.
    """
    cap, info = open_video(path)
    if info.width > MAX_WIDTH:
        info.scale = MAX_WIDTH / info.width
        info.height = int(round(info.height * info.scale))
        info.width = MAX_WIDTH
    upper, sample = [], []
    row_ys = np.unique(np.linspace(4, info.height // 2, SCAN_ROWS).astype(int))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if info.scale != 1:
            frame = cv2.resize(frame, (info.width, info.height), interpolation=cv2.INTER_AREA)
        if info.frames % background_step == 0:
            sample.append(frame)
        upper.append(frame[row_ys].max(axis=2))
        info.frames += 1
    cap.release()
    if not upper:
        raise ValueError(f"No frames decoded from {path}")
    return np.stack(upper), row_ys, np.stack(sample), info


def _runs(on):
    edges = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0]))
    return zip(edges[::2], edges[1::2])


def _dark_runs(row, min_width):
    dark = row < np.percentile(row, 75) * 0.5
    return [(s + e - 1) / 2 for s, e in _runs(dark) if e - s >= min_width]


def _label_black_keys(xs):
    """Name black keys from their 2-3 grouping. Returns their pitch classes."""
    gaps = np.diff(xs)
    wide = gaps > (gaps.min() + gaps.max()) / 2
    # Try each starting black key and keep the one whose gap pattern fits.
    order = [1, 3, 6, 8, 10]
    wide_after = {3, 10}
    for start in range(5):
        pcs = [order[(start + i) % 5] for i in range(len(xs))]
        if all((pc in wide_after) == w for pc, w in zip(pcs, wide)):
            return pcs
    return None


def find_keyboard(sample, lowest_black=None):
    """Locate the keyboard in a set of sampled frames.

    lowest_black: MIDI number of the leftmost visible black key. Needed only when
    the video shows fewer than 88 keys.
    """
    brightness = sample.mean(axis=(1, 2, 3))
    playing = sample[brightness > np.median(brightness) * 0.5]
    gray = cv2.cvtColor(np.median(playing, axis=0).astype(np.uint8), cv2.COLOR_BGR2GRAY)
    height, width = gray.shape

    # Rows that show the 2-3 black key pattern belong to the black-key area.
    found = {}
    for y in range(height // 4, height):
        xs = _dark_runs(gray[y].astype(float), max(3, width // 200))
        if len(xs) >= 10:
            pcs = _label_black_keys(xs)
            if pcs:
                found[y] = (xs, pcs)
    if not found:
        raise ValueError("No keyboard found. A full, front-on keyboard must be visible.")
    count = np.bincount([len(xs) for xs, _ in found.values()]).argmax()
    rows = [y for y, (xs, _) in found.items() if len(xs) == count]
    xs = np.median([found[y][0] for y in rows], axis=0)
    pcs = found[rows[len(rows) // 2]][1]

    if lowest_black is None:
        if count != 36:
            raise ValueError(f"Found {count} black keys instead of 36. Pass the MIDI number "
                             "of the leftmost visible black key (--lowest-black).")
        lowest_black = FULL_KEYBOARD_LOWEST + 1
    if lowest_black % 12 != pcs[0]:
        raise ValueError(f"MIDI {lowest_black} does not match the black key pattern.")

    blacks = [m for m in range(lowest_black, 128) if is_black(m)][:count]
    whites = [m for m in range(0, 128) if not is_black(m)]
    white_index = {m: i for i, m in enumerate(whites)}
    # Each black key sits near the boundary to the right of the white key below it.
    boundary = np.array([white_index[m - 1] + 1 for m in blacks], float)
    slope, offset = np.polyfit(boundary, xs, 1)

    centers, key_x = {}, {}
    for m in range(FULL_KEYBOARD_LOWEST, 109):
        if is_black(m):
            x = slope * (white_index[m - 1] + 1) + offset
        else:
            x = slope * (white_index[m] + 0.5) + offset
        if -slope / 2 < x < width + slope / 2:
            centers[m] = x
            key_x[m] = x
    # Black keys are not centred on the boundary, so use their measured positions.
    measured = {m: float(x) for m, x in zip(blacks, xs)}
    key_x.update(measured)
    centers.update(measured)

    # The keys end where the picture turns dark below the black-key area.
    level = gray.mean(axis=1)
    top = rows[0]
    while top > 0 and level[top - 1] > level[rows[0]] * 0.5:
        top -= 1
    below = np.flatnonzero(level[rows[-1]:] < level[rows[-1]] * 0.4)
    bottom = rows[-1] + int(below[0]) if len(below) else height - 1
    return Keyboard(top, bottom, rows[-1], float(slope), centers, key_x)


def measure_fall_speed(lit, row_ys):
    """Bar speed in pixels per frame, from the delay between pixel rows."""
    # A part of the video and every fourth column are enough for this.
    middle = len(lit) // 2
    part = lit[max(0, middle - 1000):middle + 1000, :, ::4].astype(np.float32)
    max_lag = min(250, len(part) // 4)
    distances, lags = [], []
    for r in range(len(row_ys) // 4, len(row_ys), 2):
        score = np.array([np.vdot(part[:len(part) - k, 0], part[k:, r]) for k in range(max_lag)])
        k = int(score.argmax())
        if 0 < k < max_lag - 1:
            a, b, c = score[k - 1:k + 2]
            curve = a - 2 * b + c
            distances.append(row_ys[r] - row_ys[0])
            lags.append(k + (0.5 * (a - c) / curve if curve else 0))
    if len(lags) < 4:
        raise ValueError("Could not measure the speed of the falling bars.")
    lags, distances = np.array(lags), np.array(distances)
    frames_per_pixel = (lags * distances).sum() / (distances ** 2).sum()
    error = np.abs(lags - frames_per_pixel * distances).max()
    if error > 2:
        raise ValueError(f"Bars do not fall at a constant speed (error {error:.1f} frames).")
    return 1 / frames_per_pixel


def straighten(lit, row_ys, speed, hit_row):
    """Average all rows after moving each one to the moment its pixels reach the keys."""
    frames, _, width = lit.shape
    steps = frames * OVERSAMPLE
    total = np.zeros((steps, width), np.float32)
    weight = np.zeros(steps, np.float32)
    t = np.arange(steps) / OVERSAMPLE
    for r, y in enumerate(row_ys):
        source = np.floor(t - (hit_row - y) / speed + 0.5).astype(int)
        ok = (source >= 0) & (source < frames)
        total[ok] += lit[source[ok], r]
        weight[ok] += 1
    return total / np.maximum(weight, 1)[:, None]


def align_lanes(blocks, keyboard):
    """Fit the white lanes to the bars, which can be drawn slightly off the real keys."""
    width = keyboard.white_width
    whites = [m for m in sorted(keyboard.centers) if not is_black(m)]
    xs = np.array([keyboard.centers[m] for m in whites])
    index, seen = [], []
    for row in blocks[::OVERSAMPLE] > 0.5:
        for s, e in _runs(row):
            if 0.95 * width < e - s < 1.4 * width:
                x = (s + e - 1) / 2
                i = int(np.abs(xs - x).argmin())
                if abs(xs[i] - x) < 0.35 * width:
                    index.append(i)
                    seen.append(x)
    if len(set(index)) >= 6:
        slope, offset = np.polyfit(index, seen, 1)
        for i, m in enumerate(whites):
            keyboard.centers[m] = float(slope * i + offset)


def read_bars(blocks, keyboard, fps, min_duration=0.04):
    """Turn the straightened picture into notes. A key is played while its lane is fully lit."""
    width = blocks.shape[1]

    def lane(m, half_width):
        x, half = keyboard.centers[m], half_width * keyboard.white_width
        lo, hi = max(0, int(round(x - half))), min(width, int(round(x + half)) + 1)
        return blocks[:, lo:hi].min(axis=1) > 0.5

    whites = {m: lane(m, 0.42) for m in keyboard.centers if not is_black(m)}
    nothing = np.zeros(len(blocks), bool)
    notes = []
    for m in keyboard.centers:
        if is_black(m):
            left, right = whites.get(m - 1, nothing), whites.get(m + 1, nothing)
            # Two neighbouring white bars together also cover the black lane.
            on = lane(m, 0.26) & ~(left & right)
            full = lane(m, 0.36)
        else:
            on = whites[m]
        for s, e in _runs(on):
            if (e - s) / OVERSAMPLE / fps < min_duration:
                continue
            if is_black(m) and (left | right)[s:e].mean() > 0.8 and full[s:e].mean() < 0.5:
                continue  # the edge of a white bar, which reaches into the black lane
            notes.append({"midi": m, "time": round(float(s / OVERSAMPLE / fps), 4),
                          "duration": round(float((e - s) / OVERSAMPLE / fps), 4)})
    notes.sort(key=lambda n: (n["time"], n["midi"]))
    return notes


def extract_notes(path, lowest_black=None, log=print):
    """Read all notes from the video. Returns (notes, keyboard, video info)."""
    upper, row_ys, sample, info = scan_video(path)
    keyboard = find_keyboard(sample, lowest_black)
    log(f"  Keyboard: rows {keyboard.top}-{keyboard.bottom}, "
        f"white key width {keyboard.white_width:.2f} px")

    # Use the upper part of the fall area. Sparks and glow stay close to the keys.
    clear = row_ys < keyboard.top * 0.5
    upper, row_ys = upper[:, clear], row_ys[clear]
    # Bars are far brighter than the background, so one threshold separates them.
    values = upper[::7].ravel()
    values = values[values > 20]
    if not len(values):
        raise ValueError("No falling bars found above the keyboard.")
    threshold, _ = cv2.threshold(values.reshape(-1, 1), 0, 255, cv2.THRESH_OTSU)
    threshold = min(threshold, 0.5 * np.median(values[values >= threshold]))
    lit = upper > threshold

    speed = measure_fall_speed(lit, row_ys)
    log(f"  Bar speed: {speed:.3f} px/frame, brightness threshold {threshold:.0f}")
    # Bars land on the thin line just above the keys.
    blocks = straighten(lit, row_ys, speed, keyboard.top - 0.01 * info.height)
    align_lanes(blocks, keyboard)
    notes = read_bars(blocks, keyboard, info.fps)
    return notes, keyboard, info
