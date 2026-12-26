"""Write notes with timing and fingering to PianoVision JSON and CSV files."""

import csv
import json

PPQ = 96
BPM = 120  # nominal value, as in the rest of the project; times are kept in seconds
VELOCITY = 0.8  # loudness cannot be read from the picture
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(midi):
    return f"{NAMES[midi % 12]}{midi // 12 - 1}"


def _ticks(seconds):
    return int(round(seconds / 60 * BPM * PPQ))


def write_csv(notes, path):
    fields = ["start", "end", "duration", "midi", "note", "hand", "finger",
              "fingerSource", "fingerConfidence"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fields, extrasaction="ignore")
        writer.writeheader()
        for n in notes:
            writer.writerow({**n, "start": f"{n['time']:.3f}",
                             "end": f"{n['time'] + n['duration']:.3f}",
                             "duration": f"{n['duration']:.3f}", "note": note_name(n["midi"])})


def write_pianovision_json(notes, path, name):
    """Write the format that piano_visualizer.py and PianoVision read."""
    def simple(n):
        return {"midi": n["midi"], "time": n["time"], "velocity": VELOCITY,
                "duration": n["duration"]}

    def track(hand, direction):
        # Notes without a known hand are split at middle C, as in format_converter.py.
        own = [n for n in notes
               if n.get("hand", "right" if n["midi"] >= 60 else "left") == hand]
        if not own:
            return []
        detailed = []
        for i, n in enumerate(own):
            item = {
                "note": n["midi"], "durationTicks": _ticks(n["duration"]),
                "noteOffVelocity": VELOCITY * 0.64, "ticksStart": _ticks(n["time"]),
                "velocity": VELOCITY, "duration": n["duration"],
                "noteName": note_name(n["midi"]), "octave": n["midi"] // 12 - 1,
                "notePitch": NAMES[n["midi"] % 12], "start": n["time"],
                "end": round(n["time"] + n["duration"], 4), "noteLengthType": "eighth",
                "id": f"{hand[0]}{i}", "measureInd": 0, "noteMeasureInd": i,
                "group": 0, "measureBars": [],
            }
            for key in ("finger", "fingerSource", "fingerConfidence"):
                if key in n:
                    item[key] = n[key]
            detailed.append(item)
        return [{"direction": direction, "time": own[0]["time"],
                 "timeEnd": max(d["end"] for d in detailed),
                 "timeSignature": [4, 4], "notes": detailed}]

    length = max((n["time"] + n["duration"] for n in notes), default=0)
    signatures = [{"measures": 0, "ticks": 0, "timeSignature": [4, 4]}]
    everything = [simple(n) for n in notes]
    data = {
        "supportingTracks": [{"notes": everything, "myInstrument": -5, "theirInstrument": 0}],
        "start_time": 0, "song_length": length, "resolution": PPQ,
        "tempos": [{"bpm": BPM, "ticks": 0, "time": 0}],
        "keySignatures": [], "timeSignatures": signatures,
        "measures": [{"time": 0, "timeSignature": [4, 4], "ticksPerMeasure": 4 * PPQ,
                      "ticksStart": 0, "totalTicks": 4 * PPQ, "type": "time"}],
        "tracksV2": {"right": track("right", "up"), "left": track("left", "down")},
        "original": {
            "header": {"keySignatures": [], "meta": [], "name": name, "ppq": PPQ,
                       "tempos": [{"bpm": BPM, "ticks": 0}], "timeSignatures": signatures},
            "tracks": [{"channel": 0, "controlChanges": {}, "pitchBends": [],
                        "instrument": {"family": "piano", "number": 0,
                                       "name": "acoustic grand piano"},
                        "name": "Piano", "notes": everything, "endOfTrackTicks": _ticks(length)}],
        },
        "accompanyingInstruments": [-2], "accompanyingChannels": [0], "accompanyingTracks": [],
        "name": name, "artist": "Unknown",
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
