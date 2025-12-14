"""
MusicXML file loader module.

Handles loading and parsing MusicXML files into music21 Score objects.
"""

import traceback


def load_musicxml(file_path):
    """
    Load a MusicXML file and parse it into a music21 Score.
    
    Args:
        file_path (str): Path to the MusicXML file (.xml, .musicxml, .mxl)
        
    Returns:
        music21.stream.Score: The parsed music21 Score object, or None if error
    """
    print("Format: MusicXML → Loading directly...")
    try:
        from music21 import converter
        score = converter.parse(file_path)
        return score
    except ImportError:
        print("⚠️ music21 library not available. Install with: pip install music21")
        return None
    except Exception as e:
        print(f"⚠️ Error loading MusicXML: {e}")
        traceback.print_exc()
        return None
