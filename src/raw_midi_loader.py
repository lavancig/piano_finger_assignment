"""
Raw MIDI loader that preserves exact note timings without quantization.
"""

def load_midi_with_exact_timings(file_path):
    """
    Load MIDI file with exact note timings (no quantization).
    
    Args:
        file_path: Path to MIDI file
        
    Returns:
        tuple: (notes_list, tempo_bpm, total_duration)
            notes_list: List of dicts with {midi, time, duration, velocity, track}
            tempo_bpm: Tempo in BPM
            total_duration: Total song duration in seconds
    """
    try:
        import mido
    except ImportError:
        print("⚠️ mido library not available. Install with: pip install mido")
        return None, None, None
    
    try:
        mid = mido.MidiFile(file_path)
        
        # Calculate tempo
        tempo = 500000  # Default 120 BPM (500000 microseconds per beat)
        for track in mid.tracks:
            for msg in track:
                if msg.type == 'set_tempo':
                    tempo = msg.tempo
                    break
            if tempo != 500000:
                break
        
        bpm = 60000000 / tempo
        print(f"  Tempo: {bpm:.1f} BPM")
        print(f"  Ticks per beat: {mid.ticks_per_beat}")
        
        # Track note on/off for each MIDI note
        active_notes = {}  # {(track_idx, channel, note): (note_on_time, velocity)}
        all_notes = []
        
        for track_idx, track in enumerate(mid.tracks):
            current_time = 0
            for msg in track:
                current_time += msg.time
                time_seconds = mido.tick2second(current_time, mid.ticks_per_beat, tempo)
                
                if msg.type == 'note_on' and msg.velocity > 0:
                    # Note starts
                    key = (track_idx, msg.channel, msg.note)
                    active_notes[key] = (time_seconds, msg.velocity)
                elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
                    # Note ends
                    key = (track_idx, msg.channel, msg.note)
                    if key in active_notes:
                        start_time, velocity = active_notes[key]
                        duration = time_seconds - start_time
                        all_notes.append({
                            'midi': msg.note,
                            'time': start_time,
                            'duration': duration,
                            'velocity': velocity / 127.0,  # Normalize to 0-1
                            'track': track_idx,
                            'channel': msg.channel
                        })
                        del active_notes[key]
        
        # Sort by time
        all_notes.sort(key=lambda n: n['time'])
        
        # Calculate total duration
        total_duration = max((n['time'] + n['duration'] for n in all_notes), default=0)
        
        print(f"  Loaded {len(all_notes)} notes (exact timings)")
        print(f"  Duration: {total_duration:.2f} seconds")
        
        return all_notes, bpm, total_duration
        
    except Exception as e:
        print(f"⚠️ Error loading MIDI with exact timings: {e}")
        import traceback
        traceback.print_exc()
        return None, None, None
