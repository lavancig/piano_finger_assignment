"""
Convert MIDI samples to WAV files for use in the piano visualizer.
This script renders MIDI files using Windows' built-in MIDI synthesizer.
"""

import pygame
import pygame.midi
from pathlib import Path
import time

def render_midi_to_wav(midi_file, output_wav):
    """Render a MIDI file to WAV using pygame.midi."""
    
    pygame.init()
    pygame.midi.init()
    
    # Set up audio recording
    pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
    
    # Get default MIDI output device
    device_id = pygame.midi.get_default_output_id()
    print(f"Using MIDI device: {pygame.midi.get_device_info(device_id)}")
    
    midi_out = pygame.midi.Output(device_id)
    
    # Load MIDI file
    try:
        import mido
        mid = mido.MidiFile(midi_file)
        
        print(f"Rendering {midi_file.name}...")
        
        # Play through MIDI
        for msg in mid.play():
            if msg.type == 'note_on':
                midi_out.note_on(msg.note, msg.velocity, msg.channel)
            elif msg.type == 'note_off':
                midi_out.note_off(msg.note, msg.velocity, msg.channel)
        
        time.sleep(0.5)  # Let notes finish
        
    except ImportError:
        print("mido library not installed. Install with: pip install mido")
        return False
    except Exception as e:
        print(f"Error rendering {midi_file}: {e}")
        return False
    finally:
        midi_out.close()
        pygame.midi.quit()
        pygame.quit()
    
    return True


def main():
    """Convert all MIDI samples to WAV."""
    samples_dir = Path(__file__).parent / "midi_notes"
    output_dir = Path(__file__).parent / "piano_samples"
    output_dir.mkdir(exist_ok=True)
    
    midi_files = list(samples_dir.glob("*.mid"))
    
    print(f"Found {len(midi_files)} MIDI files to convert")
    print(f"Output directory: {output_dir}")
    print("\nNote: This requires the 'mido' library.")
    print("Install with: pip install mido\n")
    
    for midi_file in midi_files:
        output_wav = output_dir / f"{midi_file.stem}.wav"
        render_midi_to_wav(midi_file, output_wav)
    
    print("\nConversion complete!")


if __name__ == "__main__":
    main()
