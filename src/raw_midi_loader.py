"""
Raw MIDI loader that preserves exact note timings without quantization.
"""


def _read_tempo_map(mid):
    """
    Collect tempo changes from all tracks.
    
    Returns:
        list of (tick, seconds, tempo): each tempo applies from its tick onwards
    """
    import mido
    
    changes = {0: 500000}  # MIDI default: 120 BPM
    for track in mid.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == 'set_tempo':
                changes[tick] = msg.tempo
    
    tempo_map = []
    for tick in sorted(changes):
        seconds = 0.0
        if tempo_map:
            last_tick, last_seconds, last_tempo = tempo_map[-1]
            seconds = last_seconds + mido.tick2second(tick - last_tick, mid.ticks_per_beat, last_tempo)
        tempo_map.append((tick, seconds, changes[tick]))
    return tempo_map


def load_midi_with_exact_timings(file_path):
    """
    Load MIDI file with exact note timings (no quantization).
    
    Args:
        file_path: Path to MIDI file
        
    Returns:
        tuple: (notes_list, tempo_bpm, total_duration)
            notes_list: List of dicts with {midi, time, duration, velocity, track}
            tempo_bpm: Tempo in BPM at the start of the file
            total_duration: Total song duration in seconds
    """
    try:
        from bisect import bisect_right
        import mido
    except ImportError:
        print("⚠️ mido library not available. Install with: pip install mido")
        return None, None, None
    
    try:
        mid = mido.MidiFile(file_path)
        
        # Calculate tempo
        tempo_map = _read_tempo_map(mid)
        change_ticks = [change[0] for change in tempo_map]
        
        def to_seconds(tick):
            start_tick, start_seconds, tempo = tempo_map[bisect_right(change_ticks, tick) - 1]
            return start_seconds + mido.tick2second(tick - start_tick, mid.ticks_per_beat, tempo)
        
        bpm = 60000000 / tempo_map[0][2]
        print(f"  Tempo: {bpm:.1f} BPM ({len(tempo_map) - 1} tempo changes)")
        print(f"  Ticks per beat: {mid.ticks_per_beat}")
        
        # Track note on/off for each MIDI note
        active_notes = {}  # {(track_idx, channel, note): (note_on_time, velocity)}
        all_notes = []
        
        for track_idx, track in enumerate(mid.tracks):
            current_time = 0
            for msg in track:
                current_time += msg.time
                time_seconds = to_seconds(current_time)
                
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
