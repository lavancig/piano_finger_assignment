#!/usr/bin/env python3
"""
Convert MIDI to PianoVision JSON with hand splitting and finger assignment.

This script:
1. Converts MIDI to PianoVision format
2. Splits notes into left/right hands (using MIDI note 60 as threshold)
3. Assigns fingering using the pianoplayer library
4. Outputs a complete JSON with hand and finger assignments
"""

import json
import sys
import os
from pathlib import Path

# Add pianoplayer to path
sys.path.insert(0, str(Path(__file__).parent / "submodule" / "finger_assignment"))

from pianoplayer.hand import Hand
from pianoplayer.scorereader import INote


def midi_to_inotes(notes, is_right=True):
    """
    Convert PianoVision note format to pianoplayer INote format
    
    Args:
        notes: List of note dictionaries from PianoVision
        is_right: Whether this is right hand (True) or left hand (False)
    
    Returns:
        List of INote objects
    """
    inotes = []
    note_id = 0
    chord_id = 0
    
    # Group notes by time to detect chords
    time_groups = {}
    for note in notes:
        time = note.get('time', note.get('start', 0))
        if time not in time_groups:
            time_groups[time] = []
        time_groups[time].append(note)
    
    # Convert to INote format
    for time in sorted(time_groups.keys()):
        group = sorted(time_groups[time], key=lambda n: n.get('midi', n.get('note', 60)))
        
        is_chord = len(group) > 1
        
        for j, note in enumerate(group):
            inote = INote()
            inote.noteID = note_id
            inote.pitch = note.get('midi', note.get('note', 60))
            inote.time = time
            inote.duration = note.get('duration', 0.25)
            
            # Calculate position on keyboard (in cm, C4=0)
            # Each semitone is about 0.7cm (white keys are ~2.3cm wide)
            # MIDI 60 = Middle C = position 0
            inote.x = (inote.pitch - 60) * 0.7
            
            # Determine if black key
            pc = inote.pitch % 12
            inote.isBlack = pc in [1, 3, 6, 8, 10]
            
            # Set octave and name
            inote.octave = (inote.pitch // 12) - 1
            note_names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
            inote.name = note_names[pc]
            
            # Chord information
            if is_chord:
                inote.isChord = True
                inote.chordID = chord_id
                inote.chordnr = j
                inote.NinChord = len(group)
            else:
                inote.isChord = False
                inote.chordID = 0
                inote.chordnr = 0
                inote.NinChord = 0
            
            inote.fingering = 0  # Will be assigned by Hand.generate()
            inote.measure = 0
            
            inotes.append(inote)
            note_id += 1
        
        if is_chord:
            chord_id += 1
    
    return inotes


def assign_fingering(notes, is_right=True, hand_size='M', split_note=60):
    """
    Assign fingering to notes using pianoplayer library
    
    Args:
        notes: List of note dictionaries
        is_right: Whether this is right hand
        hand_size: Hand size (XXS, XS, S, M, L, XL, XXL)
        split_note: MIDI note threshold for splitting hands
        
    Returns:
        List of notes with fingering assigned
    """
    if not notes:
        return notes
    
    # Convert to INote format
    inotes = midi_to_inotes(notes, is_right)
    
    if not inotes:
        return notes
    
    # Create Hand object and generate fingering
    hand = Hand(
        noteseq=inotes,
        side="right" if is_right else "left",
        size=hand_size
    )
    hand.verbose = True
    hand.autodepth = True
    
    try:
        hand.generate(start_measure=0, nmeasures=1000)
        
        # Map fingering back to original notes
        for i, note in enumerate(notes):
            if i < len(hand.noteseq):
                inote = hand.noteseq[i]
                # For right hand: 1-5 (thumb to pinkie)
                # For left hand: -1 to -5 (pianoplayer uses negative for left)
                # We'll store as 1-5 for both, context determines hand
                finger = abs(inote.fingering) if inote.fingering else 0
                note['finger'] = finger
                note['fingerCost'] = inote.cost if hasattr(inote, 'cost') else 0
        
    except Exception as e:
        print(f"Warning: Fingering generation failed: {e}")
        # Assign default fingering if generation fails
        for note in notes:
            note['finger'] = 0
            note['fingerCost'] = 0
    
    return notes


def split_and_assign_fingers(all_notes, split_note=60, hand_size='M'):
    """
    Split notes into hands and assign fingering
    
    Args:
        all_notes: List of all note dictionaries
        split_note: MIDI note threshold
        hand_size: Hand size for fingering calculation
        
    Returns:
        Tuple of (right_notes, left_notes) with fingering assigned
    """
    # Split by MIDI note
    right_notes = []
    left_notes = []
    
    for note in all_notes:
        midi_num = note.get('midi', note.get('note', 60))
        if midi_num > split_note:
            right_notes.append(dict(note))
        else:
            left_notes.append(dict(note))
    
    print(f"\nSplitting {len(all_notes)} notes:")
    print(f"  Right hand: {len(right_notes)} notes (> {split_note})")
    print(f"  Left hand: {len(left_notes)} notes (<= {split_note})")
    
    # Assign fingering to each hand
    if right_notes:
        print(f"\nAssigning fingering to right hand...")
        right_notes = assign_fingering(right_notes, is_right=True, hand_size=hand_size, split_note=split_note)
    
    if left_notes:
        print(f"\nAssigning fingering to left hand...")
        left_notes = assign_fingering(left_notes, is_right=False, hand_size=hand_size, split_note=split_note)
    
    return right_notes, left_notes


def main():
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Convert MIDI to PianoVision JSON with hand/finger assignment"
    )
    parser.add_argument("input_file", help="Input MIDI or JSON file")
    parser.add_argument("output_file", help="Output JSON file")
    parser.add_argument("--split-note", type=int, default=60,
                       help="MIDI note threshold for hand split (default: 60)")
    parser.add_argument("--hand-size", default='M', 
                       choices=['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL'],
                       help="Hand size for fingering (default: M)")
    parser.add_argument("--title", default="Unknown Title", help="Song title")
    parser.add_argument("--artist", default="Unknown Artist", help="Song artist")
    
    args = parser.parse_args()
    
    input_path = Path(args.input_file)
    output_path = Path(args.output_file)
    
    if not input_path.exists():
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)
    
    # Check if input is MIDI or JSON
    if input_path.suffix.lower() in ['.mid', '.midi']:
        # Convert MIDI to PianoVision format first
        print("Converting MIDI to PianoVision format...")
        from midi2pv_json import extract_midi_data, build_pianovision_json, calculate_measures
        
        midi_data = extract_midi_data(input_path)
        pv_json = build_pianovision_json(
            midi_data,
            title=args.title,
            artist=args.artist,
            split_note=args.split_note
        )
        
    elif input_path.suffix.lower() == '.json':
        # Load existing JSON
        print("Loading existing PianoVision JSON...")
        with open(input_path, 'r', encoding='utf-8') as f:
            pv_json = json.load(f)
    else:
        print(f"Error: Unsupported file format: {input_path.suffix}")
        sys.exit(1)
    
    # Extract all notes from supportingTracks and tracksV2
    all_notes = []
    
    # From supportingTracks
    if 'supportingTracks' in pv_json:
        for track in pv_json['supportingTracks']:
            if 'notes' in track:
                all_notes.extend(track['notes'])
    
    # From tracksV2.right
    if 'tracksV2' in pv_json and 'right' in pv_json['tracksV2']:
        for measure in pv_json['tracksV2']['right']:
            if 'notes' in measure:
                all_notes.extend(measure['notes'])
    
    # Split and assign fingering
    right_notes, left_notes = split_and_assign_fingers(
        all_notes,
        split_note=args.split_note,
        hand_size=args.hand_size
    )
    
    # Update the JSON structure with split hands and fingering
    # Import the reorganization functions
    from split_hands import reorganize_notes_by_measures, format_supporting_track_notes
    
    measures = pv_json.get('measures', [])
    resolution = pv_json.get('resolution', 96)
    
    # Reorganize into measures
    if measures:
        right_measures = reorganize_notes_by_measures(right_notes, measures, resolution)
        left_measures = reorganize_notes_by_measures(left_notes, measures, resolution)
    else:
        right_measures = []
        left_measures = []
    
    # Update supportingTracks (left hand in simple format)
    left_simple = format_supporting_track_notes(left_notes)
    pv_json['supportingTracks'] = [
        {
            "notes": left_simple,
            "myInstrument": -5,
            "theirInstrument": 11
        }
    ]
    
    # Update tracksV2
    pv_json['tracksV2'] = {
        "right": right_measures,
        "left": left_measures
    }
    
    # Write output
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(pv_json, f, indent=4)
    
    print(f"\nWrote output to: {output_path}")
    print(f"  Right hand measures: {len(right_measures)}")
    print(f"  Left hand measures: {len(left_measures)}")


if __name__ == "__main__":
    main()
