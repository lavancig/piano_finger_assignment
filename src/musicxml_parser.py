"""
MusicXML score parser module.

Handles parsing music21 Score objects into Note objects with hand assignments.
"""


def parse_musicxml_to_notes(score, note_class, existing_hand_overrides=None, existing_finger_assignments=None):
    """
    Parse a music21 Score object into a list of Note objects.
    
    Handles:
    - Tempo extraction
    - Hand assignment from staves
    - Tied note merging
    - Duplicate note removal (from multiple voices)
    
    Args:
        score: music21.stream.Score object
        note_class: The Note class to instantiate (from constants.py)
        existing_hand_overrides: Optional dict of hand overrides from JSON
        existing_finger_assignments: Optional dict of finger assignments from JSON
        
    Returns:
        tuple: (notes_list, note_hand_overrides, note_finger_assignments)
            - notes_list: List of Note objects sorted by time
            - note_hand_overrides: dict mapping (midi, time) to hand
            - note_finger_assignments: dict mapping (midi, time) to finger
    """
    note_hand_overrides = existing_hand_overrides if existing_hand_overrides else {}
    note_finger_assignments = existing_finger_assignments if existing_finger_assignments else {}
    
    print("Parsing notes from MusicXML...")
    notes = []
    
    # Get tempo once for efficiency
    tempo_bpm = 120
    tempo_mark = score.flatten().getElementsByClass('MetronomeMark')
    if tempo_mark:
        tempo_bpm = tempo_mark[0].number
    seconds_per_quarter = 60.0 / tempo_bpm
    
    # Build a map of (midi, time) -> hand from parts/staves
    parts = score.parts
    staff_hand_map = {}  # Temporary map to track which staff each note comes from
    
    # Process each part to determine which hand it represents
    for part_idx, part in enumerate(parts):
        # Heuristic: check clef (treble=right, bass=left) or use order
        hand = 'right'
        clefs = part.flatten().getElementsByClass('Clef')
        if clefs:
            clef_name = clefs[0].name.lower()
            if 'bass' in clef_name:
                hand = 'left'
            elif 'treble' in clef_name:
                hand = 'right'
        elif part_idx > 0:  # If no clef, second part is typically left hand
            hand = 'left'
        
        # Store in temporary map with exact time values
        for element in part.flatten().notes:
            time_seconds = element.offset * seconds_per_quarter
            if element.isNote:
                midi = element.pitch.midi
                staff_hand_map[(midi, time_seconds)] = hand
            elif element.isChord:
                for pitch in element.pitches:
                    midi = pitch.midi
                    staff_hand_map[(midi, time_seconds)] = hand
    
    # Collect all notes, handling ties
    raw_notes = []
    seen_notes = set()  # Track (midi, time, duration) to avoid duplicates from multiple voices/staves
    
    print("  Collecting notes from score...")
    # Collect notes from each part separately to preserve proper timing
    # Don't use score.flatten() as it processes parts sequentially
    all_elements = []
    for part in parts:
        for element in part.flatten().notes:
            all_elements.append((element, element.offset * seconds_per_quarter))
    
    # Sort by time to process notes in chronological order
    all_elements.sort(key=lambda x: x[1])
    print(f"  Found {len(all_elements)} note elements")
    
    for idx, (element, time_seconds) in enumerate(all_elements):
        if idx % 1000 == 0 and idx > 0:
            print(f"  Processing element {idx}/{len(all_elements)}...")
        # Convert duration from quarter notes to seconds
        duration_seconds = element.quarterLength * seconds_per_quarter
        velocity = element.volume.velocity / 127.0 if element.volume.velocity else 0.8
        
        if element.isNote:
            midi = element.pitch.midi
            tie_type = element.tie.type if element.tie else None
            
            # Extract fingering if present
            finger = None
            for articulation in element.articulations:
                if articulation.__class__.__name__ == 'Fingering':
                    finger = articulation.fingerNumber
                    break
            
            # Skip if we've already seen this exact note (from another voice/staff)
            # Include duration in the key to distinguish between overlapping notes of different lengths
            note_id = (midi, round(time_seconds, 4), round(duration_seconds, 4))
            if note_id not in seen_notes:
                seen_notes.add(note_id)
                raw_notes.append({
                    'midi': midi,
                    'time': time_seconds,
                    'duration': duration_seconds,
                    'velocity': velocity,
                    'tie': tie_type,
                    'finger': finger
                })
        
        elif element.isChord:
            # Handle chords - create a separate note for each pitch
            # Extract fingerings for chord (can have multiple, one per note)
            chord_fingerings = {}
            for articulation in element.articulations:
                if articulation.__class__.__name__ == 'Fingering':
                    # For chords, we can't easily map fingering to specific pitches
                    # This is a limitation - in practice, fingering in chords is complex
                    pass
            
            for pitch in element.pitches:
                midi = pitch.midi
                # Check if this pitch has a tie
                tie_type = None
                for p in element.pitches:
                    if p.midi == midi and hasattr(p, 'tie') and p.tie:
                        tie_type = p.tie.type
                        break
                
                # Skip if we've already seen this exact note
                note_id = (midi, round(time_seconds, 4), round(duration_seconds, 4))
                if note_id not in seen_notes:
                    seen_notes.add(note_id)
                    raw_notes.append({
                        'midi': midi,
                        'time': time_seconds,
                        'duration': duration_seconds,
                        'velocity': velocity,
                        'tie': tie_type,
                        'finger': None  # Chord fingering not supported yet
                    })
    
    # Sort raw notes by time first, then by pitch to handle ties correctly
    print(f"  Collected {len(raw_notes)} unique notes, sorting...")
    raw_notes.sort(key=lambda n: (n['time'], n['midi']))
    
    # Merge tied notes
    print(f"  Merging tied notes...")
    i = 0
    merged_count = 0
    total_notes = len(raw_notes)
    while i < len(raw_notes):
        note = raw_notes[i]
        
        # If this note has a 'start' or 'continue' tie, look for continuation
        if note['tie'] in ['start', 'continue']:
            original_duration = note['duration']
            # Find all subsequent tied notes with same MIDI
            total_duration = note['duration']
            expected_next_time = note['time'] + total_duration
            j = i + 1
            merged_segments = 0
            
            # Only look at notes that could be the continuation
            while j < len(raw_notes):
                next_note = raw_notes[j]
                
                # If we've gone past where the tied note should be, stop looking
                if next_note['time'] > expected_next_time + 0.01:
                    break
                
                # Check if it's the same pitch and continues the tie at the expected time
                if (next_note['midi'] == note['midi'] and 
                    abs(next_note['time'] - expected_next_time) < 0.01 and
                    next_note['tie'] in ['continue', 'stop']):
                    total_duration += next_note['duration']
                    expected_next_time = next_note['time'] + next_note['duration']
                    raw_notes.pop(j)
                    merged_segments += 1
                    if next_note['tie'] == 'stop':
                        break
                    # Don't increment j since we removed an element
                else:
                    j += 1
            
            if merged_segments > 0:
                merged_count += 1
            
            note['duration'] = total_duration
            note['tie'] = None
        
        # Move to next note
        i += 1
    
    if merged_count > 0:
        print(f"  ✓ Merged {merged_count} tied note sequences")
    
    # Convert raw notes to Note objects
    print(f"  Creating Note objects...")
    for note in raw_notes:
        # Store hand assignment from staff if it was in the map
        # But don't overwrite existing overrides (e.g., from JSON metadata)
        note_key = (note['midi'], note['time'])
        if note_key in staff_hand_map and note_key not in note_hand_overrides:
            note_hand_overrides[note_key] = staff_hand_map[note_key]
        
        # Use finger from MusicXML if present, otherwise check assignments dict
        finger = note.get('finger') or note_finger_assignments.get(note_key)
        
        # Store finger in assignments dict if found in MusicXML
        if note.get('finger'):
            note_finger_assignments[note_key] = note['finger']
        
        notes.append(note_class(note['midi'], note['time'], note['duration'], 
                              note['velocity'], None, finger))
    
    # Sort notes by time
    notes.sort(key=lambda n: n.time)
    
    print(f"✓ Loaded {len(notes)} notes")
    if notes:
        print(f"  Duration: {notes[-1].time + notes[-1].duration:.2f} seconds")
    
    return notes, note_hand_overrides, note_finger_assignments
