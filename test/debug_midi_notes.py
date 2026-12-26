"""
Debug script to check MIDI note timings.
"""

from music21 import converter
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if len(sys.argv) < 2:
    print("Usage: python debug_midi_notes.py <midi_file>")
    sys.exit(1)

midi_file = sys.argv[1]

print(f"Loading MIDI file: {midi_file}")
score = converter.parse(midi_file)

# Get tempo
tempo_bpm = 120
tempo_mark = score.flatten().getElementsByClass('MetronomeMark')
if tempo_mark:
    tempo_bpm = tempo_mark[0].number
seconds_per_quarter = 60.0 / tempo_bpm

print(f"Tempo: {tempo_bpm} BPM")
print(f"\nNotes around 14 seconds (checking G4 = MIDI 67 and F4 = MIDI 65):\n")

# Collect all notes around 14 seconds for checking overlaps
all_notes_around_14 = []

# Check all notes
for part in score.parts:
    for element in part.flatten().notesAndRests:
        if not element.isRest:
            if element.isNote:
                time_seconds = element.offset * seconds_per_quarter
                duration_seconds = element.quarterLength * seconds_per_quarter
                end_time = time_seconds + duration_seconds
                
                # Check notes around 14 seconds
                if (element.pitch.midi in [65, 67]) and 13 <= time_seconds <= 15:
                    note_name = "G4" if element.pitch.midi == 67 else "F4"
                    print(f"{note_name} (MIDI {element.pitch.midi}):")
                    print(f"  Start: {time_seconds:.3f}s")
                    print(f"  Duration: {duration_seconds:.3f}s")
                    print(f"  End: {end_time:.3f}s")
                    print(f"  Tie: {element.tie}")
                    print()
                    all_notes_around_14.append({
                        'midi': element.pitch.midi,
                        'name': note_name,
                        'start': time_seconds,
                        'end': end_time,
                        'duration': duration_seconds
                    })
            elif element.isChord:
                time_seconds = element.offset * seconds_per_quarter
                duration_seconds = element.quarterLength * seconds_per_quarter
                end_time = time_seconds + duration_seconds
                
                for pitch in element.pitches:
                    if pitch.midi in [65, 67] and 13 <= time_seconds <= 15:
                        note_name = "G4" if pitch.midi == 67 else "F4"
                        print(f"{note_name} (MIDI {pitch.midi}) in chord:")
                        print(f"  Start: {time_seconds:.3f}s")
                        print(f"  Duration: {duration_seconds:.3f}s")
                        print(f"  End: {end_time:.3f}s")
                        print(f"  Tie: {element.tie}")
                        print()
                        all_notes_around_14.append({
                            'midi': pitch.midi,
                            'name': note_name,
                            'start': time_seconds,
                            'end': end_time,
                            'duration': duration_seconds
                        })

# Check for overlaps
print("\n=== CHECKING FOR OVERLAPS ===")
all_notes_around_14.sort(key=lambda n: (n['midi'], n['start']))
for i, note in enumerate(all_notes_around_14):
    for j in range(i + 1, len(all_notes_around_14)):
        other = all_notes_around_14[j]
        # Check if same pitch and overlapping
        if note['midi'] == other['midi']:
            if note['end'] > other['start'] + 0.001:  # Small tolerance
                print(f"⚠️ OVERLAP DETECTED: {note['name']}")
                print(f"   Note 1: {note['start']:.3f}s - {note['end']:.3f}s")
                print(f"   Note 2: {other['start']:.3f}s - {other['end']:.3f}s")
                print(f"   Overlap: {note['end'] - other['start']:.3f}s")
                print()

print("\nNow checking what the parser sees:")
from src.musicxml_parser import parse_musicxml_to_notes
from piano_visualizer import Note

notes, _, _ = parse_musicxml_to_notes(score, Note)

print(f"\nParsed {len(notes)} total notes")
print(f"\nG4 and F4 notes around 14 seconds after parsing:\n")

parsed_notes_around_14 = []
for note in notes:
    if note.midi in [65, 67] and 13 <= note.time <= 15:
        note_name = "G4" if note.midi == 67 else "F4"
        print(f"{note_name} (MIDI {note.midi}):")
        print(f"  Start: {note.time:.3f}s")
        print(f"  Duration: {note.duration:.3f}s")
        print(f"  End: {note.time + note.duration:.3f}s")
        print()
        parsed_notes_around_14.append({
            'midi': note.midi,
            'name': note_name,
            'start': note.time,
            'end': note.time + note.duration,
            'duration': note.duration
        })

# Check for overlaps after parsing
print("\n=== CHECKING FOR OVERLAPS AFTER PARSING ===")
parsed_notes_around_14.sort(key=lambda n: (n['midi'], n['start']))
for i, note in enumerate(parsed_notes_around_14):
    for j in range(i + 1, len(parsed_notes_around_14)):
        other = parsed_notes_around_14[j]
        # Check if same pitch and overlapping
        if note['midi'] == other['midi']:
            if note['end'] > other['start'] + 0.001:
                print(f"⚠️ OVERLAP DETECTED: {note['name']}")
                print(f"   Note 1: {note['start']:.3f}s - {note['end']:.3f}s")
                print(f"   Note 2: {other['start']:.3f}s - {other['end']:.3f}s")
                print(f"   Overlap: {note['end'] - other['start']:.3f}s")
                print()

# Check what's playing at 14.05s and 14.1s
print("\n=== NOTES ACTIVE AT SPECIFIC TIMES ===")
for check_time in [14.05, 14.1]:
    print(f"\nAt {check_time}s:")
    active = [n for n in parsed_notes_around_14 if n['start'] <= check_time < n['end']]
    if active:
        for n in active:
            print(f"  {n['name']}: {n['start']:.3f}s - {n['end']:.3f}s")
    else:
        print("  No notes active")
