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
        
        # Check for tracksV2 format (newer format)
        if 'tracksV2' in json_data:
            tracks_v2 = json_data['tracksV2']
            for hand in ['left', 'right']:
                if hand in tracks_v2:
                    for track in tracks_v2[hand]:
                        if 'notes' in track:
                            for note_data in track['notes']:
                                all_notes.append({
                                    'midi': note_data.get('note', note_data.get('midi', 60)),
                                    'time': note_data.get('start', note_data.get('time', 0)),
                                    'duration': note_data.get('duration', 0.5),
                                    'velocity': note_data.get('velocity', 0.8),
                                    'hand': hand
                                })
        
        # Check for supportingTracks
        if 'supportingTracks' in json_data:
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
        if 'notes' in json_data:
            for note_data in json_data['notes']:
                all_notes.append({
                    'midi': note_data.get('midi', note_data.get('note', 60)),
                    'time': note_data.get('time', note_data.get('start', 0)),
                    'duration': note_data.get('duration', 0.5),
                    'velocity': note_data.get('velocity', 0.8)
                })
        
        # Check for tracks
        if 'tracks' in json_data:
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
        
        # Create a part for the piano
        part = stream.Part()
        part.partName = "Piano"
        
        # Add time signature (assume 4/4 if not specified)
        part.append(meter.TimeSignature('4/4'))
        
        # Sort notes by time
        all_notes.sort(key=lambda n: n['time'])
        
        # Assume 120 BPM for conversion
        tempo_bpm = 120
        seconds_per_quarter = 60.0 / tempo_bpm
        
        # Quantize durations to 1/64th notes to avoid fractional precision errors
        def quantize_to_64th(value):
            """Round to nearest 64th note to avoid precision issues."""
            return round(value * 64) / 64
        
        # Convert to music21 notes with proper offsets
        # Use insert() instead of append() to preserve simultaneous notes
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
            # Use insert() with explicit offset to allow simultaneous notes
            part.insert(offset_quarters, n)
        
        score.append(part)
        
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


def musicxml_to_pianovision_json(score, divider_keyframes=None, note_hand_overrides=None, note_finger_assignments=None):
    """Convert MusicXML (music21 Score) to pianovision JSON format.
    
    Args:
        score: music21.stream.Score object
        divider_keyframes: List of (time, midi) tuples for hand divider
        note_hand_overrides: Dict of {(midi, time): 'left'/'right'}
        note_finger_assignments: Dict of {(midi, time): finger_number}
        
    Returns:
        Dictionary in pianovision JSON format
    """
    try:
        divider_keyframes = divider_keyframes or [(0, 60)]
        note_hand_overrides = note_hand_overrides or {}
        note_finger_assignments = note_finger_assignments or {}
        
        # Convert overrides to serializable format
        note_overrides_str = {}
        for (midi, time), hand in note_hand_overrides.items():
            key = f"{midi},{time}"
            note_overrides_str[key] = hand
        
        finger_assignments_str = {}
        for (midi, time), finger in note_finger_assignments.items():
            key = f"{midi},{time}"
            finger_assignments_str[key] = finger
        
        divider_kf_list = [{"time": time, "midi": midi} for time, midi in divider_keyframes]
        
        # Extract notes from score
        notes_list = []
        
        # Get tempo once for efficiency
        tempo_bpm = 120
        tempo_mark = score.flatten().getElementsByClass('MetronomeMark')
        if tempo_mark:
            tempo_bpm = tempo_mark[0].number
        seconds_per_quarter = 60.0 / tempo_bpm
        
        for element in score.flatten().notes:
            # Convert offset and duration from quarter notes to seconds
            time_seconds = element.offset * seconds_per_quarter
            duration_seconds = element.quarterLength * seconds_per_quarter
            velocity = element.volume.velocity / 127.0 if element.volume.velocity else 0.8
            
            if element.isNote:
                note_dict = {
                    "midi": element.pitch.midi,
                    "time": time_seconds,
                    "duration": duration_seconds,
                    "velocity": velocity
                }
                
                # Check for finger assignment
                note_key = (element.pitch.midi, time_seconds)
                if note_key in note_finger_assignments:
                    note_dict["finger"] = note_finger_assignments[note_key]
                
                notes_list.append(note_dict)
            
            elif element.isChord:
                # Handle chords - create a separate note for each pitch
                for pitch in element.pitches:
                    note_dict = {
                        "midi": pitch.midi,
                        "time": time_seconds,
                        "duration": duration_seconds,
                        "velocity": velocity
                    }
                    
                    # Check for finger assignment
                    note_key = (pitch.midi, time_seconds)
                    if note_key in note_finger_assignments:
                        note_dict["finger"] = note_finger_assignments[note_key]
                    
                    notes_list.append(note_dict)
        
        # Create pianovision JSON structure
        json_data = {
            "dividerKeyframes": divider_kf_list,
            "noteHandOverrides": note_overrides_str,
            "noteFingerAssignments": finger_assignments_str,
            "supportingTracks": [
                {
                    "notes": notes_list
                }
            ]
        }
        
        return json_data
        
    except Exception as e:
        print(f"⚠️ Error converting MusicXML to JSON: {e}")
        traceback.print_exc()
        return None
