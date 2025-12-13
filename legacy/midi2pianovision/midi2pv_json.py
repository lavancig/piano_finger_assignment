#!/usr/bin/env python3
"""
Convert a MIDI file to a PianoVision-style JSON format.

This script generates JSON files compatible with PianoVision based on real
PianoVision JSON exports.

Dependencies:
    pip install mido
"""

import json
import argparse
from pathlib import Path
from collections import defaultdict

import mido


def parse_args():
    parser = argparse.ArgumentParser(
        description="Convert MIDI to a PianoVision-style JSON file."
    )
    parser.add_argument("midi_file", help="Input .mid file")
    parser.add_argument("json_file", help="Output .json file")
    parser.add_argument("--title", default="Unknown Title", help="Song title")
    parser.add_argument("--artist", default="Unknown Artist", help="Song artist")
    parser.add_argument(
        "--split-note",
        type=int,
        default=60,
        help="MIDI note number used to split hands (<= goes to supportingTracks, > to Right). Default: 60 (Middle C).",
    )
    return parser.parse_args()


# Note name mapping
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

def get_note_name(midi_note):
    """Convert MIDI note number to note name with octave"""
    octave = (midi_note // 12) - 1
    note = NOTE_NAMES[midi_note % 12]
    return f"{note}{octave}"

def get_note_info(midi_note):
    """Get note pitch and octave"""
    octave = (midi_note // 12) - 1
    pitch = NOTE_NAMES[midi_note % 12]
    return pitch, octave

def get_note_length_type(duration_ticks, ticks_per_beat):
    """Estimate note length type based on duration"""
    # Calculate note duration in beats
    duration_beats = duration_ticks / ticks_per_beat
    
    # Map to common note types
    if duration_beats >= 3.5:
        return "whole"
    elif duration_beats >= 1.75:
        return "half"
    elif duration_beats >= 1.4:
        return "dottedquarter"
    elif duration_beats >= 0.875:
        return "quarter"
    elif duration_beats >= 0.7:
        return "dottedquarter"
    elif duration_beats >= 0.4:
        return "dottedeighth"
    elif duration_beats >= 0.25:
        return "eighth"
    elif duration_beats >= 0.2:
        return "dottedsixteenth"
    elif duration_beats >= 0.125:
        return "sixteenth"
    elif duration_beats >= 0.0625:
        return "thirtysecond"
    elif duration_beats >= 0.03125:
        return "sixtyfourth"
    else:
        return "unknown"


class NoteTracker:
    """
    Track currently held notes for a single MIDI channel/track.
    Maps (channel, note) -> (start_time, start_ticks, velocity, note_off_velocity)
    """

    def __init__(self):
        self.active = {}

    def note_on(self, channel, note, t, ticks, velocity):
        self.active[(channel, note)] = (t, ticks, velocity)

    def note_off(self, channel, note, t, ticks, note_off_velocity):
        key = (channel, note)
        if key not in self.active:
            return None
        start_time, start_ticks, velocity = self.active.pop(key)
        return start_time, t, start_ticks, ticks, velocity, note_off_velocity


def extract_midi_data(midi_path):
    """
    Extract comprehensive MIDI data including notes, tempo changes, time signatures, etc.
    Returns a dictionary with all necessary data for PianoVision format.
    """
    mid = mido.MidiFile(midi_path)
    ticks_per_beat = mid.ticks_per_beat

    # Default tempo: 500000 microsec per beat (=120 bpm)
    current_tempo = 500000
    
    # Track tempo changes
    tempos = []
    time_signatures = []
    key_signatures = []
    
    # Track notes
    notes = []
    tracker = NoteTracker()
    
    # Track absolute time
    abs_time_ticks = 0
    abs_time_seconds = 0.0

    for track_idx, track in enumerate(mid.tracks):
        track_time_ticks = 0
        track_time_seconds = 0.0
        local_tempo = current_tempo

        for msg in track:
            track_time_ticks += msg.time
            
            # Convert delta time to seconds
            if msg.time > 0:
                delta_seconds = mido.tick2second(msg.time, ticks_per_beat, local_tempo)
                track_time_seconds += delta_seconds

            if msg.type == "set_tempo":
                local_tempo = msg.tempo
                bpm = mido.tempo2bpm(msg.tempo)
                tempos.append({
                    "bpm": bpm,
                    "ticks": track_time_ticks,
                    "time": track_time_seconds
                })

            elif msg.type == "time_signature":
                time_signatures.append({
                    "measures": 0,  # Will calculate later
                    "ticks": track_time_ticks,
                    "timeSignature": [msg.numerator, msg.denominator]
                })

            elif msg.type == "key_signature":
                key_signatures.append({
                    "key": msg.key,
                    "ticks": track_time_ticks,
                    "time": track_time_seconds
                })

            elif msg.type == "note_on" and msg.velocity > 0:
                tracker.note_on(msg.channel, msg.note, track_time_seconds, track_time_ticks, msg.velocity)

            elif (msg.type == "note_off") or (msg.type == "note_on" and msg.velocity == 0):
                note_off_vel = msg.velocity if msg.type == "note_on" else (getattr(msg, 'velocity', 64) if hasattr(msg, 'velocity') else 64)
                closed = tracker.note_off(msg.channel, msg.note, track_time_seconds, track_time_ticks, note_off_vel)
                if closed:
                    start_time, end_time, start_ticks, end_ticks, velocity, note_off_velocity = closed
                    if end_time <= start_time:
                        continue
                    
                    duration = end_time - start_time
                    duration_ticks = end_ticks - start_ticks
                    
                    notes.append({
                        "midi": msg.note,
                        "time": start_time,
                        "velocity": velocity / 127.0,
                        "duration": duration,
                        "ticks": start_ticks,
                        "durationTicks": duration_ticks,
                        "channel": msg.channel,
                        "noteOffVelocity": note_off_velocity / 127.0,
                    })

    # Sort notes by time
    notes.sort(key=lambda n: n["time"])
    
    # Calculate song length
    song_length = max([n["time"] + n["duration"] for n in notes]) if notes else 0
    
    # Ensure we have at least one tempo
    if not tempos:
        tempos.append({"bpm": 120.0, "ticks": 0, "time": 0})
    
    # Ensure we have at least one time signature
    if not time_signatures:
        time_signatures.append({
            "measures": 0,
            "ticks": 0,
            "timeSignature": [4, 4]
        })

    return {
        "notes": notes,
        "tempos": tempos,
        "timeSignatures": time_signatures,
        "keySignatures": key_signatures,
        "resolution": ticks_per_beat,
        "song_length": song_length,
    }


def calculate_measures(time_signatures, tempos, resolution, song_length):
    """Calculate measure boundaries based on time signatures and tempos"""
    measures = []
    
    if not time_signatures:
        return measures
    
    current_time = 0
    current_ticks = 0
    ts_index = 0
    
    # Get first time signature
    ts = time_signatures[0]
    time_sig = ts["timeSignature"]
    ticks_per_measure = resolution * 4 * (time_sig[0] / time_sig[1])
    
    measure_count = 0
    
    while current_time < song_length:
        # Check if we need to switch time signature
        if ts_index + 1 < len(time_signatures) and current_ticks >= time_signatures[ts_index + 1]["ticks"]:
            ts_index += 1
            ts = time_signatures[ts_index]
            time_sig = ts["timeSignature"]
            ticks_per_measure = resolution * 4 * (time_sig[0] / time_sig[1])
        
        # Find tempo at this time
        tempo = tempos[0]["bpm"]
        for t in tempos:
            if t["ticks"] <= current_ticks:
                tempo = t["bpm"]
            else:
                break
        
        # Calculate measure duration in seconds
        beats_per_measure = time_sig[0]
        seconds_per_beat = 60.0 / tempo
        measure_duration = beats_per_measure * seconds_per_beat
        
        measure_type = 0 if measure_count == 0 else 2
        
        measures.append({
            "time": current_time,
            "timeSignature": time_sig,
            "ticksPerMeasure": int(ticks_per_measure),
            "ticksStart": int(current_ticks),
            "totalTicks": ticks_per_measure,
            "type": measure_type
        })
        
        current_time += measure_duration
        current_ticks += ticks_per_measure
        measure_count += 1
        
        # Safety limit
        if measure_count > 1000:
            break
    
    return measures


def assign_note_groups(notes, time_threshold=0.001):
    """Assign group IDs to notes that play simultaneously (within time_threshold)"""    
    if not notes:
        return notes
    
    # Sort by start time
    sorted_notes = sorted(notes, key=lambda n: n["time"])
    
    current_group = 0
    current_time = sorted_notes[0]["time"]
    
    for note in sorted_notes:
        if abs(note["time"] - current_time) > time_threshold:
            current_group += 1
            current_time = note["time"]
        note["group"] = current_group
    
    return notes


def organize_notes_by_measures(notes, measures, resolution):
    """Organize notes into measures for tracksV2 format"""
    if not measures:
        return []
    
    measure_groups = []
    
    for i, measure in enumerate(measures):
        measure_start = measure["time"]
        measure_end = measures[i + 1]["time"] if i + 1 < len(measures) else float('inf')
        
        # Get notes in this measure
        measure_notes = [n for n in notes if measure_start <= n["time"] < measure_end]
        
        if not measure_notes:
            continue
        
        # Convert notes to tracksV2 format
        formatted_notes = []
        for idx, note in enumerate(measure_notes):
            note_pitch, octave = get_note_info(note["midi"])
            note_name = get_note_name(note["midi"])
            note_length_type = get_note_length_type(note["durationTicks"], resolution)
            
            # Calculate measure-relative position
            measure_bars = (note["ticks"] - measure["ticksStart"]) / measure["ticksPerMeasure"]
            
            formatted_note = {
                "note": note["midi"],
                "durationTicks": note["durationTicks"],
                "noteOffVelocity": note.get("noteOffVelocity", 0),
                "ticksStart": note["ticks"],
                "velocity": note["velocity"],
                "measureBars": measure_bars,
                "duration": note["duration"],
                "noteName": note_name,
                "octave": octave,
                "notePitch": note_pitch,
                "start": note["time"],
                "end": note["time"] + note["duration"],
                "noteLengthType": note_length_type,
                "group": note.get("group", -1),
                "measureInd": i,
                "noteMeasureInd": idx,
                "id": f"r{len(formatted_notes)}"
            }
            formatted_notes.append(formatted_note)
        
        # Determine stem direction (down for higher notes)
        avg_pitch = sum(n["note"] for n in formatted_notes) / len(formatted_notes) if formatted_notes else 60
        direction = "down" if avg_pitch >= 60 else "up"
        
        measure_group = {
            "direction": direction,
            "time": measure_start,
            "timeEnd": measure_end if measure_end != float('inf') else measure_start + 1,
            "timeSignature": measure["timeSignature"],
            "notes": formatted_notes,
            "max": max(n["note"] for n in formatted_notes) if formatted_notes else 0,
            "min": min(n["note"] for n in formatted_notes) if formatted_notes else 0,
            "measureTicksStart": measure["ticksStart"],
            "measureTicksEnd": measure["ticksStart"] + measure["ticksPerMeasure"],
            "rests": [],
            "groups": []
        }
        
        measure_groups.append(measure_group)
    
    return measure_groups


def build_pianovision_json(midi_data, title="Unknown Title", artist="Unknown Artist", split_note=60):
    """
    Build a PianoVision-compatible JSON structure based on real PianoVision exports.
    """
    notes = midi_data["notes"]
    tempos = midi_data["tempos"]
    time_signatures = midi_data["timeSignatures"]
    key_signatures = midi_data["keySignatures"]
    resolution = midi_data["resolution"]
    song_length = midi_data["song_length"]
    
    # Assign groups to simultaneous notes
    notes = assign_note_groups(notes)
    
    # Calculate measures
    measures = calculate_measures(time_signatures, tempos, resolution, song_length)
    
    # Organize all notes by measures for tracksV2.right
    right_measures = organize_notes_by_measures(notes, measures, resolution)
    
    # Format supporting track notes (simpler format) - include ALL notes
    supporting_formatted = []
    for note in notes:
        supporting_formatted.append({
            "midi": note["midi"],
            "time": note["time"],
            "velocity": note["velocity"],
            "duration": note["duration"]
        })
    
    # Build the main structure
    pv_json = {
        "supportingTracks": [
            {
                "notes": supporting_formatted,
                "myInstrument": -5,
                "theirInstrument": 11
            }
        ],
        "start_time": 0,
        "song_length": song_length,
        "resolution": resolution,
        "tempos": tempos,
        "keySignatures": key_signatures,
        "timeSignatures": time_signatures,
        "measures": measures,
        "tracksV2": {
            "right": right_measures,
            "left": []
        },
        "accompanyingInstruments": [-2],
        "accompanyingChannels": [0],
        "accompanyingTracks": [],
        "name": title,
        "artist": artist
    }
    
    return pv_json


def main():
    args = parse_args()

    midi_path = Path(args.midi_file)
    json_path = Path(args.json_file)

    if not midi_path.is_file():
        raise SystemExit(f"MIDI file not found: {midi_path}")

    print(f"Processing MIDI file: {midi_path}")
    midi_data = extract_midi_data(midi_path)
    
    print(f"Found {len(midi_data['notes'])} notes")
    print(f"Song length: {midi_data['song_length']:.2f} seconds")
    
    pv_json = build_pianovision_json(
        midi_data,
        title=args.title,
        artist=args.artist,
        split_note=args.split_note,
    )

    json_path.write_text(json.dumps(pv_json, indent=4), encoding="utf-8")
    print(f"Wrote PianoVision JSON to: {json_path}")


if __name__ == "__main__":
    main()
