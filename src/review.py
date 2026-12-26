"""Go through notes and let a person choose the finger. The window is in review_notes.py."""

import json
import threading
from pathlib import Path

import cv2
import numpy as np

from .corrections import load_corrections, match_corrections, save_corrections
from .note_writer import note_name, write_csv
from .video_fingers import assign_fingers, onset_frames, track_hands
from .video_notes import Keyboard, VideoInfo
from .video_overlay import COLORS, DOUBT, FONT, LOW_CONFIDENCE, WHITE, Painter, calibrate

BEFORE, AFTER = 0.3, 1.0   # seconds shown before and after the start of a note
VIEW_KEYS = 14             # white keys visible in the zoomed view
VIEW_WIDTH = 760           # pixels, for each of the two views
BAR = 64                   # height of the text bars
ENTER, SPACE, BACKSPACE = (13, 10), 32, 8
FIELDS = ("finger", "fingerSource", "fingerConfidence")


class NotesFile:
    """The JSON file from video_to_notes.py. Only fingers are changed; the rest is kept."""

    def __init__(self, path):
        self.path = Path(path)
        with open(self.path, encoding="utf-8") as f:
            self.data = json.load(f)
        self.items = [(hand, item) for hand in ("left", "right")
                      for track in self.data.get("tracksV2", {}).get(hand, [])
                      for item in track["notes"]]
        self.items.sort(key=lambda pair: (pair[1]["start"], pair[1]["note"]))
        if not self.items:
            raise ValueError(f"No notes found in {path}")
        self.notes = [{"midi": item["note"], "time": item["start"],
                       "duration": item["duration"], "hand": hand,
                       **{key: item.get(key) for key in FIELDS}} for hand, item in self.items]

    def save(self):
        for note, (_, item) in zip(self.notes, self.items):
            for key in FIELDS:
                if note[key] is None:
                    item.pop(key, None)
                else:
                    item[key] = note[key]
        partial = self.path.with_name(self.path.name + ".part")
        with open(partial, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        partial.replace(self.path)
        write_csv(self.notes, self.path.with_suffix(".csv"))


class FingerModel:
    """Chooses all fingers again after each answer, so neighbouring notes can follow."""

    def __init__(self, notes, tracks, keyboard, fps, answers=None):
        self.notes, self.tracks, self.keyboard, self.fps = notes, tracks, keyboard, fps
        # A finger that differs from the automatic choice was changed by hand, for
        # example in piano_visualizer.py. Keep those.
        self.kept = {}
        automatic = self._assign(answers or {})
        for i, (note, auto) in enumerate(zip(notes, automatic)):
            changed = note["finger"] != auto["finger"] or note["hand"] != auto["hand"]
            if changed and note["finger"] is not None and i not in (answers or {}):
                self.kept[i] = note["finger"]

    def _assign(self, fixed):
        fresh = [{key: n[key] for key in ("midi", "time", "duration")} for n in self.notes]
        if not assign_fingers(fresh, self.tracks, self.keyboard, self.fps, fixed):
            raise ValueError("No hands found in the video.")
        return fresh

    def update(self, answers):
        """Apply answers {index: finger}. Returns the other notes that changed: [(index, old)]."""
        fresh = self._assign({**self.kept, **answers})
        changed = []
        for i, (note, new) in enumerate(zip(self.notes, fresh)):
            if i in answers:
                note.update(finger=answers[i], fingerSource="confirmed", fingerConfidence=1.0)
            elif i not in self.kept:
                if note["finger"] is not None and note["finger"] != new["finger"]:
                    changed.append((i, note["finger"]))
                note.update({key: new[key] for key in FIELDS})
        return changed


class Clips:
    """Loads the zoomed picture of every note in the background."""

    def __init__(self, info, keyboard, notes, indexes):
        self.info, self.frames, self.failed = info, {}, False
        kb, white = keyboard, keyboard.white_width
        half = VIEW_KEYS * white / 2
        self.top = max(0, int(kb.top - 4 * white))
        self.bottom = min(info.height, int(kb.bottom + 4 * white))
        self.step = max(1, round(info.fps / 30))
        self.left, self.numbers = {}, {}
        for i in indexes:
            note = notes[i]
            x = np.clip(kb.key_x[note["midi"]] - half, 0, max(0, info.width - 2 * half))
            self.left[i] = int(x)
            start = max(0, int((note["time"] - BEFORE) * info.fps))
            end = int((note["time"] + min(note["duration"], AFTER) + 0.1) * info.fps)
            self.numbers[i] = list(range(start, min(end + 1, info.frames), self.step)) or [info.frames - 1]
        self.width = int(min(2 * half, info.width))
        self.thread = threading.Thread(target=self._load, daemon=True)

    def all_frames(self):
        return {n for numbers in self.numbers.values() for n in numbers}

    def _load(self):
        users = {}
        for i, numbers in self.numbers.items():
            for n in numbers:
                users.setdefault(n, []).append(i)
        cap = cv2.VideoCapture(self.info.path)
        for number in range(max(users, default=-1) + 1):
            if not cap.grab():
                self.failed = True
                break
            if number in users:
                ok, frame = cap.retrieve()
                if not ok:
                    self.failed = True
                    break
                if self.info.scale != 1:
                    frame = cv2.resize(frame, (self.info.width, self.info.height),
                                       interpolation=cv2.INTER_AREA)
                for i in users[number]:
                    x = self.left[i]
                    self.frames[i, number] = frame[self.top:self.bottom, x:x + self.width].copy()
        cap.release()


def measure(video, notes, extra_frames, cache_path, lowest_black=None, log=print):
    """Keyboard, bar speed and hands. Kept in a file, because this takes about a minute.

    extra_frames: function (info, keyboard) -> frame numbers needed besides the note frames.
    """
    video, cache_path = Path(video), Path(cache_path)
    stat = video.stat()
    key = json.dumps([stat.st_size, stat.st_mtime_ns, lowest_black])
    tracks, setup = {}, None
    if cache_path.exists():
        try:
            with np.load(cache_path) as saved:
                if str(saved["key"]) == key:
                    setup = json.loads(str(saved["setup"]))
                    tracks = dict(zip(saved["frames"].tolist(), saved["points"]))
        except (OSError, ValueError, KeyError):
            setup, tracks = None, {}
    if setup:
        fields = setup["keyboard"]
        for name in ("centers", "key_x"):
            fields[name] = {int(m): x for m, x in fields[name].items()}
        keyboard = Keyboard(**fields)
        info = VideoInfo(**{**setup["info"], "path": str(video)})
        speed, landing = setup["speed"], setup["landing"]
    else:
        log("Measuring keyboard and bars...")
        keyboard, info, speed, landing = calibrate(video, lowest_black)
    wanted = set(onset_frames(notes, info.fps)) | set(extra_frames(info, keyboard))
    missing = sorted(n for n in wanted - tracks.keys() if 0 <= n < info.frames)
    if missing:
        log(f"Finding hands in {len(missing)} frames...")
        tracks.update(track_hands(info, keyboard, missing, workers=8))
        plain = lambda value: value.item() if isinstance(value, np.generic) else value
        setup = {"keyboard": {k: {m: float(x) for m, x in v.items()} if isinstance(v, dict)
                              else plain(v) for k, v in vars(keyboard).items()},
                 "info": {k: plain(v) for k, v in vars(info).items()},
                 "speed": float(speed), "landing": float(landing)}
        frames = sorted(tracks)
        np.savez_compressed(cache_path, key=key, setup=json.dumps(setup), frames=frames,
                            points=np.array([tracks[n] for n in frames], np.float32))
    return keyboard, info, speed, landing, tracks


class Review:
    """State of a review: which note is shown, the answers, and the picture to show."""

    def __init__(self, notes_file, model, clips, painter_args, tracks, indexes,
                 corrections, corrections_file):
        self.file, self.model, self.clips, self.tracks = notes_file, model, clips, tracks
        self.notes, self.indexes = notes_file.notes, indexes
        self.corrections, self.corrections_file = corrections, corrections_file
        self.zoom = VIEW_WIDTH / clips.width
        self.painter_args = painter_args
        self.position, self.tick = 0, 0
        self.playback, self.paused, self.done = 0.5, False, not indexes
        self.message = ""
        self.answered = set()
        self.model.update(self.answers())
        self._refresh_painter()

    # Answers

    def answers(self):
        return match_corrections(self.corrections, self.notes)[0]

    def _refresh_painter(self):
        notes = [{"midi": n["midi"], "start": n["time"], "end": n["time"] + n["duration"],
                  "hand": n["hand"], "finger": n["finger"], "source": n["fingerSource"],
                  "confidence": n["fingerConfidence"]} for n in self.notes]
        self.painter = Painter(notes, *self.painter_args, self.zoom)

    def answer(self, finger):
        """Set the finger of the current note, or remove the answer when finger is None."""
        index = self.indexes[self.position]
        note = self.notes[index]
        for key in [k for k in self.corrections if match_corrections({k: 1}, self.notes)[0].get(index)]:
            del self.corrections[key]
        if finger is None:
            self.answered.discard(index)
            self.model.kept.pop(index, None)
        else:
            self.corrections[note["time"], note["midi"]] = finger
            self.answered.add(index)
        save_corrections(self.corrections, self.corrections_file)
        changed = self.model.update(self.answers())
        text = "answer removed" if finger is None else f"finger {finger} saved"
        self.message = f"{note_name(note['midi'])} {note['time']:.2f} s: {text}"
        others = [f"{note_name(self.notes[i]['midi'])} {self.notes[i]['time']:.2f} s "
                  f"{old}->{self.notes[i]['finger']}" for i, old in changed if i != index]
        if others:
            self.message += ".  Also changed: " + ", ".join(others[:3])
            if len(others) > 3:
                self.message += f" and {len(others) - 3} more"
        self._refresh_painter()

    def move(self, step):
        self.position += step
        self.tick = 0
        if self.position >= len(self.indexes):
            self.done = True
        self.position = min(max(self.position, 0), len(self.indexes) - 1)

    def press(self, key):
        """Handle one key code from the window."""
        if ord("1") <= key <= ord("5"):
            self.answer(key - ord("0"))
            self.move(1)
        elif key in ENTER:
            self.answer(self.notes[self.indexes[self.position]]["finger"])
            self.move(1)
        elif key == SPACE:
            self.message = ""
            self.move(1)
        elif key == BACKSPACE:
            self.message = ""
            self.move(-1)
        elif key == ord("0"):
            self.answer(None)
        elif key in (ord("p"), ord("P")):
            self.paused = not self.paused
        elif key in (ord(","), ord(".")):
            self.paused = True
            self.tick += 1 if key == ord(".") else -1
        elif key in (ord("+"), ord("=")):
            self.playback = min(2.0, self.playback * 1.5)
        elif key in (ord("-"), ord("_")):
            self.playback = max(0.1, self.playback / 1.5)
        elif key in (27, ord("q"), ord("Q")):
            self.done = True

    # Picture

    @property
    def delay(self):
        """Milliseconds until the next frame."""
        return max(1, int(1000 * self.clips.step / self.clips.info.fps / self.playback))

    def next_frame(self):
        if not self.paused:
            self.tick += 1

    def picture(self):
        index = self.indexes[self.position]
        note, numbers = self.notes[index], self.clips.numbers[index]
        number = numbers[self.tick % len(numbers)]
        height = int((self.clips.bottom - self.clips.top) * self.zoom)
        screen = np.full((height + 2 * BAR, 2 * VIEW_WIDTH + 4, 3), 30, np.uint8)
        crop = self.clips.frames.get((index, number))
        if crop is None:
            text = "This part of the video could not be read" if self.clips.failed else "Loading..."
            cv2.putText(screen, text, (40, BAR + 60), FONT, 1, WHITE, 2, cv2.LINE_AA)
        else:
            plain, drawn = self._views(crop, index, number, height)
            screen[BAR:BAR + height, :VIEW_WIDTH] = plain
            screen[BAR:BAR + height, VIEW_WIDTH + 4:] = drawn
        self._texts(screen, index, note, number, height)
        return screen

    def _views(self, crop, index, number, height):
        bright = (255 * (crop / 255.0) ** 0.55).astype(np.uint8)
        plain = cv2.resize(bright, (VIEW_WIDTH, height), interpolation=cv2.INTER_CUBIC)
        # Draw on a full-size canvas, so the painter needs no knowledge of the crop.
        info, zoom = self.clips.info, self.zoom
        x, y = int(round(self.clips.left[index] * zoom)), int(round(self.clips.top * zoom))
        canvas = np.zeros((max(int(info.height * zoom), y + height) + 1,
                           max(int(info.width * zoom), x + VIEW_WIDTH) + 1, 3), np.uint8)
        canvas[y:y + height, x:x + VIEW_WIDTH] = plain
        time = number / info.fps
        painter = self.painter
        active = [n for n in painter.notes if n["start"] <= time < n["end"]]
        painter.bars(canvas, time)
        if active:
            painter.keys(canvas, active)
        if number in self.tracks:
            painter.hands(canvas, self.tracks[number], active)
        painter.badges(canvas, active)
        drawn = canvas[y:y + height, x:x + VIEW_WIDTH]

        # Mark the key in the plain view without covering the fingers.
        note = self.notes[index]
        key = int((painter.keyboard.key_x[note["midi"]] - self.clips.left[index]) * zoom)
        down = note["time"] <= time < note["time"] + note["duration"]
        color = (0, 0, 255) if down else (150, 150, 150)
        top = int((painter.keyboard.top - self.clips.top) * zoom)
        bottom = int((painter.keyboard.bottom - self.clips.top) * zoom)
        cv2.arrowedLine(plain, (key, top - 60), (key, top - 6), color, 4, cv2.LINE_AA, 0, 0.35)
        cv2.arrowedLine(plain, (key, bottom + 60), (key, bottom + 6), color, 4, cv2.LINE_AA, 0, 0.35)
        return plain, drawn

    def _texts(self, screen, index, note, number, height):
        def put(text, x, y, color=WHITE, scale=0.65):
            cv2.putText(screen, text, (x, y), FONT, scale, color, 1, cv2.LINE_AA)

        put(f"Note {self.position + 1} of {len(self.indexes)}:  {note_name(note['midi'])}  at "
            f"{note['time']:.2f} s,  {note['hand']} hand", 12, 26, COLORS[note["hand"]], 0.75)
        if note["fingerSource"] == "confirmed":
            put(f"Your answer: finger {note['finger']}", 12, 54, (120, 255, 120))
        else:
            sure = note["fingerConfidence"]
            text = f"Suggestion: finger {note['finger']}"
            text += f"  (confidence {sure:.2f}, {note['fingerSource']})" if sure is not None else ""
            put(text, 12, 54, DOUBT if sure is None or sure < LOW_CONFIDENCE else WHITE)
        put(f"{number / self.clips.info.fps:.2f} s   speed {self.playback:.2f}x"
            f"{'   paused' if self.paused else ''}", VIEW_WIDTH + 16, 26)
        if self.message:
            put(self.message, VIEW_WIDTH + 16, 54, (120, 255, 120), 0.55)
        y = BAR + height
        put("1-5: set finger    Enter: accept suggestion    Space: skip    Backspace: go back    "
            "0: remove answer", 12, y + 26, scale=0.6)
        put("P: pause    , and . : one frame back or forward    - and + : speed    "
            "Q or Esc: stop", 12, y + 52, scale=0.6)


def start_review(video, notes_path, times=(), lowest_black=None, corrections_file=None, log=print):
    """Prepare a review of the doubtful notes, or of the notes that start near `times`."""
    from .corrections import corrections_path

    notes_file = NotesFile(notes_path)
    notes = notes_file.notes
    corrections_file = Path(corrections_file or corrections_path(video))
    corrections = load_corrections(corrections_file)
    fixed, unmatched = match_corrections(corrections, notes)
    for time, midi, _ in unmatched:
        log(f"  No note found for the correction of {note_name(midi)} at {time:.2f} s")
    if times:
        indexes = [i for i, n in enumerate(notes)
                   if any(n["time"] - 0.15 <= t <= n["time"] + max(0.15, n["duration"]) for t in times)]
        if not indexes:
            raise ValueError("No notes are playing at that time.")
    else:
        indexes = [i for i, n in enumerate(notes) if i not in fixed
                   and n["fingerSource"] != "confirmed"
                   and (n["finger"] is None or n["fingerSource"] == "inferred"
                        or (n["fingerConfidence"] is not None
                            and n["fingerConfidence"] < LOW_CONFIDENCE))]
    if not indexes:
        return None

    holder = {}

    def clip_frames(info, keyboard):
        holder["clips"] = Clips(info, keyboard, notes, indexes)
        return holder["clips"].all_frames()

    cache = Path(video).with_name(Path(video).stem + "_hands.npz")
    keyboard, info, speed, landing, tracks = measure(
        video, notes, clip_frames, cache, lowest_black, log)
    clips = holder["clips"]
    model = FingerModel(notes, tracks, keyboard, info.fps, fixed)
    clips.thread.start()
    return Review(notes_file, model, clips, (keyboard, info.fps, speed, landing), tracks,
                  indexes, corrections, corrections_file)
