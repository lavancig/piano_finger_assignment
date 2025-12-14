"""
MIDI file loader module.

Handles loading and parsing MIDI files with exact note timings.
"""

from src.raw_midi_loader import load_midi_with_exact_timings


def load_midi(file_path):
    """
    Load a MIDI file with exact note timings (no quantization).
    
    Args:
        file_path (str): Path to the MIDI file
        
    Returns:
        tuple: (notes_list, tempo_bpm) or (None, None) if error
            notes_list: List of dicts with {midi, time, duration, velocity}
            tempo_bpm: Tempo in BPM
    """
    print("Format: MIDI → Loading with exact timings...")
    notes, tempo_bpm, _ = load_midi_with_exact_timings(file_path)
    return notes, tempo_bpm
