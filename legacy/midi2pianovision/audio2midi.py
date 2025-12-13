"""
Audio to MIDI Converter for Piano
Converts piano audio files to MIDI using FFT-based pitch detection.
Supports WAV, MP3, FLAC, and other audio formats.

Usage:
    python audio2midi.py input_audio.wav output.mid
    python audio2midi.py input_audio.mp3 output.mid --hop-length 512 --threshold 0.3
"""

import numpy as np
import librosa
import mido
from mido import MidiFile, MidiTrack, Message
import argparse
from typing import List, Tuple
import sys


class PianoNote:
    """Represents a detected piano note with timing information."""
    def __init__(self, midi_note: int, start_time: float, end_time: float, velocity: int):
        self.midi_note = midi_note
        self.start_time = start_time
        self.end_time = end_time
        self.velocity = velocity
        self.duration = end_time - start_time


def freq_to_midi(frequency: float) -> int:
    """
    Convert frequency in Hz to MIDI note number.
    A4 (440 Hz) = MIDI note 69
    Piano range: A0 (21) to C8 (108)
    """
    if frequency <= 0:
        return -1
    
    midi_note = 12 * np.log2(frequency / 440.0) + 69
    midi_note = int(round(midi_note))
    
    # Filter to piano range
    if midi_note < 21 or midi_note > 108:
        return -1
    
    return midi_note


def detect_onset_frames(audio: np.ndarray, sr: int, hop_length: int) -> np.ndarray:
    """
    Detect note onset frames using spectral flux and envelope.
    Returns array of frame indices where onsets occur.
    """
    # Onset detection using multiple methods
    onset_env = librosa.onset.onset_strength(y=audio, sr=sr, hop_length=hop_length)
    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        backtrack=True
    )
    return onset_frames


def estimate_pitch_spectrum(audio: np.ndarray, sr: int, hop_length: int, 
                           fmin: float = 27.5, fmax: float = 4186.0) -> Tuple[np.ndarray, np.ndarray]:
    """
    Estimate pitch using constant-Q transform which is better for music.
    Returns (times, pitches) arrays.
    fmin: A0 = 27.5 Hz (lowest piano note)
    fmax: C8 = 4186 Hz (highest piano note)
    """
    # Use pYIN algorithm for polyphonic pitch detection
    # This is more suitable for piano than simple FFT
    f0, voiced_flag, voiced_probs = librosa.pyin(
        audio,
        fmin=fmin,
        fmax=fmax,
        sr=sr,
        hop_length=hop_length,
        frame_length=hop_length * 4
    )
    
    times = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=hop_length)
    
    return times, f0


def detect_notes_chromagram(audio: np.ndarray, sr: int, hop_length: int, 
                           threshold: float = 0.3) -> List[PianoNote]:
    """
    Detect piano notes using chromagram analysis.
    This method is better for polyphonic piano music.
    """
    # Compute chromagram (energy in each pitch class)
    chroma = librosa.feature.chroma_cqt(
        y=audio,
        sr=sr,
        hop_length=hop_length,
        n_chroma=12,
        fmin=27.5  # A0
    )
    
    # Compute onset strength for timing
    onset_env = librosa.onset.onset_strength(y=audio, sr=sr, hop_length=hop_length)
    
    # Get time axis
    times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=hop_length)
    
    notes = []
    
    # Track active notes for each MIDI number
    active_notes = {}  # midi_note -> start_time
    
    # Iterate through time frames
    for frame_idx in range(chroma.shape[1]):
        frame_time = times[frame_idx]
        
        # Check each pitch class (C, C#, D, etc.)
        for pitch_class in range(12):
            energy = chroma[pitch_class, frame_idx]
            
            # Find all octaves for this pitch class in piano range
            for octave in range(0, 9):  # A0 to C8
                midi_note = pitch_class + 12 * octave + 12  # +12 to start from C0=12
                
                # Filter to piano range (21-108)
                if midi_note < 21 or midi_note > 108:
                    continue
                
                is_active = energy > threshold
                
                # Note onset
                if is_active and midi_note not in active_notes:
                    active_notes[midi_note] = frame_time
                
                # Note offset
                elif not is_active and midi_note in active_notes:
                    start_time = active_notes[midi_note]
                    end_time = frame_time
                    
                    # Only add notes with reasonable duration (> 50ms)
                    if end_time - start_time > 0.05:
                        # Estimate velocity from energy
                        velocity = int(min(127, max(40, energy * 127 * 1.5)))
                        notes.append(PianoNote(midi_note, start_time, end_time, velocity))
                    
                    del active_notes[midi_note]
    
    # Close any remaining active notes at the end
    end_time = times[-1]
    for midi_note, start_time in active_notes.items():
        if end_time - start_time > 0.05:
            notes.append(PianoNote(midi_note, start_time, end_time, 80))
    
    return notes


def notes_to_midi(notes: List[PianoNote], output_path: str, tempo: int = 120):
    """
    Convert detected notes to MIDI file.
    """
    mid = MidiFile()
    track = MidiTrack()
    mid.tracks.append(track)
    
    # Set tempo
    track.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(tempo)))
    
    # Sort notes by start time
    notes.sort(key=lambda n: n.start_time)
    
    if not notes:
        print("Warning: No notes detected!")
        # Still save an empty MIDI file
        mid.save(output_path)
        return
    
    # Convert times to ticks (480 ticks per beat is standard)
    ticks_per_beat = 480
    mid.ticks_per_beat = ticks_per_beat
    
    # Create note events with delta times
    events = []
    
    for note in notes:
        # Note on event
        start_ticks = int(note.start_time * (tempo / 60.0) * ticks_per_beat)
        events.append((start_ticks, 'note_on', note.midi_note, note.velocity))
        
        # Note off event
        end_ticks = int(note.end_time * (tempo / 60.0) * ticks_per_beat)
        events.append((end_ticks, 'note_off', note.midi_note, 64))
    
    # Sort events by time
    events.sort(key=lambda e: e[0])
    
    # Convert absolute times to delta times
    current_tick = 0
    for abs_tick, event_type, midi_note, velocity in events:
        delta = abs_tick - current_tick
        
        if event_type == 'note_on':
            track.append(Message('note_on', note=midi_note, velocity=velocity, time=delta))
        else:
            track.append(Message('note_off', note=midi_note, velocity=velocity, time=delta))
        
        current_tick = abs_tick
    
    # Save MIDI file
    mid.save(output_path)
    print(f"Saved MIDI file: {output_path}")
    print(f"Total notes: {len(notes)}")
    print(f"Duration: {notes[-1].end_time:.2f} seconds")


def audio_to_midi(audio_path: str, output_path: str, 
                 hop_length: int = 512, threshold: float = 0.3, 
                 tempo: int = 120):
    """
    Main function to convert audio file to MIDI.
    
    Args:
        audio_path: Path to input audio file
        output_path: Path to output MIDI file
        hop_length: FFT hop length (smaller = better time resolution but slower)
        threshold: Energy threshold for note detection (0.0-1.0)
        tempo: Tempo in BPM for MIDI timing
    """
    print(f"Loading audio: {audio_path}")
    
    # Load audio file
    try:
        audio, sr = librosa.load(audio_path, sr=22050, mono=True)
    except Exception as e:
        print(f"Error loading audio file: {e}")
        sys.exit(1)
    
    print(f"Sample rate: {sr} Hz")
    print(f"Duration: {len(audio) / sr:.2f} seconds")
    print("Detecting notes...")
    
    # Detect notes using chromagram method (better for piano)
    notes = detect_notes_chromagram(audio, sr, hop_length, threshold)
    
    print(f"Detected {len(notes)} notes")
    
    # Convert to MIDI
    notes_to_midi(notes, output_path, tempo)


def main():
    parser = argparse.ArgumentParser(
        description='Convert piano audio to MIDI using FFT-based pitch detection'
    )
    parser.add_argument('input', help='Input audio file (WAV, MP3, FLAC, etc.)')
    parser.add_argument('output', help='Output MIDI file')
    parser.add_argument('--hop-length', type=int, default=512,
                       help='FFT hop length (default: 512). Smaller = better time resolution but slower')
    parser.add_argument('--threshold', type=float, default=0.3,
                       help='Energy threshold for note detection (0.0-1.0, default: 0.3)')
    parser.add_argument('--tempo', type=int, default=120,
                       help='Tempo in BPM for MIDI timing (default: 120)')
    
    args = parser.parse_args()
    
    # Validate threshold
    if args.threshold < 0.0 or args.threshold > 1.0:
        print("Error: threshold must be between 0.0 and 1.0")
        sys.exit(1)
    
    audio_to_midi(
        args.input,
        args.output,
        hop_length=args.hop_length,
        threshold=args.threshold,
        tempo=args.tempo
    )


if __name__ == '__main__':
    main()
