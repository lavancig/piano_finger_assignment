"""
Debug script to check raw MIDI note timings using mido.
"""

import sys

try:
    import mido
except ImportError:
    print("Installing mido...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "mido"])
    import mido

if len(sys.argv) < 2:
    print("Usage: python debug_raw_midi.py <midi_file>")
    sys.exit(1)

midi_file = sys.argv[1]

print(f"Loading MIDI file: {midi_file}")
mid = mido.MidiFile(midi_file)

print(f"Ticks per beat: {mid.ticks_per_beat}")
print(f"Number of tracks: {len(mid.tracks)}")

# Calculate tempo
tempo = 500000  # Default 120 BPM
for track in mid.tracks:
    for msg in track:
        if msg.type == 'set_tempo':
            tempo = msg.tempo
            break

bpm = 60000000 / tempo
print(f"Tempo: {bpm:.1f} BPM")

# Track note on/off for each MIDI note
active_notes = {}  # {(track_idx, note): note_on_time}
all_notes = []

current_time = 0
for track_idx, track in enumerate(mid.tracks):
    current_time = 0
    for msg in track:
        current_time += msg.time
        time_seconds = mido.tick2second(current_time, mid.ticks_per_beat, tempo)
        
        if msg.type == 'note_on' and msg.velocity > 0:
            # Note starts
            active_notes[(track_idx, msg.note)] = time_seconds
        elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
            # Note ends
            key = (track_idx, msg.note)
            if key in active_notes:
                start_time = active_notes[key]
                duration = time_seconds - start_time
                all_notes.append({
                    'track': track_idx,
                    'midi': msg.note,
                    'start': start_time,
                    'end': time_seconds,
                    'duration': duration
                })
                del active_notes[key]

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
