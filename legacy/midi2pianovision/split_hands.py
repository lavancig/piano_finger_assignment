#!/usr/bin/env python3
"""
Split left and right hand notes in a PianoVision JSON file.

This script reads a PianoVision JSON file and properly splits notes between
left hand (supportingTracks) and right hand (tracksV2.right) based on a 
split point (default: MIDI note 60 / Middle C).
"""

import json
import argparse
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser(
        description="Split left/right hand notes in PianoVision JSON file."
    )
    parser.add_argument("input_json", help="Input JSON file")
    parser.add_argument("output_json", help="Output JSON file")
    parser.add_argument(
        "--split-note",
        type=int,
        default=60,
        help="MIDI note number for split (<= goes to left, > to right). Default: 60 (Middle C)",
    )
    return parser.parse_args()


def split_notes(notes, split_note=60):
    """
    Split notes into left (<=split_note) and right (>split_note)
    
    Args:
        notes: List of note dictionaries
        split_note: MIDI note number threshold
        
    Returns:
        Tuple of (right_notes, left_notes)
    """
    right = []
    left = []
    
    for note in notes:
        # Check both 'midi' and 'note' fields for compatibility
        midi_num = note.get('midi') or note.get('note')
        
        if midi_num is None:
            continue
            
        if midi_num > split_note:
            right.append(note)
        else:
            left.append(note)
    
    return right, left


def extract_all_notes_from_json(data):
    """
    Extract all notes from a PianoVision JSON structure.
    Searches in both supportingTracks and tracksV2.
    
    Returns:
        List of all note dictionaries with their source information
    """
    all_notes = []
    
    # Extract from supportingTracks
    if 'supportingTracks' in data:
        for track in data['supportingTracks']:
            if 'notes' in track:
                for note in track['notes']:
                    all_notes.append(note)
    
    # Extract from tracksV2.right
    if 'tracksV2' in data:
        if isinstance(data['tracksV2'], dict) and 'right' in data['tracksV2']:
            for measure in data['tracksV2']['right']:
                if 'notes' in measure:
                    for note in measure['notes']:
                        all_notes.append(note)
        elif isinstance(data['tracksV2'], list):
            # Handle old format with tracksV2 as array
            for track in data['tracksV2']:
                if 'notes' in track:
                    for note in track['notes']:
                        all_notes.append(note)
    
    return all_notes


def reorganize_notes_by_measures(notes, measures, resolution):
    """
    Organize notes into measure groups for tracksV2 format.
    
    Args:
        notes: List of note dictionaries
        measures: List of measure dictionaries
        resolution: MIDI ticks per beat
        
    Returns:
        List of measure groups with notes
    """
    if not measures:
        return []
    
    measure_groups = []
    note_id_counter = 0
    
    for i, measure in enumerate(measures):
        measure_start = measure["time"]
        measure_end = measures[i + 1]["time"] if i + 1 < len(measures) else float('inf')
        
        # Get notes in this measure
        measure_notes = []
        for note in notes:
            note_time = note.get('time') or note.get('start')
            if note_time is not None and measure_start <= note_time < measure_end:
                measure_notes.append(note)
        
        if not measure_notes:
            continue
        
        # Format notes for this measure
        formatted_notes = []
        for idx, note in enumerate(measure_notes):
            # Preserve existing note structure or create new one
            formatted_note = dict(note)
            
            # Update IDs and indices
            formatted_note['id'] = f"r{note_id_counter}"
            formatted_note['measureInd'] = i
            formatted_note['noteMeasureInd'] = idx
            formatted_note['group'] = note.get('group', -1)
            
            formatted_notes.append(formatted_note)
            note_id_counter += 1
        
        # Determine stem direction
        avg_pitch = sum(n.get('note', n.get('midi', 60)) for n in formatted_notes) / len(formatted_notes)
        direction = "down" if avg_pitch >= 60 else "up"
        
        # Create measure group
        measure_group = {
            "direction": direction,
            "time": measure_start,
            "timeEnd": measure_end if measure_end != float('inf') else measure_start + 1,
            "timeSignature": measure["timeSignature"],
            "notes": formatted_notes,
            "max": max(n.get('note', n.get('midi', 0)) for n in formatted_notes) if formatted_notes else 0,
            "min": min(n.get('note', n.get('midi', 0)) for n in formatted_notes) if formatted_notes else 0,
            "measureTicksStart": measure["ticksStart"],
            "measureTicksEnd": measure["ticksStart"] + measure["ticksPerMeasure"],
            "rests": [],
            "groups": []
        }
        
        measure_groups.append(measure_group)
    
    return measure_groups


def format_supporting_track_notes(notes):
    """
    Format notes for supportingTracks (simpler format).
    
    Args:
        notes: List of note dictionaries
        
    Returns:
        List of formatted notes with minimal fields
    """
    formatted = []
    
    for note in notes:
        time = note.get('time') or note.get('start')
        if time is None:
            continue
            
        formatted_note = {
            "midi": note.get('midi') or note.get('note'),
            "time": time,
            "velocity": note.get('velocity', 0.8),
            "duration": note.get('duration', 0.25)
        }
        formatted.append(formatted_note)
    
    # Sort by time
    formatted.sort(key=lambda n: n['time'])
    
    return formatted


def split_pianovision_json(input_path, output_path, split_note=60):
    """
    Read a PianoVision JSON, split notes by hand, and write new JSON.
    
    Args:
        input_path: Path to input JSON file
        output_path: Path to output JSON file
        split_note: MIDI note threshold for splitting
    """
    # Read input JSON
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Extract all notes
    all_notes = extract_all_notes_from_json(data)
    
    print(f"Found {len(all_notes)} total notes")
    
    # Split notes by hand
    right_notes, left_notes = split_notes(all_notes, split_note)
    
    print(f"Right hand: {len(right_notes)} notes (> {split_note})")
    print(f"Left hand: {len(left_notes)} notes (<= {split_note})")
    
    # Get measures (or create default)
    measures = data.get('measures', [])
    resolution = data.get('resolution', 480)
    
    # Reorganize right hand notes by measures
    if measures:
        right_measures = reorganize_notes_by_measures(right_notes, measures, resolution)
    else:
        # If no measures, create a simple structure
        right_measures = []
    
    # Format left hand notes
    left_formatted = format_supporting_track_notes(left_notes)
    
    # Build new structure
    output_data = dict(data)
    
    # Update supportingTracks
    output_data['supportingTracks'] = [
        {
            "notes": left_formatted,
            "myInstrument": -5,
            "theirInstrument": 11
        }
    ]
    
    # Organize left hand notes by measures (if needed)
    if measures:
        left_measures = reorganize_notes_by_measures(left_notes, measures, resolution)
    else:
        left_measures = []
    
    # Update tracksV2
    output_data['tracksV2'] = {
        "right": right_measures,
        "left": left_measures
    }
    
    # Write output JSON
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, indent=4)
    
    print(f"\nWrote split JSON to: {output_path}")


def main():
    args = parse_args()
    
    input_path = Path(args.input_json)
    output_path = Path(args.output_json)
    
    if not input_path.is_file():
        raise SystemExit(f"Input file not found: {input_path}")
    
    split_pianovision_json(input_path, output_path, args.split_note)


if __name__ == "__main__":
    main()
