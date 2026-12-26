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

### `video_notes.py`, `video_fingers.py`, `note_writer.py`

Read notes, timing and fingering from a falling-notes piano video. Run them with:

```bash
python video_to_notes.py data/videoplayback.mp4
```

This writes `videoplayback_notes.json` (opens in `piano_visualizer.py`) and
`videoplayback_notes.csv` next to the video.

- `video_notes.py` finds the keyboard and reads the falling bars.
- `video_fingers.py` finds the hands with MediaPipe and matches fingertips to keys.
  The hand model (8 MB) is downloaded to `models/` on first use.
- `note_writer.py` writes the output files.

Each note has a `fingerSource`. `video` means a fingertip was seen at the key.
`inferred` means the finger was chosen from the surrounding notes. Check notes with
a low `fingerConfidence` first.

The video must show a full, front-on keyboard with bars that fall at a constant
speed. Loudness is not read; every note gets the velocity 0.8.

### `video_overlay.py`

Draws the detected notes and fingers on top of the video, to check the detection:

```bash
python overlay_notes.py data/videoplayback.mp4
python overlay_notes.py data/videoplayback.mp4 --start 17 --end 30 --speed 0.5
```

This writes `videoplayback_overlay.mp4` and lists the notes with a doubtful finger.
Run `python overlay_notes.py --help` for the meaning of the colours and all options.

### `review.py`, `corrections.py`

Go through the doubtful fingers one by one and confirm or correct them:

```bash
python review_notes.py data/videoplayback.mp4
python review_notes.py data/videoplayback.mp4 --at 118.4
```

A window repeats each note in slow motion. Press 1 to 5 to set the finger, Enter to
accept the suggestion, or Space to skip. `--at` opens the notes at a given time, also
when they are not marked as doubtful.

Answers are kept in `videoplayback_corrections.csv`. `video_to_notes.py` uses them in
later runs and gives these notes the `fingerSource` `confirmed`. The hands found in the
video are kept in `videoplayback_hands.npz`, so the next review starts faster. That file
can be deleted.

### `pianoplayer_fingering.py`

Gives finger suggestions from the PianoPlayer library in `lib/finger_assignment`.
`piano_visualizer.py` uses it for the PianoPlayer method.

### Tests

```bash
python -m unittest discover -s test
```

Tests that need sample files in `data/` are skipped when those files are missing.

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
