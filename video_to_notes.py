"""
Read notes, timing and fingering from a falling-notes piano video.

Usage:
    python video_to_notes.py data/videoplayback.mp4
    python video_to_notes.py input.mp4 -o output.json

Writes a PianoVision JSON file (opens in piano_visualizer.py) and a CSV file with
the same notes.
"""

import argparse
import sys
from pathlib import Path

from src.note_writer import write_csv, write_pianovision_json
from src.video_fingers import assign_fingers, onset_frames, track_hands
from src.video_notes import extract_notes


def main():
    parser = argparse.ArgumentParser(description="Read notes and fingering from a piano video.")
    parser.add_argument("video", type=Path)
    parser.add_argument("-o", "--output", type=Path,
                        help="JSON file to write (default: <video name>_notes.json)")
    parser.add_argument("--no-fingers", action="store_true", help="read notes and timing only")
    parser.add_argument("--lowest-black", type=int, metavar="MIDI",
                        help="leftmost visible black key, for keyboards with fewer than 88 keys")
    args = parser.parse_args()
    output = args.output or args.video.with_name(args.video.stem + "_notes.json")
    if output.suffix.lower() != ".json":
        parser.error("the output file must end in .json")

    try:
        print("Reading notes...")
        notes, keyboard, info = extract_notes(args.video, args.lowest_black)
        print(f"  {len(notes)} notes")
        if not notes:
            raise ValueError("No notes found.")
        if not args.no_fingers:
            print("Reading fingers...")
            tracks = track_hands(info, keyboard, onset_frames(notes, info.fps))
            if assign_fingers(notes, tracks, keyboard, info.fps):
                seen = sum(n["fingerSource"] == "video" for n in notes)
                print(f"  {seen} fingers seen in the video, {len(notes) - seen} inferred")
            else:
                print("  No hands found. Notes are saved without fingers; "
                      "piano_visualizer.py can assign them.")
    except (ValueError, OSError) as error:
        sys.exit(f"Error: {error}")

    write_pianovision_json(notes, output, args.video.stem)
    write_csv(notes, output.with_suffix(".csv"))
    print(f"Saved {output} and {output.with_suffix('.csv')}")


if __name__ == "__main__":
    main()
