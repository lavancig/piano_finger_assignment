"""
PianoVision JSON file loader module.

Handles loading and parsing PianoVision JSON files into music21 Score objects.
"""

import json
import traceback
from src.format_converter import pianovision_json_to_musicxml


def load_pianovision_json(file_path):
    """
    Load a PianoVision JSON file and convert it to a music21 Score.
    
    Also extracts metadata (hand overrides and finger assignments).
    
    Args:
        file_path (str): Path to the JSON file
        
    Returns:
        tuple: (score, note_hand_overrides, note_finger_assignments)
            - score: music21.stream.Score object or None if error
            - note_hand_overrides: dict mapping (midi, time) to hand ('left'/'right')
            - note_finger_assignments: dict mapping (midi, time) to finger (1-5)
    """
    print("Format: Pianovision JSON → Converting to MusicXML...")
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            json_data = json.load(f)
        
        # Load metadata from JSON
        note_hand_overrides = {}
        if 'noteHandOverrides' in json_data:
            for key_str, hand in json_data['noteHandOverrides'].items():
                midi, time = key_str.split(',')
                note_hand_overrides[(int(midi), float(time))] = hand
        
        note_finger_assignments = {}
        if 'noteFingerAssignments' in json_data:
            for key_str, finger in json_data['noteFingerAssignments'].items():
                midi, time = key_str.split(',')
                note_finger_assignments[(int(midi), float(time))] = finger
        
        score = pianovision_json_to_musicxml(json_data)
        
        return score, note_hand_overrides, note_finger_assignments
        
    except Exception as e:
        print(f"⚠️ Error loading JSON file: {e}")
        traceback.print_exc()
        return None, {}, {}
