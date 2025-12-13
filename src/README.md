# Source Modules

This directory contains modular components for the Piano Visualizer application.

## Modules

### `format_converter.py`

Handles conversion between different music file formats:

- **MIDI → MusicXML**: Converts MIDI files to MusicXML using music21
- **Pianovision JSON → MusicXML**: Converts custom JSON format to MusicXML
- **MusicXML → Pianovision JSON**: Converts MusicXML back to JSON with metadata

#### Functions

```python
pianovision_json_to_musicxml(json_data)
```
Converts pianovision JSON format to music21 Score object.

```python
midi_to_musicxml(midi_path)
```
Converts MIDI file to music21 Score object.

```python
musicxml_to_pianovision_json(score, divider_keyframes=None, 
                             note_hand_overrides=None, 
                             note_finger_assignments=None)
```
Converts music21 Score to pianovision JSON format, preserving custom metadata.

## Usage

```python
from src.format_converter import (
    pianovision_json_to_musicxml,
    midi_to_musicxml,
    musicxml_to_pianovision_json
)

# Convert MIDI to MusicXML
score = midi_to_musicxml("song.mid")

# Convert JSON to MusicXML
with open("piece.json") as f:
    json_data = json.load(f)
score = pianovision_json_to_musicxml(json_data)

# Convert MusicXML back to JSON
json_data = musicxml_to_pianovision_json(score)
```

## Dependencies

- **music21**: Music notation library for MusicXML support
  ```bash
  pip install music21
  ```
