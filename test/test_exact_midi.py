from src.midi_loader import load_midi

notes, tempo = load_midi('legacy/midi2pianovision/data/Comptine d`un autre ete - Yann Tiersen.mid')

if notes:
    g4_notes = [n for n in notes if n['midi'] == 67 and 13 <= n['time'] <= 15]
    print('\nG4 notes around 14s with exact timings:')
    for n in g4_notes:
        print(f"  {n['time']:.3f}s - {n['time'] + n['duration']:.3f}s (duration: {n['duration']:.3f}s)")
    
    print('\nAt 14.05s:', 'G4 active' if any(n['time'] <= 14.05 < n['time'] + n['duration'] for n in g4_notes) else 'No G4')
    print('At 14.1s:', 'G4 active' if any(n['time'] <= 14.1 < n['time'] + n['duration'] for n in g4_notes) else 'No G4')
