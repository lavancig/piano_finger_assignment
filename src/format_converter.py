"""
Format Converter Module
Handles conversion between MIDI, MusicXML, and Pianovision JSON formats.

Supports:
- MIDI → MusicXML
- Pianovision JSON → MusicXML  
- MusicXML → Pianovision JSON
"""

import json
import traceback


def pianovision_json_to_musicxml(json_data):
    """Convert pianovision JSON format to MusicXML using music21.
    
    Args:
        json_data: Dictionary loaded from pianovision JSON file
        
    Returns:
        music21.stream.Score object
    """
    try:
        from music21 import stream, note as m21note, tempo, meter
        
        score = stream.Score()
        
        # Try to extract notes from various JSON formats
        all_notes = []
        notes_loaded = False
        
        # Check for tracksV2 format (newer format) - this is the primary format
        if 'tracksV2' in json_data:
            tracks_v2 = json_data['tracksV2']
            for hand in ['left', 'right']:
                if hand in tracks_v2:
                    for track in tracks_v2[hand]:
                        if 'notes' in track:
                            for note_data in track['notes']:
                                note_dict = {
                                    'midi': note_data.get('note', note_data.get('midi', 60)),
                                    'time': note_data.get('start', note_data.get('time', 0)),
                                    'duration': note_data.get('duration', 0.5),
                                    'velocity': note_data.get('velocity', 0.8),
                                    'hand': hand
                                }
                                # Include finger if present
                                if 'finger' in note_data:
                                    note_dict['finger'] = note_data['finger']
                                all_notes.append(note_dict)
                                notes_loaded = True
        
        # Only check other formats if tracksV2 didn't have notes
        # Check for supportingTracks
        if not notes_loaded and 'supportingTracks' in json_data:
            for track in json_data['supportingTracks']:
                if 'notes' in track:
                    for note_data in track['notes']:
                        all_notes.append({
                            'midi': note_data.get('midi', note_data.get('note', 60)),
                            'time': note_data.get('time', note_data.get('start', 0)),
                            'duration': note_data.get('duration', 0.5),
                            'velocity': note_data.get('velocity', 0.8)
                        })
        
        # Check for main notes array
        if not notes_loaded and 'notes' in json_data:
            for note_data in json_data['notes']:
                all_notes.append({
                    'midi': note_data.get('midi', note_data.get('note', 60)),
                    'time': note_data.get('time', note_data.get('start', 0)),
                    'duration': note_data.get('duration', 0.5),
                    'velocity': note_data.get('velocity', 0.8)
                })
                notes_loaded = True
        
        # Check for tracks
        if not notes_loaded and 'tracks' in json_data:
            for track in json_data['tracks']:
                if 'notes' in track:
                    for note_data in track['notes']:
                        all_notes.append({
                            'midi': note_data.get('midi', note_data.get('note', 60)),
                            'time': note_data.get('time', note_data.get('start', 0)),
                            'duration': note_data.get('duration', 0.5),
                            'velocity': note_data.get('velocity', 0.8)
                        })
        
        if not all_notes:
            print("⚠️ No notes found in JSON file")
            return score
        
        # Load hand overrides from JSON if available (legacy format)
        note_hand_overrides = {}
        if 'noteHandOverrides' in json_data:
            for key_str, hand in json_data['noteHandOverrides'].items():
                midi, time = key_str.split(',')
                note_hand_overrides[(int(midi), float(time))] = hand
        
        # Load finger assignments from notes in tracksV2 (primary source)
        # This will be populated as we process notes above
        
        # Create two parts for piano (right and left hand)
        from music21 import clef, layout
        
        right_hand_part = stream.Part()
        right_hand_part.partName = "Piano Right Hand"
        right_hand_part.insert(0, clef.TrebleClef())
        right_hand_part.insert(0, meter.TimeSignature('4/4'))
        
        left_hand_part = stream.Part()
        left_hand_part.partName = "Piano Left Hand"
        left_hand_part.insert(0, clef.BassClef())
        left_hand_part.insert(0, meter.TimeSignature('4/4'))
        
        # Sort notes by time
        all_notes.sort(key=lambda n: n['time'])
        
        # Debug: Check note distribution
        print(f"📊 Loaded {len(all_notes)} notes total")
        if all_notes:
            right_count = sum(1 for n in all_notes if n.get('hand') == 'right')
            left_count = sum(1 for n in all_notes if n.get('hand') == 'left')
            print(f"   Right hand: {right_count}, Left hand: {left_count}")
            print(f"   Time range: {all_notes[0]['time']:.3f} to {all_notes[-1]['time']:.3f}")
            print(f"   First 5 notes: {[(n['midi'], n['time'], n.get('hand', '?')) for n in all_notes[:5]]}")
        
        # Assume 120 BPM for conversion
        tempo_bpm = 120
        seconds_per_quarter = 60.0 / tempo_bpm
        
        # Quantize durations to 1/64th notes to avoid fractional precision errors
        def quantize_to_64th(value):
            """Round to nearest 64th note to avoid precision issues."""
            return round(value * 64) / 64
        
        # Load finger assignments from JSON if available
        note_finger_assignments = {}
        if 'noteFingerAssignments' in json_data:
            from music21 import articulations
            for key_str, finger in json_data['noteFingerAssignments'].items():
                midi, time = key_str.split(',')
                note_finger_assignments[(int(midi), float(time))] = finger
        
        # Convert to music21 notes with proper offsets
        # Distribute notes to appropriate staff based on hand assignment
        for note_data in all_notes:
            midi_num = note_data['midi']
            offset_seconds = note_data['time']
            duration_seconds = note_data['duration']
            velocity = int(note_data['velocity'] * 127) if note_data['velocity'] <= 1 else int(note_data['velocity'])
            
            # Convert to quarter notes and quantize
            offset_quarters = quantize_to_64th(offset_seconds / seconds_per_quarter)
            duration_quarters = quantize_to_64th(duration_seconds / seconds_per_quarter)
            
            # Ensure minimum duration
            if duration_quarters < 0.015625:  # 1/64th
                duration_quarters = 0.015625
            
            n = m21note.Note(midi_num)
            n.quarterLength = duration_quarters
            n.volume.velocity = velocity
            
            # Determine which staff based on hand assignment
            # Priority: 1) 'hand' in note_data (from tracksV2), 2) noteHandOverrides (legacy), 3) default heuristic
            note_key = (midi_num, offset_seconds)
            if 'hand' in note_data:
                hand = note_data['hand']
            elif note_key in note_hand_overrides:
                hand = note_hand_overrides[note_key]
            else:
                # Default: notes above middle C (60) go to right hand
                hand = 'right' if midi_num >= 60 else 'left'
            
            # Add fingering if present
            if 'finger' in note_data:
                from music21 import articulations
                fingering = articulations.Fingering(note_data['finger'])
                n.articulations.append(fingering)
            elif note_key in note_finger_assignments:
                from music21 import articulations
                fingering = articulations.Fingering(note_finger_assignments[note_key])
                n.articulations.append(fingering)
            
            # Insert into appropriate part
            if hand == 'right':
                right_hand_part.insert(offset_quarters, n)
            else:
                left_hand_part.insert(offset_quarters, n)
        
        # Add parts to score
        score.append(right_hand_part)
        score.append(left_hand_part)
        
        # Create piano staff group
        sg = layout.StaffGroup([right_hand_part, left_hand_part], name='Piano', symbol='brace')
        score.insert(0, sg)
        
        # Add tempo marking
        score.insert(0, tempo.MetronomeMark(number=tempo_bpm))
        
        return score
        
    except ImportError:
        print("⚠️ music21 library not available. Install with: pip install music21")
        return None
    except Exception as e:
        print(f"⚠️ Error converting JSON to MusicXML: {e}")
        traceback.print_exc()
        return None


def midi_to_musicxml(midi_path):
    """Convert MIDI file to MusicXML using music21.
    
    Args:
        midi_path: Path to MIDI file
        
    Returns:
        music21.stream.Score object
    """
    try:
        from music21 import converter
        
        print(f"Converting MIDI to MusicXML: {midi_path}")
        score = converter.parse(midi_path)
        return score
        
    except ImportError:
        print("⚠️ music21 library not available. Install with: pip install music21")
        return None
    except Exception as e:
        print(f"⚠️ Error converting MIDI to MusicXML: {e}")
        traceback.print_exc()
        return None


def musicxml_to_pianovision_json(score, note_hand_overrides=None, note_finger_assignments=None):
    """Convert MusicXML (music21 Score) to pianovision JSON format.
    
    Args:
        score: music21.stream.Score object
        note_hand_overrides: Dict of {(midi, time): 'left'/'right'}
        note_finger_assignments: Dict of {(midi, time): finger_number}
        
    Returns:
        Dictionary in pianovision JSON format with tracksV2
    """
    try:
        note_hand_overrides = note_hand_overrides or {}
        note_finger_assignments = note_finger_assignments or {}
        
        # Get tempo
        tempo_bpm = 120
        tempo_mark = score.flatten().getElementsByClass('MetronomeMark')
        if tempo_mark:
            tempo_bpm = tempo_mark[0].number
        seconds_per_quarter = 60.0 / tempo_bpm
        ppq = 96  # Parts per quarter note
        
        # Helper function to convert MIDI number to note name
        def midi_to_name(midi_num):
            note_names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
            octave = (midi_num // 12) - 1
            note = note_names[midi_num % 12]
            return f"{note}{octave}"
        
        # Collect notes for each hand
        right_notes = []
        left_notes = []
        
        # Iterate through parts
        parts = score.getElementsByClass('Part')
        for part_idx, part in enumerate(parts):
            # Determine hand based on clef
            clef_elements = part.getElementsByClass('Clef')
            if clef_elements:
                from music21 import clef
                first_clef = clef_elements[0]
                part_hand = 'left' if isinstance(first_clef, clef.BassClef) else 'right'
            else:
                part_hand = 'right' if part_idx == 0 else 'left'
            
            for element in part.flatten().notes:
                time_seconds = element.offset * seconds_per_quarter
                duration_seconds = element.quarterLength * seconds_per_quarter
                velocity = element.volume.velocity / 127.0 if element.volume.velocity else 0.8
                
                if element.isNote:
                    ticks = int((time_seconds / 60.0) * tempo_bpm * ppq)
                    duration_ticks = int((duration_seconds / 60.0) * tempo_bpm * ppq)
                    
                    # Simple note for supportingTracks
                    simple_note = {
                        "midi": element.pitch.midi,
                        "time": time_seconds,
                        "velocity": velocity,
                        "duration": duration_seconds
                    }
                    
                    # Check for finger assignment
                    note_key = (element.pitch.midi, time_seconds)
                    finger = None
                    if element.articulations:
                        from music21 import articulations
                        for art in element.articulations:
                            if isinstance(art, articulations.Fingering):
                                finger = art.fingerNumber
                                break
                    if finger is None and note_key in note_finger_assignments:
                        finger = note_finger_assignments[note_key]
                    
                    # Detailed note for tracksV2
                    detailed_note = {
                        "note": element.pitch.midi,
                        "durationTicks": duration_ticks,
                        "noteOffVelocity": velocity * 0.64,  # Approximate
                        "ticksStart": ticks,
                        "velocity": velocity,
                        "duration": duration_seconds,
                        "noteName": midi_to_name(element.pitch.midi),
                        "octave": (element.pitch.midi // 12) - 1,
                        "notePitch": midi_to_name(element.pitch.midi)[:-1],
                        "start": time_seconds,
                        "end": time_seconds + duration_seconds,
                        "noteLengthType": "eighth"  # Simplified
                    }
                    
                    if finger is not None:
                        detailed_note["finger"] = finger
                    
                    # Add to appropriate hand
                    if part_hand == 'right':
                        right_notes.append((simple_note, detailed_note))
                    else:
                        left_notes.append((simple_note, detailed_note))
                
                elif element.isChord:
                    ticks = int((time_seconds / 60.0) * tempo_bpm * ppq)
                    duration_ticks = int((duration_seconds / 60.0) * tempo_bpm * ppq)
                    
                    for pitch in element.pitches:
                        # Simple note for supportingTracks
                        simple_note = {
                            "midi": pitch.midi,
                            "time": time_seconds,
                            "velocity": velocity,
                            "duration": duration_seconds
                        }
                        
                        note_key = (pitch.midi, time_seconds)
                        finger = None
                        if element.articulations:
                            from music21 import articulations
                            for art in element.articulations:
                                if isinstance(art, articulations.Fingering):
                                    finger = art.fingerNumber
                                    break
                        if finger is None and note_key in note_finger_assignments:
                            finger = note_finger_assignments[note_key]
                        
                        # Detailed note for tracksV2
                        detailed_note = {
                            "note": pitch.midi,
                            "durationTicks": duration_ticks,
                            "noteOffVelocity": velocity * 0.64,
                            "ticksStart": ticks,
                            "velocity": velocity,
                            "duration": duration_seconds,
                            "noteName": midi_to_name(pitch.midi),
                            "octave": (pitch.midi // 12) - 1,
                            "notePitch": midi_to_name(pitch.midi)[:-1],
                            "start": time_seconds,
                            "end": time_seconds + duration_seconds,
                            "noteLengthType": "eighth"
                        }
                        
                        if finger is not None:
                            detailed_note["finger"] = finger
                        
                        if part_hand == 'right':
                            right_notes.append((simple_note, detailed_note))
                        else:
                            left_notes.append((simple_note, detailed_note))
        
        # Sort notes by time
        right_notes.sort(key=lambda n: n[0]['time'])
        left_notes.sort(key=lambda n: n[0]['time'])
        
        # Separate simple and detailed notes
        simple_right = [n[0] for n in right_notes]
        simple_left = [n[0] for n in left_notes]
        detailed_right = [n[1] for n in right_notes]
        detailed_left = [n[1] for n in left_notes]
        
        # Calculate song length
        all_simple_notes = simple_right + simple_left
        song_length = max((n['time'] + n['duration']) for n in all_simple_notes) if all_simple_notes else 0
        
        # Extract metadata from score
        metadata = score.metadata
        song_name = metadata.title if metadata and metadata.title else "Untitled"
        artist_name = metadata.composer if metadata and metadata.composer else "Unknown"
        
        # Extract time signatures from score
        time_signatures = []
        measures_list = []
        measure_num = 0
        
        for ts in score.parts[0].flatten().getElementsByClass('TimeSignature'):
            ts_offset = ts.offset
            ticks = int((ts_offset / 60.0) * tempo_bpm * ppq)
            time_sig = [ts.numerator, ts.denominator]
            
            time_signatures.append({
                "measures": measure_num,
                "ticks": ticks,
                "timeSignature": time_sig
            })
            
            # Calculate ticks per measure
            ticks_per_measure = int((4.0 / ts.denominator) * ts.numerator * ppq * (tempo_bpm / 60.0))
            
            measures_list.append({
                "time": ts_offset,
                "timeSignature": time_sig,
                "ticksPerMeasure": ticks_per_measure,
                "ticksStart": ticks,
                "totalTicks": ticks_per_measure,
                "type": "time"
            })
            measure_num += 1
        
        # If no time signatures found, add default 4/4
        if not time_signatures:
            time_signatures.append({
                "measures": 0,
                "ticks": 0,
                "timeSignature": [4, 4]
            })
            ticks_per_measure = int(4 * ppq * (tempo_bpm / 60.0))
            measures_list.append({
                "time": 0,
                "timeSignature": [4, 4],
                "ticksPerMeasure": ticks_per_measure,
                "ticksStart": 0,
                "totalTicks": ticks_per_measure,
                "type": "time"
            })
        
        # Add IDs and measure info to detailed notes
        for i, note in enumerate(detailed_right):
            note["id"] = f"r{i}"
            note["measureInd"] = 0  # Simplified
            note["noteMeasureInd"] = i
            note["group"] = 0
            note["measureBars"] = []
        
        for i, note in enumerate(detailed_left):
            note["id"] = f"l{i}"
            note["measureInd"] = 0
            note["noteMeasureInd"] = i
            note["group"] = 0
            note["measureBars"] = []
        
        # Create pianovision JSON structure
        json_data = {
            "supportingTracks": [
                {
                    "notes": all_simple_notes,
                    "myInstrument": -5,
                    "theirInstrument": 0
                }
            ],
            "start_time": 0,
            "song_length": song_length,
            "resolution": ppq,
            "tempos": [
                {
                    "bpm": tempo_bpm,
                    "ticks": 0,
                    "time": 0
                }
            ],
            "keySignatures": [],
            "timeSignatures": time_signatures,
            "measures": measures_list,
            "tracksV2": {
                "right": [
                    {
                        "direction": "up",
                        "time": detailed_right[0]["start"] if detailed_right else 0,
                        "timeEnd": detailed_right[-1]["end"] if detailed_right else 0,
                        "timeSignature": [4, 4],
                        "notes": detailed_right
                    }
                ] if detailed_right else [],
                "left": [
                    {
                        "direction": "down",
                        "time": detailed_left[0]["start"] if detailed_left else 0,
                        "timeEnd": detailed_left[-1]["end"] if detailed_left else 0,
                        "timeSignature": [4, 4],
                        "notes": detailed_left
                    }
                ] if detailed_left else []
            },
            "original": {
                "header": {
                    "keySignatures": [],
                    "meta": [],
                    "name": song_name,
                    "ppq": ppq,
                    "tempos": [
                        {
                            "bpm": tempo_bpm,
                            "ticks": 0
                        }
                    ],
                    "timeSignatures": time_signatures
                },
                "tracks": [
                    {
                        "channel": 0,
                        "controlChanges": {},
                        "pitchBends": [],
                        "instrument": {
                            "family": "piano",
                            "number": 0,
                            "name": "acoustic grand piano"
                        },
                        "name": "Piano",
                        "notes": all_simple_notes,
                        "endOfTrackTicks": int((song_length / 60) * tempo_bpm * ppq) if song_length > 0 else 0
                    }
                ]
            },
            "accompanyingInstruments": [-2],
            "accompanyingChannels": [0],
            "accompanyingTracks": [],
            "name": song_name,
            "artist": artist_name
        }
        
        return json_data
        
    except Exception as e:
        print(f"⚠️ Error converting MusicXML to JSON: {e}")
        traceback.print_exc()
        return None
