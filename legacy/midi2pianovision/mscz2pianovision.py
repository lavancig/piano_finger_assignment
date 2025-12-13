"""
Convert MuseScore (mscz) and MusicXML (mxl) files to PianoVision JSON format.
Uses music21 library to parse music notation files.

Usage:
    python mscz2pianovision.py input.mscz output.json
    python mscz2pianovision.py input.mxl output.json
"""

import json
import argparse
from typing import List, Dict, Tuple
from collections import defaultdict
from music21 import converter, note, chord, tempo, meter, stream
import sys


class NoteEvent:
    """Represents a note event with timing and velocity."""
    def __init__(self, midi: int, time: float, velocity: float, duration: float, 
                 note_off_velocity: float = 0.5, dynamic_marking: str = None):
        self.midi = midi
        self.time = time
        self.velocity = velocity
        self.duration = duration
        self.note_off_velocity = note_off_velocity
        self.dynamic_marking = dynamic_marking


def extract_tempo_changes(score: stream.Score) -> List[Dict]:
    """Extract tempo changes from the score."""
    tempos = []
    
    for element in score.flatten():
        if isinstance(element, tempo.MetronomeMark):
            tempos.append({
                "startIndex": int(element.offset * 2),  # Convert to ticks (approximate)
                "microsecondsPerQuarterNote": int(60000000 / element.number),
                "time": float(element.offset)
            })
    
    # If no tempo markings, default to 120 BPM
    if not tempos:
        tempos.append({
            "startIndex": 0,
            "microsecondsPerQuarterNote": 500000,  # 120 BPM
            "time": 0.0
        })
    
    return tempos


def extract_time_signatures(score: stream.Score) -> List[Dict]:
    """Extract time signature changes from the score."""
    time_sigs = []
    
    for element in score.flatten():
        if isinstance(element, meter.TimeSignature):
            time_sigs.append({
                "index": int(element.offset * 2),  # Convert to ticks (approximate)
                "timeSignature": [element.numerator, element.denominator],
                "time": float(element.offset)
            })
    
    # If no time signatures, default to 4/4
    if not time_sigs:
        time_sigs.append({
            "index": 0,
            "timeSignature": [4, 4],
            "time": 0.0
        })
    
    return time_sigs


def get_velocity_from_dynamic(dynamic_obj) -> float:
    """Convert music21 dynamic marking to velocity (0.0-1.0)."""
    if dynamic_obj is None:
        return 0.787  # Default mf (mezzo-forte)
    
    # dynamic_obj is already a Volume object
    # Get velocity directly (0-127 range)
    try:
        if hasattr(dynamic_obj, 'velocity'):
            return float(dynamic_obj.velocity) / 127.0
        elif hasattr(dynamic_obj, 'velocityScalar'):
            return float(dynamic_obj.velocityScalar)
        else:
            return 0.787  # Default if no velocity info
    except (AttributeError, TypeError):
        return 0.787


def extract_notes(score: stream.Score) -> Tuple[List[NoteEvent], List[NoteEvent]]:
    """
    Extract all notes from the score, separated by hand.
    Returns (right_hand_notes, left_hand_notes) based on staff assignment.
    Top staff = right hand, bottom staff = left hand.
    """
    right_hand_notes = []
    left_hand_notes = []
    
    # Get all parts (typically treble and bass clef for piano)
    parts = score.parts
    
    for part_idx, part in enumerate(parts):
        # Flatten to get all notes in sequential order
        flat_part = part.flatten()
        
        # Track the current dynamic marking
        current_dynamic = None
        
        # Determine hand based on part index
        # First part (index 0) = right hand (top staff/treble clef)
        # Second part (index 1) = left hand (bottom staff/bass clef)
        is_right_hand = (part_idx == 0)
        target_list = right_hand_notes if is_right_hand else left_hand_notes
        
        for element in flat_part.notesAndRests:
            # Update dynamic marking if present
            if hasattr(element, 'volume') and element.volume is not None:
                current_dynamic = element.volume
            
            # Get the offset (time in quarter notes)
            offset = float(element.offset)
            
            # Handle individual notes
            if isinstance(element, note.Note):
                velocity = get_velocity_from_dynamic(current_dynamic)
                note_off_vel = velocity * 0.7  # Approximate release velocity
                
                note_event = NoteEvent(
                    midi=element.pitch.midi,
                    time=offset,
                    velocity=velocity,
                    duration=float(element.duration.quarterLength),
                    note_off_velocity=note_off_vel
                )
                note_event.hand = 'right' if is_right_hand else 'left'
                target_list.append(note_event)
            
            # Handle chords (multiple notes at same time)
            elif isinstance(element, chord.Chord):
                velocity = get_velocity_from_dynamic(current_dynamic)
                note_off_vel = velocity * 0.7
                
                for pitch in element.pitches:
                    note_event = NoteEvent(
                        midi=pitch.midi,
                        time=offset,
                        velocity=velocity,
                        duration=float(element.duration.quarterLength),
                        note_off_velocity=note_off_vel
                    )
                    note_event.hand = 'right' if is_right_hand else 'left'
                    target_list.append(note_event)
    
    return right_hand_notes, left_hand_notes


def assign_note_groups(notes: List[NoteEvent]) -> List[NoteEvent]:
    """Assign group IDs to notes that occur simultaneously (chords)."""
    # Sort by time
    sorted_notes = sorted(notes, key=lambda n: n.time)
    
    group_id = 0
    i = 0
    
    while i < len(sorted_notes):
        current_time = sorted_notes[i].time
        group_notes = [sorted_notes[i]]
        j = i + 1
        
        # Find all notes at the same time (within 0.001 tolerance)
        while j < len(sorted_notes) and abs(sorted_notes[j].time - current_time) < 0.001:
            group_notes.append(sorted_notes[j])
            j += 1
        
        # Assign group ID if multiple notes (chord)
        if len(group_notes) > 1:
            for n in group_notes:
                n.group = group_id
            group_id += 1
        
        i = j
    
    return sorted_notes


def calculate_measures(notes: List[NoteEvent], time_signatures: List[Dict], 
                       quarter_note_duration: float = 0.5) -> List[Dict]:
    """Calculate measure boundaries based on time signatures."""
    if not notes:
        return []
    
    measures = []
    current_time = 0.0
    measure_number = 0
    ts_index = 0
    
    # Get the duration of the piece
    max_time = max(n.time + n.duration for n in notes)
    
    while current_time < max_time:
        # Get current time signature
        current_ts = time_signatures[ts_index]
        numerator, denominator = current_ts['timeSignature']
        
        # Calculate measure duration in quarter notes
        measure_duration = (4.0 / denominator) * numerator
        measure_duration_seconds = measure_duration * quarter_note_duration
        
        measures.append({
            "index": measure_number,
            "time": current_time,
            "endTime": current_time + measure_duration_seconds
        })
        
        current_time += measure_duration_seconds
        measure_number += 1
        
        # Check if we need to advance to next time signature
        if ts_index + 1 < len(time_signatures):
            next_ts = time_signatures[ts_index + 1]
            if current_time >= next_ts['time']:
                ts_index += 1
    
    return measures


def organize_notes_by_measures(notes: List[NoteEvent], measures: List[Dict], hand_filter: str = None) -> List[Dict]:
    """
    Organize notes into measures for tracksV2 format.
    
    Args:
        notes: List of note events
        measures: List of measure boundaries
        hand_filter: Optional filter for 'right' or 'left' hand notes only
    """
    if not measures:
        return []
    
    measure_notes = defaultdict(list)
    
    for note_event in notes:
        # Filter by hand if specified
        if hand_filter and hasattr(note_event, 'hand') and note_event.hand != hand_filter:
            continue
            
        # Find which measure this note belongs to
        for measure in measures:
            if measure['time'] <= note_event.time < measure['endTime']:
                measure_notes[measure['index']].append(note_event)
                break
    
    # Format for tracksV2
    measures_array = []
    for i in range(len(measures)):
        notes_in_measure = measure_notes.get(i, [])
        
        formatted_notes = []
        for n in notes_in_measure:
            note_dict = {
                "note": n.midi,
                "durationTicks": int(n.duration * 96),  # Approximate
                "noteOffVelocity": n.note_off_velocity,
                "startTick": int(n.time * 96),
                "time": n.time,
                "velocity": n.velocity
            }
            
            # Add group if it exists
            if hasattr(n, 'group'):
                note_dict['group'] = n.group
            
            formatted_notes.append(note_dict)
        
        measures_array.append(formatted_notes)
    
    return measures_array


def build_pianovision_json(notes: List[NoteEvent], tempos: List[Dict], 
                          time_signatures: List[Dict], measures: List[Dict],
                          right_hand_measures: List[Dict], left_hand_measures: List[Dict]) -> Dict:
    """Build the complete PianoVision JSON structure."""
    
    # Format notes for supportingTracks (simple format)
    supporting_notes = []
    for n in notes:
        note_dict = {
            "midi": n.midi,
            "time": n.time,
            "velocity": n.velocity,
            "duration": n.duration
        }
        supporting_notes.append(note_dict)
    
    # Build the complete structure
    pianovision_data = {
        "supportingTracks": supporting_notes,
        "tempos": tempos,
        "timeSignatures": time_signatures,
        "measures": measures,
        "tracksV2": {
            "right": right_hand_measures,
            "left": left_hand_measures
        }
    }
    
    return pianovision_data


def mscz_to_pianovision(input_path: str, output_path: str):
    """
    Convert MuseScore or MusicXML file to PianoVision JSON format.
    
    Args:
        input_path: Path to input .mscz or .mxl file
        output_path: Path to output .json file
    """
    print(f"Loading score: {input_path}")
    
    try:
        # Parse the score file
        score = converter.parse(input_path)
    except Exception as e:
        print(f"Error parsing file: {e}")
        sys.exit(1)
    
    print("Extracting musical data...")
    
    # Extract tempo changes
    tempos = extract_tempo_changes(score)
    print(f"Found {len(tempos)} tempo marking(s)")
    
    # Extract time signatures
    time_signatures = extract_time_signatures(score)
    print(f"Found {len(time_signatures)} time signature(s)")
    
    # Extract notes separated by hand (based on staff)
    right_hand_notes, left_hand_notes = extract_notes(score)
    all_notes = right_hand_notes + left_hand_notes
    print(f"Extracted {len(right_hand_notes)} right hand notes, {len(left_hand_notes)} left hand notes")
    
    if not all_notes:
        print("Warning: No notes found in score!")
    
    # Assign groups to simultaneous notes (chords) for each hand separately
    right_hand_notes = assign_note_groups(right_hand_notes)
    left_hand_notes = assign_note_groups(left_hand_notes)
    all_notes = right_hand_notes + left_hand_notes
    
    # Calculate measures
    # Assume 120 BPM for measure calculation (0.5 seconds per quarter note)
    bpm = 120
    if tempos:
        bpm = 60000000 / tempos[0]['microsecondsPerQuarterNote']
    quarter_note_duration = 60.0 / bpm
    
    measures = calculate_measures(all_notes, time_signatures, quarter_note_duration)
    print(f"Calculated {len(measures)} measures")
    
    # Organize notes by measures for each hand
    right_hand_measures = organize_notes_by_measures(all_notes, measures, hand_filter='right')
    left_hand_measures = organize_notes_by_measures(all_notes, measures, hand_filter='left')
    print(f"Right hand: {sum(len(m) for m in right_hand_measures)} notes across {len([m for m in right_hand_measures if m])} measures")
    print(f"Left hand: {sum(len(m) for m in left_hand_measures)} notes across {len([m for m in left_hand_measures if m])} measures")
    
    # Build PianoVision JSON
    pianovision_data = build_pianovision_json(
        all_notes, tempos, time_signatures, measures, right_hand_measures, left_hand_measures
    )
    
    # Write to file
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(pianovision_data, f, indent=2)
    
    print(f"\nSuccessfully converted to PianoVision format!")
    print(f"Output saved to: {output_path}")
    print(f"Total notes: {len(all_notes)}")
    print(f"Total measures: {len(measures)}")


def main():
    parser = argparse.ArgumentParser(
        description='Convert MuseScore (mscz) or MusicXML (mxl) files to PianoVision JSON format'
    )
    parser.add_argument('input', help='Input file (.mscz or .mxl)')
    parser.add_argument('output', help='Output JSON file')
    
    args = parser.parse_args()
    
    # Check file extension
    if not (args.input.endswith('.mscz') or args.input.endswith('.mxl') or 
            args.input.endswith('.musicxml') or args.input.endswith('.xml')):
        print("Warning: Input file should be .mscz, .mxl, .musicxml, or .xml")
    
    mscz_to_pianovision(args.input, args.output)


if __name__ == '__main__':
    main()
