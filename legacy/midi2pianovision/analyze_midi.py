import mido

mid = mido.MidiFile('Comptine d`un autre ete - Yann Tiersen.mid')
print(f'Tracks: {len(mid.tracks)}')
print(f'Ticks per beat: {mid.ticks_per_beat}')
print()

for i, track in enumerate(mid.tracks):
    note_events = [m for m in track if m.type in ['note_on', 'note_off']]
    print(f'Track {i}: {len(note_events)} note events')
    
    # Get unique notes in this track
    notes = set()
    for msg in note_events:
        if msg.type == 'note_on' and msg.velocity > 0:
            notes.add(msg.note)
    
    if notes:
        print(f'  Notes: {min(notes)} to {max(notes)}')
        print(f'  Example notes: {sorted(list(notes))[:10]}')
    print()
