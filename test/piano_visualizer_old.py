"""
Piano Roll Visualizer
A tool to visualize and play MIDI notes from a JSON file.
Notes scroll from right to left, with piano keys on the left side.
"""

import json
import pygame
import sys
import tkinter as tk
from tkinter import filedialog
from pathlib import Path
import os
import numpy as np
import threading
from queue import Queue

# Initialize pygame
pygame.init()
pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)

# Hide tkinter root window
tk_root = tk.Tk()
tk_root.withdraw()

# Screen settings
SCREEN_WIDTH = 1400
SCREEN_HEIGHT = 800
FPS = 60

# Colors
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GRAY = (100, 100, 100)
DARK_GRAY = (50, 50, 50)
LIGHT_GRAY = (180, 180, 180)
NOTE_COLOR = (100, 200, 255)
NOTE_ACTIVE_COLOR = (255, 150, 100)
TIMELINE_COLOR = (255, 50, 50)
MENU_BG = (40, 40, 40)
MENU_HOVER = (70, 70, 70)
MENU_BORDER = (80, 80, 80)

# Hand assignment colors
LEFT_HAND_COLOR = (100, 180, 255)   # Blue for left hand
RIGHT_HAND_COLOR = (255, 130, 130)  # Red/pink for right hand
LEFT_HAND_KEY = (80, 140, 200)      # Darker blue for keys
RIGHT_HAND_KEY = (200, 100, 100)    # Darker red for keys
SELECTION_COLOR = (255, 255, 100)   # Yellow for selection
DIVIDER_COLOR = (50, 255, 50)       # Green for hand divider line
DIVIDER_HOVER = (100, 255, 100)     # Lighter green when hovering

# Menu bar settings
MENU_HEIGHT = 30

# Finger colors (1-5 for each hand)
FINGER_COLORS = {
    1: (255, 200, 200),  # Thumb - light red
    2: (200, 255, 200),  # Index - light green
    3: (200, 200, 255),  # Middle - light blue
    4: (255, 255, 200),  # Ring - light yellow
    5: (255, 200, 255),  # Pinky - light magenta
}
FINGER_TEXT_COLOR = (0, 0, 0)  # Black text for finger numbers
DROPDOWN_WIDTH = 150
CONTENT_Y_OFFSET = MENU_HEIGHT  # Offset for content area below menu

# Piano settings
KEY_WIDTH = 120
KEY_HEIGHT = 12
PIANO_X = 0
TIMELINE_X = KEY_WIDTH + 10

# MIDI range (piano typically 21-108, we'll show a reasonable range)
MIN_MIDI = 21
MAX_MIDI = 108

# Scroll speed (pixels per second)
SCROLL_SPEED = 200


def midi_to_note_name(midi_num):
    """Convert MIDI number to note name."""
    notes = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    octave = (midi_num // 12) - 1
    note = notes[midi_num % 12]
    return f"{note}{octave}"


def is_black_key(midi_num):
    """Check if a MIDI note is a black key."""
    return (midi_num % 12) in [1, 3, 6, 8, 10]


def generate_sine_wave(frequency, duration=0.1, volume=0.3, velocity=100, midi_note=60):
    """Generate a piano-like sound using additive synthesis with harmonics and realistic envelope.
    
    Args:
        frequency: Base frequency in Hz
        duration: Note duration in seconds
        volume: Overall volume (0.0 to 1.0)
        velocity: MIDI velocity (0-127) for dynamics
        midi_note: MIDI note number for frequency-dependent characteristics
    """
    import math
    sample_rate = 44100
    n_samples = int(sample_rate * duration)
    
    # Velocity affects volume and brightness
    vel_factor = velocity / 127.0
    actual_volume = volume * (0.3 + 0.7 * vel_factor)  # Softer notes are quieter
    
    # Attack and decay times vary with velocity
    attack_samples = int(sample_rate * (0.001 + 0.004 * (1.0 - vel_factor)))  # 1-5ms
    
    # Decay is much slower for longer notes
    decay_time = min(0.3, duration * 0.3)  # Decay for 30% of note duration, max 0.3s
    decay_samples = int(sample_rate * decay_time)
    
    release_samples = int(sample_rate * 0.05)  # 50ms release
    
    # Piano inharmonicity - higher strings are more inharmonic
    # Lower notes (bass) have more inharmonicity
    inharmonicity = 0.0001 * (1.0 + (60.0 - midi_note) / 30.0) if midi_note < 60 else 0.0001
    
    # Harmonic structure - velocity affects brightness (more harmonics at higher velocity)
    num_harmonics = int(5 + vel_factor * 4)  # 5-9 harmonics based on velocity
    harmonics = []
    for n in range(1, num_harmonics + 1):
        # Inharmonic frequency shift (more pronounced in higher harmonics)
        freq_shift = 1.0 + inharmonicity * (n * n - n)
        harmonic_freq = n * freq_shift
        
        # Amplitude decay for higher harmonics
        amplitude = 1.0 / (n ** 0.8)  # Gentle rolloff
        
        # Brighter tones (higher velocity) have stronger high harmonics
        if n > 3:
            amplitude *= (0.5 + 0.5 * vel_factor)
        
        harmonics.append((harmonic_freq, amplitude))
    
    # Decay rate depends on frequency - higher notes decay faster
    # But make it much slower so long notes sustain
    decay_rate = 1.0 + (midi_note - 60) / 40.0  # Slower decay overall
    
    # Create stereo buffer
    buf = []
    for i in range(n_samples):
        t = i / sample_rate
        
        # Calculate envelope - piano has sharp attack and exponential decay, then sustain
        if i < attack_samples:
            # Very fast attack
            envelope = (i / attack_samples) ** 0.5  # Slight curve
        elif i < attack_samples + decay_samples:
            # Exponential decay after attack
            decay_progress = (i - attack_samples) / decay_samples
            envelope = math.exp(-decay_rate * decay_progress)
        elif i > n_samples - release_samples:
            # Final release phase
            release_progress = (n_samples - i) / release_samples
            sustain_level = math.exp(-decay_rate) * 0.5  # Sustain at 50% of decay level
            envelope = sustain_level * release_progress
        else:
            # Sustain phase - hold at a constant level
            envelope = math.exp(-decay_rate) * 0.5  # 50% of peak after decay
        
        # Generate sound with multiple harmonics (additive synthesis)
        sample_value = 0.0
        for harmonic_freq, harmonic_amp in harmonics:
            actual_freq = frequency * harmonic_freq
            # Skip harmonics above Nyquist frequency
            if actual_freq < sample_rate / 2:
                # Each harmonic decays at different rate (higher harmonics decay faster)
                harmonic_decay = envelope * (1.0 if harmonic_freq < 3 else envelope ** 0.2)
                sample_value += harmonic_amp * harmonic_decay * math.sin(2 * math.pi * actual_freq * t)
        
        # Normalize and apply envelope
        normalizer = 2.5 + (num_harmonics - 5) * 0.2  # Adjust for number of harmonics
        sample = int(32767 * actual_volume * sample_value / normalizer)
        
        # Clamp to prevent clipping
        sample = max(-32767, min(32767, sample))
        buf.append(sample)
    
    # Create stereo sound
    sound_array = []
    for sample in buf:
        sound_array.extend([sample, sample])  # Left and right channel
    
    return pygame.mixer.Sound(buffer=bytes(
        b''.join(s.to_bytes(2, 'little', signed=True) for s in sound_array)
    ))


def midi_to_frequency(midi_num):
    """Convert MIDI note number to frequency in Hz."""
    return 440.0 * (2.0 ** ((midi_num - 69) / 12.0))


def midi_to_note_name(midi_num):
    """Convert MIDI number to note name for file lookup (e.g., 60 -> 'c4')."""
    note_names = ['c', 'c-', 'd', 'd-', 'e', 'f', 'f-', 'g', 'g-', 'a', 'a-', 'b']
    octave = (midi_num // 12) - 1
    note = note_names[midi_num % 12]
    return f"{note}{octave}"


def render_midi_to_sound(midi_file_path, duration=3.0):
    """Render a MIDI file to a pygame Sound object using mido and synthesis.
    
    Args:
        midi_file_path: Path to MIDI file
        duration: Maximum duration to render in seconds
        
    Returns:
        pygame.mixer.Sound object or None if rendering fails
    """
    try:
        import mido
        
        # Load MIDI file
        mid = mido.MidiFile(midi_file_path)
        
        # Extract the first note information
        sample_rate = 44100
        note_info = None
        
        for msg in mid:
            if msg.type == 'note_on' and msg.velocity > 0:
                note_info = {
                    'note': msg.note,
                    'velocity': msg.velocity
                }
                break
        
        if not note_info:
            return None
        
        # Calculate actual duration from MIDI file
        total_time = mid.length
        render_duration = min(total_time, duration)
        
        # Generate sound using our synthesis engine with the MIDI note info
        freq = midi_to_frequency(note_info['note'])
        sound = generate_sine_wave(
            freq, 
            duration=render_duration,
            volume=0.3,  # Slightly louder for samples
            velocity=note_info['velocity'],
            midi_note=note_info['note']
        )
        
        return sound
        
    except ImportError:
        print(f"  ⚠️ mido library not available for MIDI parsing")
        return None
    except Exception as e:
        print(f"  ⚠️ Error rendering MIDI: {e}")
        return None


def load_piano_samples(samples_dir="midi_notes"):
    """Load piano samples from MIDI files and render them to Sound objects.
    
    Returns a dictionary mapping MIDI note numbers to pygame.mixer.Sound objects.
    """
    script_dir = Path(__file__).parent
    midi_dir = script_dir / samples_dir
    
    samples = {}
    
    if not midi_dir.exists():
        print(f"⚠️ Piano samples directory not found: {midi_dir}")
        print(f"  Will use synthesized sounds")
        return samples
    
    print(f"Loading piano samples from {midi_dir}...")
    print(f"  Rendering MIDI files to audio...")
    
    # Note name to MIDI number mapping
    note_map = {
        'c': 0, 'c-': 1, 'd': 2, 'd-': 3, 'e': 4, 'f': 5,
        'f-': 6, 'g': 7, 'g-': 8, 'a': 9, 'a-': 10, 'b': 11
    }
    
    # Try to load and render MIDI files
    midi_files = list(midi_dir.glob("*.mid"))
    loaded_count = 0
    rendered_count = 0
    
    for midi_file in midi_files:
        try:
            name = midi_file.stem.lower()
            
            # Extract note and octave from filename
            if '-' in name and name.count('-') == 1:
                parts = name.split('-')
                if parts[0] in ['c', 'd', 'f', 'g', 'a'] and parts[1].isdigit():
                    note_part = parts[0] + '-'
                    octave_part = parts[1]
                else:
                    continue
            else:
                # Find where the digit starts
                note_part = ''
                octave_part = ''
                for i, char in enumerate(name):
                    if char.isdigit():
                        note_part = name[:i]
                        octave_part = name[i:]
                        break
            
            if note_part in note_map and octave_part.isdigit():
                octave = int(octave_part)
                midi_num = (octave + 1) * 12 + note_map[note_part]
                
                # Try to render the MIDI file
                sound = render_midi_to_sound(str(midi_file), duration=5.0)
                
                if sound:
                    samples[midi_num] = sound
                    rendered_count += 1
                    print(f"  ✓ Rendered: {name} (MIDI {midi_num})")
                else:
                    # Store path for fallback
                    samples[midi_num] = None
                
                loaded_count += 1
                
        except Exception as e:
            print(f"  ⚠️ Error loading {midi_file.name}: {e}")
    
    if rendered_count > 0:
        print(f"✓ Rendered {rendered_count}/{loaded_count} piano samples using synthesis")
    else:
        print(f"⚠️ No MIDI files could be rendered")
        print(f"  Will use default synthesized sounds")
        samples = {}  # Clear the None values
    
    return samples


class Note:
    """Represents a single note to be displayed and played."""
    def __init__(self, midi, time, duration, velocity, hand=None, finger=None):
        self.midi = midi
        self.time = time
        self.duration = duration
        self.velocity = velocity
        self.hand = hand  # 'left', 'right', or None
        self.finger = finger  # 1-5 or None
        self.played = False
        self.sound = None
    
    def get_y(self, min_midi, max_midi, screen_height, key_height):
        """Get the Y position for this note."""
        # Invert so higher notes are at the top
        total_keys = max_midi - min_midi + 1
        key_index = max_midi - self.midi
        return int(key_index * key_height)
    
    def get_x(self, current_time, timeline_x, scroll_speed):
        """Get the X position for this note based on current time."""
        time_offset = self.time - current_time
        return int(timeline_x + time_offset * scroll_speed)
    
    def get_width(self, scroll_speed):
        """Get the width of this note in pixels."""
        return max(3, int(self.duration * scroll_speed))


class PianoVisualizer:
    """Main visualizer class."""
    
    def __init__(self, json_path=None):
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        title = f"Piano Visualizer - {Path(json_path).stem}" if json_path else "Piano Visualizer"
        pygame.display.set_caption(title)
        self.clock = pygame.time.Clock()
        
        # Load piano samples
        # Disabled for now - using synthesis only
        # self.piano_samples = load_piano_samples()
        self.piano_samples = {}
        
        self.notes = []
        self.current_file_path = json_path
        if json_path and Path(json_path).exists():
            self.load_json(json_path)
        else:
            if json_path:
                print(f"⚠️ File not found: {json_path}")
                print("Starting with empty workspace. Use File > Open to load a file.")
        
        # Calculate key height based on screen height and MIDI range
        self.min_midi = MIN_MIDI
        self.max_midi = MAX_MIDI
        self.update_midi_range()
        
        # Calculate available height for piano keys (subtract menu bar and bottom info area)
        available_height = SCREEN_HEIGHT - CONTENT_Y_OFFSET - 40  # 40 pixels for bottom info
        self.key_height = available_height // (self.max_midi - self.min_midi + 1)
        
        # Playback state
        self.current_time = -2.0  # Start 2 seconds before first note
        self.playing = True
        self.scroll_speed = SCROLL_SPEED
        
        # Active notes for visual feedback
        self.active_notes = set()
        
        # Sound cache: {(midi, duration_bucket, velocity_bucket): Sound}
        self.sound_cache = {}
        
        # Sound generation thread pool
        self.sound_queue = Queue()
        self.sound_generation_thread = threading.Thread(target=self._sound_generation_worker, daemon=True)
        self.sound_generation_thread.start()
        self.pending_sounds = {}  # {note_id: cache_key} - tracks sounds being generated
        
        # Font for labels
        self.font = pygame.font.SysFont('Arial', 10)
        self.title_font = pygame.font.SysFont('Arial', 16)
        self.menu_font = pygame.font.SysFont('Arial', 14)
        self.finger_font = pygame.font.SysFont('Arial', 12, bold=True)
        
        # Menu state
        self.menu_open = None  # Which menu is open (None, 'file')
        self.current_file_path = json_path
        
        # Hand assignments: individual note overrides {(midi, time): 'left'/'right'}
        self.note_hand_overrides = {}
        
        # Hand divider line (MIDI number where hands split)
        # Notes >= divider_midi are right hand, < divider_midi are left hand
        self.divider_midi = 60  # Middle C by default
        
        # Divider keyframes: list of (time, midi) tuples for animation
        self.divider_keyframes = [(0, 60)]  # Default: stay at middle C
        
        # Divider drag state
        self.dragging_divider = False
        self.hovering_divider = False
        self.editing_mode = False  # When true, can create/edit keyframes
        
        # Keyframe dragging
        self.dragging_keyframe = None  # Index of keyframe being dragged
        self.hovering_keyframe = None  # Index of keyframe being hovered
        
        # Note selection for individual assignment
        self.selected_note = None  # (note_object, rect) tuple
        
        # Finger assignments: {(midi, time): finger_number}
        self.note_finger_assignments = {}
        
        # Progress tracking for background operations
        self.progress_message = None
        self.progress_percent = 0
        
        # Finger assignment settings
        self.hand_size = 'M'  # XS, S, M, L, XL
        self.search_depth = 9  # 1-9
        self.finger_method = 'pianoplayer'  # 'pianoplayer' or 'deep_learning'
        
    def update_midi_range(self):
        """Update MIDI range to show full 88-key piano."""
        # Always show full piano range (88 keys: A0 to C8)
        self.min_midi = MIN_MIDI  # 21 (A0)
        self.max_midi = MAX_MIDI  # 108 (C8)
    
    def load_json(self, json_path):
        """Load notes from JSON file."""
        self.current_file_path = json_path
        
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Update window title
        pygame.display.set_caption(f"Piano Visualizer - {Path(json_path).stem}")
        
        # Load hand divider keyframes if present
        if 'dividerKeyframes' in data:
            self.divider_keyframes = [(kf['time'], kf['midi']) for kf in data['dividerKeyframes']]
            # Sort by time
            self.divider_keyframes.sort(key=lambda x: x[0])
            # Set initial divider to first keyframe
            if self.divider_keyframes:
                self.divider_midi = self.divider_keyframes[0][1]
        elif 'handDivider' in data:
            # Legacy: single position
            self.divider_midi = data['handDivider']
            self.divider_keyframes = [(0, self.divider_midi)]
        else:
            self.divider_midi = 60  # Middle C
            self.divider_keyframes = [(0, 60)]
        
        # Load individual note hand overrides if present
        if 'noteHandOverrides' in data:
            self.note_hand_overrides = {}
            for key_str, hand in data['noteHandOverrides'].items():
                midi, time = key_str.split(',')
                self.note_hand_overrides[(int(midi), float(time))] = hand
        else:
            self.note_hand_overrides = {}
        
        # Load finger assignments if present
        if 'noteFingerAssignments' in data:
            self.note_finger_assignments = {}
            for key_str, finger in data['noteFingerAssignments'].items():
                midi, time = key_str.split(',')
                self.note_finger_assignments[(int(midi), float(time))] = finger
        else:
            self.note_finger_assignments = {}
        
        # Extract notes from all tracks
        all_notes = []
        
        # Check for supportingTracks
        if 'supportingTracks' in data:
            for track in data['supportingTracks']:
                if 'notes' in track:
                    all_notes.extend(track['notes'])
        
        # Check for main notes array
        if 'notes' in data:
            all_notes.extend(data['notes'])
        
        # Check for tracks
        if 'tracks' in data:
            for track in data['tracks']:
                if 'notes' in track:
                    all_notes.extend(track['notes'])
        
        # Create Note objects
        for note_data in all_notes:
            # Handle both 'midi' and 'note' field names
            midi = note_data.get('midi') or note_data.get('note', 60)
            # Handle both 'time' and 'start' field names
            time = note_data.get('time') or note_data.get('start', 0)
            duration = note_data.get('duration', 0.5)
            velocity = note_data.get('velocity', 0.8)
            
            # Check for stored hand override
            note_key = (midi, time)
            if note_key in self.note_hand_overrides:
                hand = self.note_hand_overrides[note_key]
            elif 'hand' in note_data:
                hand = note_data['hand']
            else:
                hand = None  # Will be determined by divider line
            
            # Check for finger assignment
            finger = None
            if note_key in self.note_finger_assignments:
                finger = self.note_finger_assignments[note_key]
            elif 'finger' in note_data:
                finger = note_data['finger']
            
            self.notes.append(Note(midi, time, duration, velocity, hand, finger))
        
        # Sort notes by time
        self.notes.sort(key=lambda n: n.time)
        
        print(f"Loaded {len(self.notes)} notes")
        if self.notes:
            print(f"Duration: {self.notes[-1].time + self.notes[-1].duration:.2f} seconds")
    
    def get_divider_at_time(self, time):
        """Get the divider MIDI position at a specific time (with interpolation)."""
        if not self.divider_keyframes:
            return 60
        
        # Find the surrounding keyframes
        if time <= self.divider_keyframes[0][0]:
            return self.divider_keyframes[0][1]
        
        if time >= self.divider_keyframes[-1][0]:
            return self.divider_keyframes[-1][1]
        
        # Find keyframes before and after current time
        for i in range(len(self.divider_keyframes) - 1):
            t1, midi1 = self.divider_keyframes[i]
            t2, midi2 = self.divider_keyframes[i + 1]
            
            if t1 <= time <= t2:
                # Linear interpolation
                if t2 == t1:
                    return midi1
                progress = (time - t1) / (t2 - t1)
                interpolated_midi = midi1 + (midi2 - midi1) * progress
                return int(round(interpolated_midi))
        
        return self.divider_keyframes[-1][1]
    
    def update_divider_position(self):
        """Update the divider position based on current playback time."""
        if not self.editing_mode and not self.dragging_divider:
            self.divider_midi = self.get_divider_at_time(self.current_time)
    
    def add_divider_keyframe(self, time, midi):
        """Add or update a divider keyframe at the specified time."""
        # Check if keyframe exists at this time (within 0.1s tolerance)
        for i, (kf_time, kf_midi) in enumerate(self.divider_keyframes):
            if abs(kf_time - time) < 0.1:
                # Update existing keyframe
                self.divider_keyframes[i] = (time, midi)
                self.divider_keyframes.sort(key=lambda x: x[0])
                return
        
        # Add new keyframe
        self.divider_keyframes.append((time, midi))
        self.divider_keyframes.sort(key=lambda x: x[0])
    
    def get_note_hand(self, note):
        """Get the hand assignment for a note (considering overrides and divider)."""
        # Check for explicit hand assignment on the note
        if note.hand:
            return note.hand
        
        # Check for override
        note_key = (note.midi, note.time)
        if note_key in self.note_hand_overrides:
            return self.note_hand_overrides[note_key]
        
        # Use divider line - notes above (higher pitch) the divider are right hand
        return 'right' if note.midi > self.divider_midi else 'left'
    

    
    def draw_piano_keys(self):
        """Draw the piano keys on the left side."""
        for midi in range(self.min_midi, self.max_midi + 1):
            y = CONTENT_Y_OFFSET + (self.max_midi - midi) * self.key_height
            
            # Determine key color based on divider line
            if midi in self.active_notes:
                color = NOTE_ACTIVE_COLOR
            elif midi > self.divider_midi:
                # Right hand side (above the divider line)
                if is_black_key(midi):
                    color = (100, 50, 50)  # Darker red for black keys
                else:
                    color = (220, 150, 150)  # Light red for white keys
            else:
                # Left hand side (at or below the divider line)
                if is_black_key(midi):
                    color = (40, 60, 100)  # Darker blue for black keys
                else:
                    color = (150, 180, 220)  # Light blue for white keys
            
            # Draw key
            pygame.draw.rect(self.screen, color, 
                           (PIANO_X, y, KEY_WIDTH - 2, self.key_height - 1))
            
            # Draw note name for all keys
            note_name = midi_to_note_name(midi)
            text_color = BLACK if color in [NOTE_ACTIVE_COLOR] or midi > self.divider_midi else WHITE
            if midi <= self.divider_midi and not is_black_key(midi):
                text_color = BLACK
            text = self.font.render(note_name, True, text_color)
            # Center text vertically in the key
            text_rect = text.get_rect()
            text_y = y + (self.key_height - text_rect.height) // 2
            self.screen.blit(text, (PIANO_X + 5, text_y))
        
        # Draw the divider line
        divider_y = CONTENT_Y_OFFSET + (self.max_midi - self.divider_midi) * self.key_height
        divider_color = DIVIDER_HOVER if self.hovering_divider else DIVIDER_COLOR
        
        # Draw thick line across piano keys and timeline
        pygame.draw.line(self.screen, divider_color, 
                        (PIANO_X, divider_y), (SCREEN_WIDTH, divider_y), 3)
        
        # Draw drag handle on the left
        handle_rect = pygame.Rect(PIANO_X, divider_y - 5, 20, 10)
        pygame.draw.rect(self.screen, divider_color, handle_rect)
        pygame.draw.rect(self.screen, WHITE, handle_rect, 1)
        
        # Draw keyframe indicators if in editing mode
        if self.editing_mode:
            for i, (kf_time, kf_midi) in enumerate(self.divider_keyframes):
                # Draw on timeline
                kf_y = CONTENT_Y_OFFSET + (self.max_midi - kf_midi) * self.key_height
                kf_x = TIMELINE_X + (kf_time - self.current_time) * self.scroll_speed
                
                if 0 <= kf_x <= SCREEN_WIDTH:
                    # Draw keyframe diamond with different color if hovering or dragging
                    is_active = i == self.hovering_keyframe or i == self.dragging_keyframe
                    outer_color = (255, 255, 0) if is_active else (200, 200, 0)
                    inner_color = (255, 255, 100) if is_active else divider_color
                    
                    # Draw keyframe circle
                    radius = 6 if is_active else 5
                    pygame.draw.circle(self.screen, outer_color, (int(kf_x), int(kf_y)), radius)
                    pygame.draw.circle(self.screen, inner_color, (int(kf_x), int(kf_y)), radius - 2)
    
    def draw_timeline(self):
        """Draw the vertical timeline."""
        pygame.draw.line(self.screen, TIMELINE_COLOR, 
                        (TIMELINE_X, CONTENT_Y_OFFSET), (TIMELINE_X, SCREEN_HEIGHT), 2)
    
    def draw_notes(self):
        """Draw all visible notes."""
        visible_start = self.current_time - 1
        visible_end = self.current_time + (SCREEN_WIDTH - TIMELINE_X) / self.scroll_speed + 1
        
        for note in self.notes:
            # Skip notes that are not visible
            if note.time + note.duration < visible_start or note.time > visible_end:
                continue
            
            x = note.get_x(self.current_time, TIMELINE_X, self.scroll_speed)
            y = CONTENT_Y_OFFSET + note.get_y(self.min_midi, self.max_midi, SCREEN_HEIGHT, self.key_height)
            width = note.get_width(self.scroll_speed)
            
            # Skip if off screen
            if x + width < 0 or x > SCREEN_WIDTH:
                continue
            
            # Preload sound for visible notes that haven't been cached yet
            self._preload_note_sound(note)
            
            # Determine color based on whether THIS specific note is currently playing
            # A note is active if it's currently crossing the timeline
            is_note_active = note.time <= self.current_time < note.time + note.duration
            
            # Get hand assignment for this note
            hand = self.get_note_hand(note)
            
            # Check if this note is selected
            is_selected = self.selected_note and self.selected_note[0] == note
            
            if is_selected:
                color = SELECTION_COLOR
            elif is_note_active:
                color = NOTE_ACTIVE_COLOR
            elif hand == 'left':
                color = LEFT_HAND_COLOR
            elif hand == 'right':
                color = RIGHT_HAND_COLOR
            else:
                # Vary color based on velocity
                intensity = int(100 + note.velocity * 155)
                color = (intensity // 2, intensity, 255)
            
            # Draw note rectangle with rounded corners effect
            note_rect = pygame.Rect(x, y + 1, width, self.key_height - 2)
            pygame.draw.rect(self.screen, color, note_rect, border_radius=3)
            
            # Draw border (thicker if selected)
            border_width = 2 if is_selected else 1
            pygame.draw.rect(self.screen, WHITE, note_rect, border_width, border_radius=3)
            
            # Draw finger number if assigned
            note_key = (note.midi, note.time)
            # Check both the note object and the assignments dictionary
            finger = note.finger
            if not finger and note_key in self.note_finger_assignments:
                finger = self.note_finger_assignments[note_key]
            
            if finger and 1 <= finger <= 5:
                # Draw finger circle background
                finger_x = x + width // 2
                finger_y = y + self.key_height // 2
                
                # Only draw if the note is wide enough
                if width >= 15:
                    # Background circle
                    bg_color = FINGER_COLORS.get(finger, WHITE)
                    pygame.draw.circle(self.screen, bg_color, (finger_x, finger_y), 8)
                    pygame.draw.circle(self.screen, FINGER_TEXT_COLOR, (finger_x, finger_y), 8, 1)
                    
                    # Finger number text
                    finger_text = self.finger_font.render(str(finger), True, FINGER_TEXT_COLOR)
                    text_rect = finger_text.get_rect(center=(finger_x, finger_y))
                    self.screen.blit(finger_text, text_rect)
            
            # Store rect for click detection (all visible notes are clickable)
            if not hasattr(self, 'clickable_notes'):
                self.clickable_notes = []
            self.clickable_notes.append((note, note_rect))
    
    def draw_grid(self):
        """Draw horizontal grid lines for each key."""
        for midi in range(self.min_midi, self.max_midi + 1):
            y = CONTENT_Y_OFFSET + (self.max_midi - midi) * self.key_height
            color = GRAY if is_black_key(midi) else DARK_GRAY
            pygame.draw.line(self.screen, color, 
                           (TIMELINE_X, y), (SCREEN_WIDTH, y), 1)
    
    def draw_time_markers(self):
        """Draw time markers at the top."""
        for i in range(-2, 20):
            time_mark = int(self.current_time) + i
            if time_mark < 0:
                continue
            x = TIMELINE_X + (time_mark - self.current_time) * self.scroll_speed
            if 0 <= x <= SCREEN_WIDTH:
                pygame.draw.line(self.screen, GRAY, (x, CONTENT_Y_OFFSET), (x, CONTENT_Y_OFFSET + 20), 1)
                text = self.font.render(f"{time_mark}s", True, WHITE)
                self.screen.blit(text, (x + 2, CONTENT_Y_OFFSET + 2))
    
    def draw_info(self):
        """Draw playback info."""
        if self.selected_note:
            note = self.selected_note[0]
            note_key = (note.midi, note.time)
            # Check both note object and assignments dictionary
            finger = note.finger or self.note_finger_assignments.get(note_key)
            finger_text = f" | Current finger: {finger}" if finger else ""
            info_text = f"Note selected{finger_text} | 1-5: Assign finger | 0: Clear finger | L/R: Hand | C: Clear | ESC: Cancel"
        elif self.editing_mode:
            info_text = f"EDIT MODE | Drag keyframes or divider | K: Add keyframe | DEL: Remove | E: Exit"
        else:
            info_text = f"Time: {self.current_time:.2f}s | Speed: {self.scroll_speed} px/s | "
            info_text += "E: Edit divider | Click notes to assign"
        text = self.title_font.render(info_text, True, WHITE)
        self.screen.blit(text, (TIMELINE_X + 10, SCREEN_HEIGHT - 25))
    
    def draw_legend(self):
        """Draw color legend for hand assignments."""
        legend_x = SCREEN_WIDTH - 200
        legend_y = SCREEN_HEIGHT - 150
        
        # Draw legend background
        legend_bg = pygame.Rect(legend_x - 10, legend_y - 5, 190, 130)
        pygame.draw.rect(self.screen, MENU_BG, legend_bg)
        pygame.draw.rect(self.screen, MENU_BORDER, legend_bg, 1)
        
        # Title
        title = self.menu_font.render("Legend", True, WHITE)
        self.screen.blit(title, (legend_x, legend_y))
        
        # Left hand
        left_rect = pygame.Rect(legend_x, legend_y + 20, 30, 15)
        pygame.draw.rect(self.screen, LEFT_HAND_COLOR, left_rect)
        pygame.draw.rect(self.screen, WHITE, left_rect, 1)
        left_text = self.font.render("Left Hand", True, WHITE)
        self.screen.blit(left_text, (legend_x + 35, legend_y + 22))
        
        # Right hand
        right_rect = pygame.Rect(legend_x, legend_y + 40, 30, 15)
        pygame.draw.rect(self.screen, RIGHT_HAND_COLOR, right_rect)
        pygame.draw.rect(self.screen, WHITE, right_rect, 1)
        right_text = self.font.render("Right Hand", True, WHITE)
        self.screen.blit(right_text, (legend_x + 35, legend_y + 42))
        
        # Finger colors
        finger_title = self.font.render("Fingers:", True, WHITE)
        self.screen.blit(finger_title, (legend_x, legend_y + 60))
        
        for finger in range(1, 6):
            y_offset = legend_y + 75 + (finger - 1) * 12
            # Small circle with finger color
            center_x = legend_x + 10
            center_y = y_offset + 3
            pygame.draw.circle(self.screen, FINGER_COLORS[finger], (center_x, center_y), 6)
            pygame.draw.circle(self.screen, FINGER_TEXT_COLOR, (center_x, center_y), 6, 1)
            
            # Finger number
            finger_text = self.font.render(f"{finger}", True, FINGER_TEXT_COLOR)
            text_rect = finger_text.get_rect(center=(center_x, center_y))
            self.screen.blit(finger_text, text_rect)
            
            # Finger name
            finger_names = ["Thumb", "Index", "Middle", "Ring", "Pinky"]
            name_text = self.font.render(finger_names[finger - 1], True, WHITE)
            self.screen.blit(name_text, (legend_x + 20, y_offset))
    
    def draw_progress_overlay(self):
        """Draw progress overlay for background operations."""
        if not self.progress_message:
            return
        
        # Semi-transparent overlay
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
        overlay.set_alpha(200)
        overlay.fill((0, 0, 0))
        self.screen.blit(overlay, (0, 0))
        
        # Progress box
        box_width = 500
        box_height = 120
        box_x = (SCREEN_WIDTH - box_width) // 2
        box_y = (SCREEN_HEIGHT - box_height) // 2
        
        # Draw box
        pygame.draw.rect(self.screen, MENU_BG, (box_x, box_y, box_width, box_height))
        pygame.draw.rect(self.screen, MENU_BORDER, (box_x, box_y, box_width, box_height), 2)
        
        # Draw message
        msg_text = self.title_font.render(self.progress_message, True, WHITE)
        msg_rect = msg_text.get_rect(center=(SCREEN_WIDTH // 2, box_y + 30))
        self.screen.blit(msg_text, msg_rect)
        
        # Draw progress bar
        bar_width = 400
        bar_height = 30
        bar_x = (SCREEN_WIDTH - bar_width) // 2
        bar_y = box_y + 60
        
        # Background
        pygame.draw.rect(self.screen, DARK_GRAY, (bar_x, bar_y, bar_width, bar_height))
        
        # Progress fill
        fill_width = int(bar_width * (self.progress_percent / 100))
        if fill_width > 0:
            pygame.draw.rect(self.screen, (50, 200, 50), (bar_x, bar_y, fill_width, bar_height))
        
        # Border
        pygame.draw.rect(self.screen, WHITE, (bar_x, bar_y, bar_width, bar_height), 2)
        
        # Percentage text
        percent_text = self.menu_font.render(f"{int(self.progress_percent)}%", True, WHITE)
        percent_rect = percent_text.get_rect(center=(SCREEN_WIDTH // 2, bar_y + bar_height // 2))
        self.screen.blit(percent_text, percent_rect)
    
    def draw_menu_bar(self):
        """Draw the top menu bar."""
        # Draw menu bar background
        pygame.draw.rect(self.screen, MENU_BG, (0, 0, SCREEN_WIDTH, MENU_HEIGHT))
        pygame.draw.line(self.screen, MENU_BORDER, (0, MENU_HEIGHT), (SCREEN_WIDTH, MENU_HEIGHT), 1)
        
        mouse_pos = pygame.mouse.get_pos()
        
        # File menu button
        file_rect = pygame.Rect(10, 0, 50, MENU_HEIGHT)
        if file_rect.collidepoint(mouse_pos) or self.menu_open == 'file':
            pygame.draw.rect(self.screen, MENU_HOVER, file_rect)
        file_text = self.menu_font.render("File", True, WHITE)
        self.screen.blit(file_text, (20, 7))
        
        # Settings menu button
        settings_rect = pygame.Rect(70, 0, 70, MENU_HEIGHT)
        if settings_rect.collidepoint(mouse_pos) or self.menu_open == 'settings':
            pygame.draw.rect(self.screen, MENU_HOVER, settings_rect)
        settings_text = self.menu_font.render("Settings", True, WHITE)
        self.screen.blit(settings_text, (80, 7))
        
        # Playback controls
        control_x = 200
        button_width = 60
        button_spacing = 5
        
        # Rewind button
        rewind_rect = pygame.Rect(control_x, 5, button_width, MENU_HEIGHT - 10)
        self.rewind_button = rewind_rect
        if rewind_rect.collidepoint(mouse_pos):
            pygame.draw.rect(self.screen, MENU_HOVER, rewind_rect, border_radius=3)
        else:
            pygame.draw.rect(self.screen, MENU_BORDER, rewind_rect, 1, border_radius=3)
        rewind_text = self.font.render("⏮ Start", True, WHITE)
        self.screen.blit(rewind_text, (control_x + 8, 10))
        
        # Play/Pause button
        control_x += button_width + button_spacing
        play_rect = pygame.Rect(control_x, 5, button_width, MENU_HEIGHT - 10)
        self.play_button = play_rect
        if play_rect.collidepoint(mouse_pos):
            pygame.draw.rect(self.screen, MENU_HOVER, play_rect, border_radius=3)
        else:
            pygame.draw.rect(self.screen, MENU_BORDER, play_rect, 1, border_radius=3)
        play_text = self.font.render("⏸ Pause" if self.playing else "▶ Play", True, WHITE)
        self.screen.blit(play_text, (control_x + 8, 10))
        
        # Stop button
        control_x += button_width + button_spacing
        stop_rect = pygame.Rect(control_x, 5, button_width, MENU_HEIGHT - 10)
        self.stop_button = stop_rect
        if stop_rect.collidepoint(mouse_pos):
            pygame.draw.rect(self.screen, MENU_HOVER, stop_rect, border_radius=3)
        else:
            pygame.draw.rect(self.screen, MENU_BORDER, stop_rect, 1, border_radius=3)
        stop_text = self.font.render("⏹ Stop", True, WHITE)
        self.screen.blit(stop_text, (control_x + 8, 10))
        
        # Draw dropdown if open
        if self.menu_open == 'file':
            self.draw_file_dropdown()
        elif self.menu_open == 'settings':
            self.draw_settings_dropdown()
    
    def draw_file_dropdown(self):
        """Draw the File dropdown menu."""
        dropdown_x = 10
        dropdown_y = MENU_HEIGHT
        
        menu_items = [
            ("Open...", self.open_file),
            ("Save", self.save_file),
            ("Save As...", self.save_file_as),
            ("---", None),  # Separator
            ("Auto-Assign Fingers", self.auto_assign_fingers),
        ]
        
        # Draw dropdown background
        dropdown_height = len(menu_items) * 30
        pygame.draw.rect(self.screen, MENU_BG, 
                        (dropdown_x, dropdown_y, DROPDOWN_WIDTH, dropdown_height))
        pygame.draw.rect(self.screen, MENU_BORDER, 
                        (dropdown_x, dropdown_y, DROPDOWN_WIDTH, dropdown_height), 1)
        
        mouse_pos = pygame.mouse.get_pos()
        
        for i, (label, _) in enumerate(menu_items):
            if label == "---":
                # Draw separator
                sep_y = dropdown_y + i * 30 + 15
                pygame.draw.line(self.screen, MENU_BORDER, 
                               (dropdown_x + 5, sep_y), (dropdown_x + DROPDOWN_WIDTH - 5, sep_y), 1)
                continue
                
            item_rect = pygame.Rect(dropdown_x, dropdown_y + i * 30, DROPDOWN_WIDTH, 30)
            
            if item_rect.collidepoint(mouse_pos):
                pygame.draw.rect(self.screen, MENU_HOVER, item_rect)
            
            text = self.menu_font.render(label, True, WHITE)
            self.screen.blit(text, (dropdown_x + 10, dropdown_y + i * 30 + 7))
        
        self.dropdown_items = menu_items
    
    def get_dropdown_item_at(self, pos):
        """Get the dropdown menu item at the given position."""
        if self.menu_open != 'file':
            return None
        
        dropdown_x = 10
        dropdown_y = MENU_HEIGHT
        
        menu_items = [
            ("Open...", self.open_file),
            ("Save", self.save_file),
            ("Save As...", self.save_file_as),
            ("---", None),  # Separator
            ("Auto-Assign Fingers", self.auto_assign_fingers),
        ]
        
        for i, (label, action) in enumerate(menu_items):
            if label == "---":
                # Draw separator
                sep_y = dropdown_y + i * 30 + 15
                pygame.draw.line(self.screen, MENU_BORDER, 
                               (dropdown_x + 5, sep_y), (dropdown_x + DROPDOWN_WIDTH - 5, sep_y), 1)
                continue
            item_rect = pygame.Rect(dropdown_x, dropdown_y + i * 30, DROPDOWN_WIDTH, 30)
            if item_rect.collidepoint(pos):
                return action
        
        return None
    
    def open_file(self):
        """Open a JSON file."""
        self.playing = False
        file_path = filedialog.askopenfilename(
            title="Open JSON File",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialdir=Path(self.current_file_path).parent if self.current_file_path else None
        )
        
        if file_path:
            self.notes = []
            self.load_json(file_path)
            self.update_midi_range()
            # Recalculate key height to fit all keys on screen
            available_height = SCREEN_HEIGHT - CONTENT_Y_OFFSET - 40
            self.key_height = available_height // (self.max_midi - self.min_midi + 1)
            self.current_time = -2.0
            # Clear sound cache when loading new file
            self.sound_cache = {}
            self.pending_sounds = {}
        
        self.menu_open = None
    
    def save_file(self):
        """Save the current file."""
        if self.current_file_path:
            self.save_to_file(self.current_file_path)
        else:
            self.save_file_as()
        self.menu_open = None
    
    def save_file_as(self):
        """Save to a new file."""
        self.playing = False
        file_path = filedialog.asksaveasfilename(
            title="Save JSON File",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            defaultextension=".json",
            initialdir=Path(self.current_file_path).parent if self.current_file_path else None
        )
        
        if file_path:
            self.save_to_file(file_path)
            self.current_file_path = file_path
            pygame.display.set_caption(f"Piano Visualizer - {Path(file_path).stem}")
        
        self.menu_open = None
    
    def save_to_file(self, file_path):
        """Save notes to a JSON file."""
        # Convert note overrides to serializable format
        note_overrides_str = {}
        for (midi, time), hand in self.note_hand_overrides.items():
            key = f"{midi},{time}"
            note_overrides_str[key] = hand
        
        # Convert finger assignments to serializable format
        finger_assignments_str = {}
        for (midi, time), finger in self.note_finger_assignments.items():
            key = f"{midi},{time}"
            finger_assignments_str[key] = finger
        
        # Convert divider keyframes to serializable format
        divider_kf_list = [{"time": time, "midi": midi} for time, midi in self.divider_keyframes]
        
        data = {
            "dividerKeyframes": divider_kf_list,
            "noteHandOverrides": note_overrides_str,
            "noteFingerAssignments": finger_assignments_str,
            "supportingTracks": [
                {
                    "notes": [
                        {
                            "midi": note.midi,
                            "time": note.time,
                            "velocity": note.velocity,
                            "duration": note.duration,
                            "hand": self.get_note_hand(note),
                            "finger": self.note_finger_assignments.get((note.midi, note.time))
                        }
                        for note in self.notes
                    ]
                }
            ]
        }
        
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        
        print(f"Saved to: {file_path}")
    
    def draw_settings_dropdown(self):
        """Draw the Settings dropdown menu."""
        dropdown_x = 70
        dropdown_y = MENU_HEIGHT
        
        # Menu items
        method_display = "PianoPlayer" if self.finger_method == 'pianoplayer' else "Deep Learning"
        menu_items = [
            f"Hand Size: {self.hand_size}",
            f"Search Depth: {self.search_depth}",
            f"Method: {method_display}",
        ]
        
        # Draw dropdown background
        dropdown_height = len(menu_items) * 30
        pygame.draw.rect(self.screen, MENU_BG, 
                        (dropdown_x, dropdown_y, DROPDOWN_WIDTH + 20, dropdown_height))
        pygame.draw.rect(self.screen, MENU_BORDER, 
                        (dropdown_x, dropdown_y, DROPDOWN_WIDTH + 20, dropdown_height), 1)
        
        mouse_pos = pygame.mouse.get_pos()
        
        for i, label in enumerate(menu_items):
            item_rect = pygame.Rect(dropdown_x, dropdown_y + i * 30, DROPDOWN_WIDTH + 20, 30)
            
            if item_rect.collidepoint(mouse_pos):
                pygame.draw.rect(self.screen, MENU_HOVER, item_rect)
            
            text = self.menu_font.render(label, True, WHITE)
            self.screen.blit(text, (dropdown_x + 10, dropdown_y + i * 30 + 7))
    
    def get_settings_item_at(self, pos):
        """Get the settings menu item at the given position."""
        dropdown_x = 70
        dropdown_y = MENU_HEIGHT
        
        menu_items = [
            ("hand_size", self.set_hand_size),
            ("search_depth", self.set_search_depth),
            ("method", self.set_finger_method),
        ]
        
        for i, (_, action) in enumerate(menu_items):
            item_rect = pygame.Rect(dropdown_x, dropdown_y + i * 30, DROPDOWN_WIDTH + 20, 30)
            if item_rect.collidepoint(pos):
                return action
        
        return None
    
    def set_hand_size(self):
        """Set hand size for finger assignment."""
        from tkinter import simpledialog
        hand_size = simpledialog.askstring(
            "Hand Size",
            "Enter hand size:\nXS (extra small)\nS (small)\nM (medium)\nL (large)\nXL (extra large)",
            initialvalue=self.hand_size
        )
        
        if hand_size:
            hand_size = hand_size.upper().strip()
            if hand_size in ['XS', 'S', 'M', 'L', 'XL']:
                self.hand_size = hand_size
                print(f"Hand size set to: {self.hand_size}")
            else:
                print(f"⚠️ Invalid hand size: {hand_size}")
        
        self.menu_open = None
    
    def set_search_depth(self):
        """Set search depth for finger assignment."""
        from tkinter import simpledialog
        depth_str = simpledialog.askstring(
            "Search Depth",
            "Enter search depth (1-9):\n1 = Fast but basic\n5 = Balanced\n9 = Thorough but slower",
            initialvalue=str(self.search_depth)
        )
        
        if depth_str:
            try:
                depth = int(depth_str.strip())
                if 1 <= depth <= 9:
                    self.search_depth = depth
                    print(f"Search depth set to: {self.search_depth}")
                else:
                    print(f"⚠️ Invalid depth: {depth}. Must be 1-9")
            except ValueError:
                print(f"⚠️ Invalid depth: {depth_str}")
        
        self.menu_open = None
    
    def set_finger_method(self):
        """Set finger assignment method."""
        from tkinter import simpledialog
        method = simpledialog.askstring(
            "Finger Assignment Method",
            "Choose method:\n1 = PianoPlayer (rule-based)\n2 = Deep Learning (neural network)",
            initialvalue="1" if self.finger_method == 'pianoplayer' else "2"
        )
        
        if method:
            method = method.strip()
            if method == "1":
                self.finger_method = 'pianoplayer'
                print(f"Finger assignment method set to: PianoPlayer (rule-based)")
            elif method == "2":
                self.finger_method = 'deep_learning'
                print(f"Finger assignment method set to: Deep Learning (neural network)")
            else:
                print(f"⚠️ Invalid method: {method}. Choose 1 or 2")
        
        self.menu_open = None
    
    def auto_assign_fingers(self):
        """Automatically assign fingers using the selected method."""
        
        if self.finger_method == 'pianoplayer':
            self.auto_assign_fingers_pianoplayer()
        else:
            self.auto_assign_fingers_deep_learning()
    
    def auto_assign_fingers_pianoplayer(self):
        """Automatically assign fingers using the pianoplayer library."""
        
        # Use stored settings instead of prompting
        hand_size = self.hand_size
        depth = self.search_depth
        
        print(f"Using PianoPlayer method with hand size: {hand_size}, search depth: {depth}")
        
        # Define the background task
        def assign_fingers_task():
            try:
                import sys
                import os
                # Add the pianoplayer library to the path
                lib_path = os.path.join(os.path.dirname(__file__), 'lib', 'finger_assignment')
                if lib_path not in sys.path:
                    sys.path.insert(0, lib_path)
                
                from music21 import stream, note as m21note
                from pianoplayer.hand import Hand
                from pianoplayer import scorereader
                
                print("=" * 50)
                print("AUTOMATIC FINGER ASSIGNMENT (PianoPlayer)")
                print("=" * 50)
                
                self.progress_message = "Analyzing notes..."
                self.progress_percent = 5
                
                # Create separate scores for left and right hand
                left_score = stream.Score()
                left_part = stream.Part()
                right_score = stream.Score()
                right_part = stream.Part()
                
                # Sort notes by time and hand
                left_notes = []
                right_notes = []
                
                print("📊 Analyzing notes by hand...")
                for note in sorted(self.notes, key=lambda n: n.time):
                    hand = self.get_note_hand(note)
                    m_note = m21note.Note(note.midi)
                    m_note.offset = note.time
                    m_note.quarterLength = note.duration * 2  # Approximate conversion
                    
                    if hand == 'left':
                        left_notes.append((note, m_note))
                        left_part.append(m_note)
                    else:  # right or None defaults to right
                        right_notes.append((note, m_note))
                        right_part.append(m_note)
                
                print(f"   Left hand: {len(left_notes)} notes")
                print(f"   Right hand: {len(right_notes)} notes")
                
                self.progress_percent = 10
                
                # Add parts to scores
                left_score.append(left_part)
                right_score.append(right_part)
                
                # Generate fingering for each hand
                assigned_count = 0
                
                if left_notes:
                    self.progress_message = f"Processing LEFT hand ({len(left_notes)} notes)..."
                    self.progress_percent = 20
                    
                    print(f"\n🤚 Processing LEFT HAND ({len(left_notes)} notes)...")
                    print(f"   Hand size: {hand_size}")
                    print(f"   Search depth: {depth}")
                    print("   This may take a moment - calculating optimal fingering...")
                    left_noteseq = scorereader.reader(left_score, beam=0)
                    left_hand = Hand(left_noteseq, side="left", size=hand_size)
                    left_hand.depth = depth  # Set search depth
                    left_hand.verbose = False  # Suppress verbose output
                    left_hand.generate()
                    print("   ✓ Left hand processing complete!")
                    
                    self.progress_percent = 50
                    
                    # Apply fingering to our notes
                    for i, (orig_note, _) in enumerate(left_notes):
                        if i < len(left_hand.noteseq):
                            finger = left_hand.noteseq[i].fingering
                            if finger and 1 <= finger <= 5:
                                note_key = (orig_note.midi, orig_note.time)
                                self.note_finger_assignments[note_key] = finger
                                orig_note.finger = finger
                                assigned_count += 1
                    print(f"   Assigned {assigned_count} fingers")
                
                if right_notes:
                    self.progress_message = f"Processing RIGHT hand ({len(right_notes)} notes)..."
                    self.progress_percent = 60
                    
                    print(f"\n🤚 Processing RIGHT HAND ({len(right_notes)} notes)...")
                    print(f"   Hand size: {hand_size}")
                    print(f"   Search depth: {depth}")
                    print("   This may take a moment - calculating optimal fingering...")
                    right_noteseq = scorereader.reader(right_score, beam=0)
                    right_hand = Hand(right_noteseq, side="right", size=hand_size)
                    right_hand.depth = depth  # Set search depth
                    right_hand.verbose = False  # Suppress verbose output
                    right_hand.generate()
                    print("   ✓ Right hand processing complete!")
                    
                    self.progress_percent = 90
                    
                    # Apply fingering to our notes
                    right_assigned = 0
                    for i, (orig_note, _) in enumerate(right_notes):
                        if i < len(right_hand.noteseq):
                            finger = right_hand.noteseq[i].fingering
                            if finger and 1 <= finger <= 5:
                                note_key = (orig_note.midi, orig_note.time)
                                self.note_finger_assignments[note_key] = finger
                                orig_note.finger = finger
                                assigned_count += 1
                                right_assigned += 1
                    print(f"   Assigned {right_assigned} fingers")
                
                self.progress_percent = 100
                print("\n" + "=" * 50)
                print(f"✅ COMPLETE! Assigned fingers to {assigned_count} notes total")
                print("=" * 50)
                
                # Clear progress after a brief delay
                import time
                time.sleep(0.5)
                self.progress_message = None
                self.progress_percent = 0
                
            except Exception as e:
                print(f"\n❌ Error during auto-assignment: {e}")
                import traceback
                traceback.print_exc()
                self.progress_message = f"Error: {str(e)}"
                self.progress_percent = 0
                import time
                time.sleep(2)
                self.progress_message = None
        
        # Start the background thread
        import threading
        thread = threading.Thread(target=assign_fingers_task, daemon=True)
        thread.start()
        
        self.menu_open = None
    
    def auto_assign_fingers_deep_learning(self):
        """Automatically assign fingers using deep learning models."""
        
        # Define the background task
        def assign_fingers_task():
            try:
                import sys
                import os
                import torch
                import numpy as np
                
                # Add the piano_fingering library to the path
                lib_path = os.path.join(os.path.dirname(__file__), 'lib', 'piano_fingering')
                if lib_path not in sys.path:
                    sys.path.insert(0, lib_path)
                
                from nns import seq2seq_model, common
                
                print("=" * 50)
                print("AUTOMATIC FINGER ASSIGNMENT (Deep Learning)")
                print("=" * 50)
                
                self.progress_message = "Loading models..."
                self.progress_percent = 5
                
                device = 'cuda:0' if torch.cuda.is_available() else 'cpu'
                print(f"Using device: {device}")
                
                # Create model architecture (ArLSTM)
                model = seq2seq_model.seq2seq(
                    embedding=common.only_pitch(),
                    encoder=seq2seq_model.lstm_encoder(input=1, dropout=0),
                    decoder=seq2seq_model.AR_decoder(64)
                )
                
                # Load pre-trained models directly
                models_dir = os.path.join(lib_path, 'models')
                
                # Load left hand model
                checkpoint_lh = torch.load(os.path.join(models_dir, 'left_ArLSTM.pth'), map_location=device, weights_only=False)
                model.load_state_dict(checkpoint_lh['model_state_dict'])
                model_lh = model
                model_lh.eval()
                
                # Create a new model instance for right hand
                model_rh = seq2seq_model.seq2seq(
                    embedding=common.only_pitch(),
                    encoder=seq2seq_model.lstm_encoder(input=1, dropout=0),
                    decoder=seq2seq_model.AR_decoder(64)
                )
                checkpoint_rh = torch.load(os.path.join(models_dir, 'right_ArLSTM.pth'), map_location=device, weights_only=False)
                model_rh.load_state_dict(checkpoint_rh['model_state_dict'])
                model_rh.eval()
                
                model_lh.to(device)
                model_rh.to(device)
                
                print("✓ Models loaded successfully")
                
                self.progress_message = "Processing notes..."
                self.progress_percent = 20
                
                # Separate notes by hand
                left_notes = []
                right_notes = []
                
                for note in sorted(self.notes, key=lambda n: n.time):
                    hand = self.get_note_hand(note)
                    if hand == 'left':
                        left_notes.append(note)
                    else:
                        right_notes.append(note)
                
                print(f"Left hand: {len(left_notes)} notes")
                print(f"Right hand: {len(right_notes)} notes")
                
                assigned_count = 0
                
                # Process left hand
                if left_notes:
                    self.progress_message = f"Processing LEFT hand ({len(left_notes)} notes)..."
                    self.progress_percent = 30
                    
                    print(f"\n🤚 Processing LEFT HAND ({len(left_notes)} notes)...")
                    
                    # Prepare data (normalize to 0-1)
                    notes_tensor = torch.tensor([[n.midi / 127.0] for n in left_notes], dtype=torch.float32).unsqueeze(0).to(device)
                    onsets_tensor = torch.tensor([[n.time] for n in left_notes], dtype=torch.float32).unsqueeze(0).to(device)
                    durations_tensor = torch.tensor([[n.duration] for n in left_notes], dtype=torch.float32).unsqueeze(0).to(device)
                    lengths = torch.tensor([len(left_notes)], dtype=torch.long).to(device)
                    edge_list = None  # For LSTM model, we don't need edge list
                    
                    # Run inference
                    with torch.no_grad():
                        fingers_pred = model_lh.decode_with_beam(
                            notes=notes_tensor,
                            onsets=onsets_tensor,
                            durations=durations_tensor,
                            x_lengths=lengths,
                            edge_list=edge_list,
                            beam_k=1
                        )
                    
                    print(f"   Raw model output (first 10): {fingers_pred[0][:10]}")
                    
                    # Apply fingering
                    # NOTE: Left hand model is trained with reversed fingers (see loader.py reverse_hand())
                    # So we need to flip: 1->5, 2->4, 3->3, 4->2, 5->1
                    for i, note in enumerate(left_notes):
                        if i < len(fingers_pred[0]):
                            finger_pred = fingers_pred[0][i] + 1  # Model outputs 0-4, we need 1-5
                            finger = 6 - finger_pred  # Flip for left hand: 1->5, 2->4, 3->3, 4->2, 5->1
                            note_name = midi_to_note_name(note.midi)
                            if i < 5:  # Debug first 5 notes
                                print(f"   Note {i}: {note_name} -> model output: {fingers_pred[0][i]}, pred: {finger_pred}, flipped finger: {finger}")
                            if 1 <= finger <= 5:
                                note_key = (note.midi, note.time)
                                self.note_finger_assignments[note_key] = finger
                                note.finger = finger
                                assigned_count += 1
                    
                    print(f"   Assigned {assigned_count} fingers")
                
                # Process right hand
                if right_notes:
                    self.progress_message = f"Processing RIGHT hand ({len(right_notes)} notes)..."
                    self.progress_percent = 60
                    
                    print(f"\n🤚 Processing RIGHT HAND ({len(right_notes)} notes)...")
                    
                    # Prepare data
                    notes_tensor = torch.tensor([[n.midi / 127.0] for n in right_notes], dtype=torch.float32).unsqueeze(0).to(device)
                    onsets_tensor = torch.tensor([[n.time] for n in right_notes], dtype=torch.float32).unsqueeze(0).to(device)
                    durations_tensor = torch.tensor([[n.duration] for n in right_notes], dtype=torch.float32).unsqueeze(0).to(device)
                    lengths = torch.tensor([len(right_notes)], dtype=torch.long).to(device)
                    edge_list = None
                    
                    # Run inference
                    with torch.no_grad():
                        fingers_pred = model_rh.decode_with_beam(
                            notes=notes_tensor,
                            onsets=onsets_tensor,
                            durations=durations_tensor,
                            x_lengths=lengths,
                            edge_list=edge_list,
                            beam_k=1
                        )
                    
                    print(f"   Raw model output (first 10): {fingers_pred[0][:10]}")
                    
                    # Apply fingering
                    right_assigned = 0
                    for i, note in enumerate(right_notes):
                        if i < len(fingers_pred[0]):
                            finger = fingers_pred[0][i] + 1  # Model outputs 0-4, we need 1-5
                            note_name = midi_to_note_name(note.midi)
                            if i < 5:  # Debug first 5 notes
                                print(f"   Note {i}: {note_name} -> model output: {fingers_pred[0][i]}, finger: {finger}")
                            if 1 <= finger <= 5:
                                note_key = (note.midi, note.time)
                                self.note_finger_assignments[note_key] = finger
                                note.finger = finger
                                assigned_count += 1
                                right_assigned += 1
                    
                    print(f"   Assigned {right_assigned} fingers")
                
                self.progress_percent = 100
                print(f"\n✓ Finger assignment complete! Assigned {assigned_count} fingers total")
                print("=" * 50)
                
            except ImportError as e:
                print(f"❌ Missing dependency: {e}")
                print("Install PyTorch with: pip install torch")
                self.progress_message = "Error: Missing dependencies"
            except Exception as e:
                print(f"❌ Error during auto-assignment: {e}")
                import traceback
                traceback.print_exc()
                self.progress_message = f"Error: {str(e)}"
            finally:
                # Clear progress after a delay
                import time
                time.sleep(2)
                self.progress_message = None
        
        # Start the background thread
        import threading
        thread = threading.Thread(target=assign_fingers_task, daemon=True)
        thread.start()
        
        self.menu_open = None
    
    def _sound_generation_worker(self):
        """Background worker thread that generates sounds without blocking the main thread."""
        while True:
            try:
                # Get sound generation request from queue
                cache_key, freq, duration, velocity, midi_note, note_id, should_play = self.sound_queue.get()
                
                # Generate sound
                sound = generate_sine_wave(
                    freq, 
                    duration=duration, 
                    volume=0.2, 
                    velocity=velocity,
                    midi_note=midi_note
                )
                
                # Cache the sound
                self.sound_cache[cache_key] = sound
                
                # Only play if requested (for preloading, we don't play)
                if should_play:
                    sound.play()
                
                # Remove from pending
                if note_id in self.pending_sounds:
                    del self.pending_sounds[note_id]
                
                self.sound_queue.task_done()
            except Exception as e:
                print(f"Error in sound generation thread: {e}")
    
    def _preload_note_sound(self, note):
        """Preload sound for a note that's visible on screen."""
        duration_bucket = min(3.0, round(note.duration * 10) / 10)
        velocity_bucket = (note.velocity // 16) * 16
        cache_key = (note.midi, duration_bucket, velocity_bucket)
        note_id = id(note)
        
        # Only queue if not already cached or pending
        if cache_key not in self.sound_cache and note_id not in self.pending_sounds:
            self.pending_sounds[note_id] = cache_key
            freq = midi_to_frequency(note.midi)
            actual_duration = min(3.0, duration_bucket)
            # Queue with should_play=False for preloading
            self.sound_queue.put((cache_key, freq, actual_duration, velocity_bucket, note.midi, note_id, False))
    
    def update_playback(self, dt):
        """Update playback state and trigger sounds."""
        if not self.playing:
            return
        
        if not self.notes:
            return  # No notes to play
        
        self.current_time += dt
        
        # Update divider position based on time
        self.update_divider_position()
        
        # Clear active notes
        self.active_notes.clear()
        
        # Check for notes that should be playing
        for note in self.notes:
            # Note is currently active
            if note.time <= self.current_time < note.time + note.duration:
                self.active_notes.add(note.midi)
            
            # Trigger sound for notes that just started
            if not note.played and note.time <= self.current_time < note.time + 0.05:
                note.played = True
                
                # Create cache key with bucketed duration and velocity for reuse
                # Duration buckets: 0.1s increments up to 2s, then 2s+
                # IMPORTANT: Cap duration at 3s to prevent lag from long note generation
                duration_bucket = min(3.0, round(note.duration * 10) / 10)
                # Velocity buckets: groups of 16 (8 buckets total)
                velocity_bucket = (note.velocity // 16) * 16
                
                cache_key = (note.midi, duration_bucket, velocity_bucket)
                note_id = id(note)
                
                # Check cache first
                if cache_key in self.sound_cache:
                    sound = self.sound_cache[cache_key]
                    sound.play()
                elif note_id not in self.pending_sounds:
                    # Queue sound generation in background thread with immediate play
                    self.pending_sounds[note_id] = cache_key
                    freq = midi_to_frequency(note.midi)
                    actual_duration = min(3.0, duration_bucket)
                    # Queue with should_play=True for immediate playback
                    self.sound_queue.put((cache_key, freq, actual_duration, velocity_bucket, note.midi, note_id, True))
        
        # Reset played status for notes we've passed (for seeking)
        for note in self.notes:
            if note.time > self.current_time:
                note.played = False
    
    def get_midi_at_y(self, y):
        """Get the MIDI note number at a given Y position."""
        adjusted_y = y - CONTENT_Y_OFFSET
        key_index = adjusted_y // self.key_height
        midi = self.max_midi - key_index
        return max(self.min_midi, min(self.max_midi, midi))
    
    def is_over_divider(self, mouse_pos):
        """Check if mouse is over the divider line."""
        divider_y = CONTENT_Y_OFFSET + (self.max_midi - self.divider_midi) * self.key_height
        return abs(mouse_pos[1] - divider_y) < 6  # 6 pixel tolerance
    
    def get_keyframe_at_pos(self, mouse_pos):
        """Get the keyframe index at the given mouse position."""
        if not self.editing_mode:
            return None
        
        for i, (kf_time, kf_midi) in enumerate(self.divider_keyframes):
            kf_y = CONTENT_Y_OFFSET + (self.max_midi - kf_midi) * self.key_height
            kf_x = TIMELINE_X + (kf_time - self.current_time) * self.scroll_speed
            
            # Check if mouse is over this keyframe (within 8 pixel radius)
            if abs(mouse_pos[0] - kf_x) < 8 and abs(mouse_pos[1] - kf_y) < 8:
                return i
        
        return None
    
    def get_note_at_pos(self, mouse_pos):
        """Get the note at the given mouse position."""
        if not hasattr(self, 'clickable_notes'):
            return None
        
        for note, rect in self.clickable_notes:
            if rect.collidepoint(mouse_pos):
                return (note, rect)
        return None
    
    def handle_events(self):
        """Handle pygame events."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:  # Left click
                    mouse_pos = event.pos
                    
                    # Check if clicking on File menu button
                    file_rect = pygame.Rect(10, 0, 50, MENU_HEIGHT)
                    if file_rect.collidepoint(mouse_pos):
                        self.menu_open = 'file' if self.menu_open != 'file' else None
                    # Check if clicking on Settings menu button
                    elif pygame.Rect(70, 0, 70, MENU_HEIGHT).collidepoint(mouse_pos):
                        self.menu_open = 'settings' if self.menu_open != 'settings' else None
                    elif hasattr(self, 'rewind_button') and self.rewind_button.collidepoint(mouse_pos):
                        # Rewind to beginning
                        self.current_time = -2
                        for note in self.notes:
                            note.played = False
                    elif hasattr(self, 'play_button') and self.play_button.collidepoint(mouse_pos):
                        # Toggle play/pause
                        self.playing = not self.playing
                    elif hasattr(self, 'stop_button') and self.stop_button.collidepoint(mouse_pos):
                        # Stop playback and rewind
                        self.playing = False
                        self.current_time = -2
                        for note in self.notes:
                            note.played = False
                    elif self.menu_open:
                        # Check if clicking on a dropdown item
                        if self.menu_open == 'file':
                            action = self.get_dropdown_item_at(mouse_pos)
                        elif self.menu_open == 'settings':
                            action = self.get_settings_item_at(mouse_pos)
                        else:
                            action = None
                        
                        if action:
                            action()
                        else:
                            self.menu_open = None
                    elif self.is_over_divider(mouse_pos) and self.editing_mode:
                        # Start dragging divider (only in editing mode)
                        self.dragging_divider = True
                    elif self.editing_mode:
                        # Check if clicking on a keyframe
                        kf_index = self.get_keyframe_at_pos(mouse_pos)
                        if kf_index is not None:
                            self.dragging_keyframe = kf_index
                        else:
                            # Check if clicking on a note
                            clicked_note = self.get_note_at_pos(mouse_pos)
                            if clicked_note:
                                self.selected_note = clicked_note
                            else:
                                self.selected_note = None
                    elif mouse_pos[0] < KEY_WIDTH and mouse_pos[1] > CONTENT_Y_OFFSET:
                        # Allow clicking on piano keys area if needed
                        pass
                    else:
                        # Check if clicking on a note
                        clicked_note = self.get_note_at_pos(mouse_pos)
                        if clicked_note:
                            self.selected_note = clicked_note
                        else:
                            self.selected_note = None
            
            elif event.type == pygame.MOUSEMOTION:
                mouse_pos = event.pos
                
                # Update hover state for divider
                self.hovering_divider = self.is_over_divider(mouse_pos)
                
                # Update hover state for keyframes
                self.hovering_keyframe = self.get_keyframe_at_pos(mouse_pos)
                
                # Update cursor
                if self.hovering_divider or self.dragging_divider or self.hovering_keyframe is not None or self.dragging_keyframe is not None:
                    pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND)
                else:
                    pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_ARROW)
                
                # Drag divider
                if self.dragging_divider:
                    new_midi = self.get_midi_at_y(mouse_pos[1])
                    self.divider_midi = new_midi
                
                # Drag keyframe
                if self.dragging_keyframe is not None:
                    new_midi = self.get_midi_at_y(mouse_pos[1])
                    # Keep the time, just update the MIDI position
                    old_time, _ = self.divider_keyframes[self.dragging_keyframe]
                    self.divider_keyframes[self.dragging_keyframe] = (old_time, new_midi)
                    # Also update the current divider position
                    self.divider_midi = new_midi
            
            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1:
                    self.dragging_divider = False
                    self.dragging_keyframe = None
            
            elif event.type == pygame.KEYDOWN:
                # Handle hand assignment for selected note
                if self.selected_note:
                    note = self.selected_note[0]
                    note_key = (note.midi, note.time)
                    
                    if event.key == pygame.K_l:
                        # Assign to left hand
                        self.note_hand_overrides[note_key] = 'left'
                        note.hand = 'left'
                        self.selected_note = None
                        continue
                    elif event.key == pygame.K_r:
                        # Assign to right hand
                        self.note_hand_overrides[note_key] = 'right'
                        note.hand = 'right'
                        self.selected_note = None
                        continue
                    elif event.key == pygame.K_c:
                        # Clear override (use divider)
                        if note_key in self.note_hand_overrides:
                            del self.note_hand_overrides[note_key]
                        note.hand = None
                        self.selected_note = None
                        continue
                    elif event.key in [pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5,
                                       pygame.K_KP1, pygame.K_KP2, pygame.K_KP3, pygame.K_KP4, pygame.K_KP5]:
                        # Assign finger (1-5) - support both regular and numpad keys
                        # Map numpad keys to their number values
                        numpad_map = {
                            pygame.K_KP1: 1, pygame.K_KP2: 2, pygame.K_KP3: 3,
                            pygame.K_KP4: 4, pygame.K_KP5: 5
                        }
                        if event.key in numpad_map:
                            finger = numpad_map[event.key]
                        else:
                            finger = event.key - pygame.K_0  # Regular number key
                        self.note_finger_assignments[note_key] = finger
                        note.finger = finger  # Also update the note object
                        print(f"Assigned finger {finger} to note {midi_to_note_name(note.midi)} at {note.time:.2f}s")
                        continue
                    elif event.key in [pygame.K_0, pygame.K_KP0]:
                        # Clear finger assignment - support both regular 0 and numpad 0
                        if note_key in self.note_finger_assignments:
                            del self.note_finger_assignments[note_key]
                        note.finger = None  # Also clear from note object
                        print(f"Cleared finger assignment for note {midi_to_note_name(note.midi)} at {note.time:.2f}s")
                        continue
                    elif event.key == pygame.K_ESCAPE:
                        self.selected_note = None
                        continue
                
                if event.key == pygame.K_ESCAPE:
                    if self.menu_open:
                        self.menu_open = None
                    else:
                        return False
                elif event.key == pygame.K_SPACE:
                    self.playing = not self.playing
                elif event.key == pygame.K_LEFT:
                    self.current_time = max(-2, self.current_time - 2)
                    # Reset played status
                    for note in self.notes:
                        if note.time > self.current_time:
                            note.played = False
                elif event.key == pygame.K_RIGHT:
                    self.current_time += 2
                elif event.key == pygame.K_UP:
                    self.scroll_speed = min(500, self.scroll_speed + 25)
                elif event.key == pygame.K_DOWN:
                    self.scroll_speed = max(50, self.scroll_speed - 25)
                elif event.key == pygame.K_r:
                    self.current_time = -2
                    for note in self.notes:
                        note.played = False
                elif event.key == pygame.K_e:
                    # Toggle editing mode for divider keyframes
                    self.editing_mode = not self.editing_mode
                    print(f"Editing mode: {'ON' if self.editing_mode else 'OFF'}")
                elif event.key == pygame.K_k and self.editing_mode:
                    # Add keyframe at current time and divider position
                    self.add_divider_keyframe(self.current_time, self.divider_midi)
                    print(f"Added keyframe at time {self.current_time:.2f}s, MIDI {self.divider_midi}")
                elif event.key == pygame.K_DELETE and self.editing_mode:
                    # Delete keyframe near current time
                    to_delete = None
                    for i, (kf_time, kf_midi) in enumerate(self.divider_keyframes):
                        if abs(kf_time - self.current_time) < 0.5:
                            to_delete = i
                            break
                    
                    if to_delete is not None and len(self.divider_keyframes) > 1:
                        kf_time, _ = self.divider_keyframes[to_delete]
                        del self.divider_keyframes[to_delete]
                        print(f"Deleted keyframe at time {kf_time:.2f}s")
        return True
    
    def run(self):
        """Main loop."""
        running = True
        
        while running:
            dt = self.clock.tick(FPS) / 1000.0
            
            running = self.handle_events()
            
            self.update_playback(dt)
            
            # Draw everything
            self.screen.fill(BLACK)
            self.clickable_notes = []  # Reset for this frame
            self.draw_grid()
            self.draw_notes()
            self.draw_piano_keys()
            self.draw_timeline()
            self.draw_time_markers()
            self.draw_info()
            self.draw_legend()
            self.draw_menu_bar()
            self.draw_progress_overlay()  # Draw progress overlay last (on top)
            
            pygame.display.flip()
            
            # Check if playback is complete
            if self.notes and self.current_time > self.notes[-1].time + self.notes[-1].duration + 2:
                # Loop back to start
                self.current_time = -2
                for note in self.notes:
                    note.played = False
        
        pygame.quit()


def main():
    """Main entry point."""
    json_path = None
    
    if len(sys.argv) > 1:
        json_path = sys.argv[1]
    else:
        # Try to find a default file in the same directory
        script_dir = Path(__file__).parent
        json_files = list(script_dir.glob("*.json"))
        if json_files:
            json_path = str(json_files[0])
            print(f"Using: {json_path}")
    
    # Start visualizer (will handle missing file gracefully)
    visualizer = PianoVisualizer(json_path)
    visualizer.run()


if __name__ == "__main__":
    main()
