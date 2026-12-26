"""
Draw detected notes and fingers on top of the video they were read from.

The bar outlines and key highlights come from the notes file. The keyboard position,
bar speed and hands are measured again from the video with the same code that
video_to_notes.py uses, so the picture shows what the detection was based on.
"""

import csv
import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from .note_writer import note_name
from .video_notes import (align_lanes, find_keyboard, is_black, measure_fall_speed, scan_video,
                          straighten)

# Colours are blue, green, red.
COLORS = {"left": (255, 190, 60), "right": (200, 90, 255), None: (220, 220, 220)}
DOUBT = (0, 230, 255)
WHITE, DARK = (255, 255, 255), (25, 25, 25)
LOW_CONFIDENCE = 0.6
FONT = cv2.FONT_HERSHEY_SIMPLEX
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
         (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17),
         (17, 18), (18, 19), (19, 20)]


def load_notes(path):
    """Read notes from the JSON or CSV file that video_to_notes.py writes."""
    path = Path(path)
    notes = []
    if path.suffix.lower() == ".csv":
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                notes.append({"midi": int(row["midi"]), "start": float(row["start"]),
                              "end": float(row["end"]), "hand": row.get("hand") or None,
                              "finger": int(row["finger"]) if row.get("finger") else None,
                              "source": row.get("fingerSource") or None,
                              "confidence": float(row["fingerConfidence"])
                              if row.get("fingerConfidence") else None})
    elif path.suffix.lower() == ".json":
        with open(path, encoding="utf-8") as f:
            tracks = json.load(f).get("tracksV2", {})
        for hand in ("left", "right"):
            for track in tracks.get(hand, []):
                for n in track["notes"]:
                    notes.append({"midi": n["note"], "start": n["start"],
                                  "end": n["start"] + n["duration"], "hand": hand,
                                  "finger": n.get("finger"), "source": n.get("fingerSource"),
                                  "confidence": n.get("fingerConfidence")})
    else:
        raise ValueError("The notes file must be .json or .csv")
    if not notes:
        raise ValueError(f"No notes found in {path}")
    return sorted(notes, key=lambda n: (n["start"], n["midi"]))


def is_doubtful(note):
    return note["finger"] is not None and (
        note["source"] == "inferred"
        or (note["confidence"] is not None and note["confidence"] < LOW_CONFIDENCE))


def calibrate(path, lowest_black=None):
    """Measure the keyboard and bar speed, with the same steps as extract_notes."""
    upper, row_ys, sample, info = scan_video(path)
    keyboard = find_keyboard(sample, lowest_black)
    clear = row_ys < keyboard.top * 0.5
    upper, row_ys = upper[:, clear], row_ys[clear]
    values = upper[::7].ravel()
    values = values[values > 20]
    if not len(values):
        raise ValueError("No falling bars found above the keyboard.")
    threshold, _ = cv2.threshold(values.reshape(-1, 1), 0, 255, cv2.THRESH_OTSU)
    lit = upper > min(threshold, 0.5 * np.median(values[values >= threshold]))
    speed = measure_fall_speed(lit, row_ys)
    landing = keyboard.top - 0.01 * info.height
    align_lanes(straighten(lit, row_ys, speed, landing), keyboard)
    return keyboard, info, speed, landing


class Painter:
    """Draws one frame at a time. Positions are in analysis pixels, times `zoom` on screen."""

    def __init__(self, notes, keyboard, fps, speed, landing, zoom):
        self.notes, self.keyboard = notes, keyboard
        self.fps, self.speed, self.landing, self.zoom = fps, speed, landing, zoom
        self.starts = np.array([n["start"] for n in notes])
        self.ends = np.array([n["end"] for n in notes])
        self.size = keyboard.white_width * zoom  # one white key on screen

    def point(self, x, y):
        return int(round(x * self.zoom)), int(round(y * self.zoom))

    def text(self, image, text, center, scale, color, thickness=1):
        (w, h), _ = cv2.getTextSize(text, FONT, scale, thickness)
        origin = int(center[0] - w / 2), int(center[1] + h / 2)
        cv2.putText(image, text, origin, FONT, scale, (0, 0, 0), thickness + 2, cv2.LINE_AA)
        cv2.putText(image, text, origin, FONT, scale, color, thickness, cv2.LINE_AA)

    def bars(self, image, time):
        ahead = self.landing / (self.speed * self.fps)  # seconds of fall that are visible
        for i in np.flatnonzero((self.starts < time + ahead) & (self.ends > time)):
            note = self.notes[i]
            x = self.keyboard.centers.get(note["midi"])
            if x is None:
                continue
            bottom = self.landing + (time - note["start"]) * self.fps * self.speed
            top = self.landing + (time - note["end"]) * self.fps * self.speed
            half = self.keyboard.white_width * (0.39 if is_black(note["midi"]) else 0.57)
            color = DOUBT if is_doubtful(note) else COLORS[note["hand"]]
            a = self.point(x - half, max(0, top))
            b = self.point(x + half, min(self.landing, bottom))
            cv2.rectangle(image, a, b, color, 2)
            if note["finger"] and bottom < self.landing:
                self.text(image, str(note["finger"]), self.point(x, bottom - 6), 0.5, WHITE)

    def keys(self, image, active):
        layer = image.copy()
        kb = self.keyboard
        boxes = []
        for note in active:
            black = is_black(note["midi"])
            half = kb.white_width * (0.33 if black else 0.48)
            x = kb.key_x[note["midi"]]
            box = (self.point(x - half, kb.top if black else kb.black_bottom),
                   self.point(x + half, kb.black_bottom if black else kb.bottom))
            boxes.append((box, COLORS[note["hand"]]))
            cv2.rectangle(layer, *box, COLORS[note["hand"]], -1)
        cv2.addWeighted(layer, 0.45, image, 0.55, 0, image)
        for box, color in boxes:
            cv2.rectangle(image, *box, color, 2)

    def hands(self, image, points, active):
        for side, hand in enumerate(("left", "right")):
            if np.isnan(points[side]).any():
                continue
            screen = [self.point(x, y) for x, y in points[side]]
            for a, b in BONES:
                cv2.line(image, screen[a], screen[b], COLORS[hand], 1, cv2.LINE_AA)
            playing = {n["finger"]: n for n in active if n["hand"] == hand and n["finger"]}
            for finger in range(1, 6):
                tip, note = screen[4 * finger], playing.get(finger)
                if note:
                    color = DOUBT if is_doubtful(note) else COLORS[hand]
                    x = self.keyboard.key_x[note["midi"]]
                    key = self.point(x, self.keyboard.black_bottom - 8 if is_black(note["midi"])
                                     else self.keyboard.bottom - 6)
                    cv2.line(image, tip, key, color, 2, cv2.LINE_AA)
                    cv2.circle(image, tip, 10, color, -1, cv2.LINE_AA)
                    self.text(image, str(finger), tip, 0.5, WHITE)
                else:
                    cv2.circle(image, tip, 7, DARK, -1, cv2.LINE_AA)
                    cv2.circle(image, tip, 7, COLORS[hand], 1, cv2.LINE_AA)
                    self.text(image, str(finger), tip, 0.35, WHITE)

    def badges(self, image, active):
        """Finger number and note name below each played key."""
        radius = int(np.clip(0.42 * self.size, 8, 16))
        y = int(self.keyboard.bottom * self.zoom) + radius + 4
        for note in active:
            x = int(round(self.keyboard.key_x[note["midi"]] * self.zoom))
            doubtful = is_doubtful(note)
            cv2.circle(image, (x, y), radius, COLORS[note["hand"]], -1, cv2.LINE_AA)
            cv2.circle(image, (x, y), radius, DOUBT if doubtful else WHITE, 3 if doubtful else 1,
                       cv2.LINE_AA)
            self.text(image, str(note["finger"] or "-"), (x, y), radius / 24, WHITE, 2)
            self.text(image, note_name(note["midi"]), (x, y + radius + 9), 0.42, WHITE)

    def panel(self, image, frame, time, active, points):
        lines = [(f"{time:7.2f} s   frame {frame}", WHITE)]
        if points is not None:
            lost = [h for i, h in enumerate(("left", "right")) if np.isnan(points[i]).any()]
            if lost:
                lines.append((f"hand not found: {', '.join(lost)}", DOUBT))
        for note in active:
            text = f"{note_name(note['midi']):4}{note['hand'] or '?':6} finger {note['finger'] or '-'}"
            if note["confidence"] is not None:
                text += f"  {note['confidence']:.2f} {note['source']}"
            lines.append((text, DOUBT if is_doubtful(note) else COLORS[note["hand"]]))
        for i, (text, color) in enumerate(lines):
            origin = (10, 22 + 20 * i)
            cv2.putText(image, text, origin, FONT, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(image, text, origin, FONT, 0.5, color, 1, cv2.LINE_AA)

    def draw(self, image, frame, points=None):
        time = frame / self.fps
        active = [self.notes[i] for i in np.flatnonzero((self.starts <= time) & (self.ends > time))
                  if self.notes[i]["midi"] in self.keyboard.key_x]
        self.bars(image, time)
        if active:
            self.keys(image, active)
        if points is not None:
            self.hands(image, points, active)
        self.badges(image, active)
        self.panel(image, frame, time, active, points)
        return image


class VideoWriter:
    """Writes H.264 with ffmpeg when it is installed, otherwise MPEG-4 with OpenCV."""

    def __init__(self, path, size, fps, sound=None):
        """sound: optional (video file, start in seconds) to copy the sound from."""
        self.process = self.writer = None
        if shutil.which("ffmpeg"):
            command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                       "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-"]
            if sound:
                command += ["-ss", str(sound[1]), "-i", str(sound[0]),
                            "-map", "0:v", "-map", "1:a?", "-shortest"]
            command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-pix_fmt", "yuv420p", str(path)]
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE)
        else:
            self.writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
            if not self.writer.isOpened():
                raise ValueError(f"Cannot write {path}")

    def write(self, image):
        if self.process:
            try:
                self.process.stdin.write(image.tobytes())
            except OSError:
                raise ValueError("ffmpeg stopped while writing the video.") from None
        else:
            self.writer.write(image)

    def close(self):
        if self.process:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            if self.process.wait():
                raise ValueError("ffmpeg could not write the video.")
        else:
            self.writer.release()


def render(info, painter, tracks, output, first, last, playback=1.0, size=None):
    """Draw frames first..last-1 and write them. tracks is None when hands are not drawn."""
    cap = cv2.VideoCapture(info.path)
    sound = (info.path, first / info.fps) if playback == 1 else None
    writer = VideoWriter(output, size, info.fps * playback, sound)
    try:
        for number in range(last):
            if not cap.grab():
                break
            if number < first:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                break
            image = cv2.resize(frame, size, interpolation=cv2.INTER_LINEAR)
            points = None
            if tracks is not None:
                points = tracks.get(number, np.full((2, 21, 2), np.nan))
            writer.write(painter.draw(image, number, points))
    finally:
        cap.release()
        writer.close()
