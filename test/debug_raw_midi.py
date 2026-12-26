"""
Debug script to check raw MIDI note timings using mido.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.raw_midi_loader import load_midi_with_exact_timings

if len(sys.argv) < 2:
    print("Usage: python debug_raw_midi.py <midi_file>")
    sys.exit(1)

midi_file = sys.argv[1]

print(f"Loading MIDI file: {midi_file}")
notes, _, _ = load_midi_with_exact_timings(midi_file)
if notes is None:
    sys.exit(1)

all_notes = [{
    'track': n['track'],
    'midi': n['midi'],
    'start': n['time'],
    'end': n['time'] + n['duration'],
    'duration': n['duration']
} for n in notes]

# Filter G4 and F4 notes around 14 seconds
print("\n=== G4 (MIDI 67) and F4 (MIDI 65) notes around 14 seconds ===\n")
target_notes = [n for n in all_notes if n['midi'] in [65, 67] and 13 <= n['start'] <= 15]
target_notes.sort(key=lambda n: n['start'])

for note in target_notes:
    note_name = "G4" if note['midi'] == 67 else "F4"
    print(f"{note_name} (track {note['track']}):")
    print(f"  Start: {note['start']:.3f}s")
    print(f"  End: {note['end']:.3f}s")
    print(f"  Duration: {note['duration']:.3f}s")
    print()

# Check what's active at specific times
print("=== NOTES ACTIVE AT SPECIFIC TIMES ===")
for check_time in [14.05, 14.1]:
    print(f"\nAt {check_time}s:")
    active = [n for n in target_notes if n['start'] <= check_time < n['end']]
    if active:
        for n in active:
            note_name = "G4" if n['midi'] == 67 else "F4"
            print(f"  {note_name}: {n['start']:.3f}s - {n['end']:.3f}s")
    else:
        print("  No notes active")

# Check for overlaps
print("\n=== CHECKING FOR OVERLAPS ===")
for i, note in enumerate(target_notes):
    for j in range(i + 1, len(target_notes)):
        other = target_notes[j]
        if note['midi'] == other['midi'] and note['end'] > other['start'] + 0.001:
            note_name = "G4" if note['midi'] == 67 else "F4"
            print(f"⚠️ OVERLAP: {note_name}")
            print(f"   Note 1: {note['start']:.3f}s - {note['end']:.3f}s")
            print(f"   Note 2: {other['start']:.3f}s - {other['end']:.3f}s")
            print(f"   Overlap: {note['end'] - other['start']:.3f}s")
            print()
