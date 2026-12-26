"""
Draw the detected notes and fingers on top of the video, to check the detection.

Usage:
    python overlay_notes.py data/videoplayback.mp4
    python overlay_notes.py input.mp4 notes.csv -o check.mp4 --start 17 --end 30 --speed 0.5

The notes file is the JSON or CSV file from video_to_notes.py. By default it is
<video name>_notes.json next to the video.

What the picture shows:
    Outlines on the falling bars   where each note in the file should be, with its finger
    Coloured keys                  the notes that are playing (blue: left, pink: right)
    Skeletons and small numbers    the hands and fingertips found in this frame
    Line from fingertip to key     the finger chosen for a playing note
    Yellow                         an inferred finger or a confidence below 0.6

A bar without an outline is a missed note. An outline without a bar is a false note.
"""

import argparse
import sys
import time
from pathlib import Path

from src.note_writer import note_name
from src.video_fingers import track_hands
from src.video_overlay import Painter, calibrate, is_doubtful, load_notes, render


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("notes", type=Path, nargs="?", help="JSON or CSV file with the notes")
    parser.add_argument("-o", "--output", type=Path,
                        help="video to write (default: <video name>_overlay.mp4)")
    parser.add_argument("--start", type=float, default=0, help="first second to draw")
    parser.add_argument("--end", type=float, help="last second to draw")
    parser.add_argument("--speed", type=float, default=1, help="playback speed, e.g. 0.5")
    parser.add_argument("--width", type=int, default=1708, help="width of the output video")
    parser.add_argument("--no-hands", action="store_true", help="skip hand tracking (faster)")
    parser.add_argument("--lowest-black", type=int, metavar="MIDI",
                        help="same value as used for video_to_notes.py")
    args = parser.parse_args()
    notes_path = args.notes or args.video.with_name(args.video.stem + "_notes.json")
    output = args.output or args.video.with_name(args.video.stem + "_overlay.mp4")
    if output.resolve() == args.video.resolve():
        parser.error("the output would replace the input video")
    if args.speed <= 0 or args.width < 320:
        parser.error("--speed must be above 0 and --width at least 320")

    began = time.time()
    try:
        notes = load_notes(notes_path)
        print(f"{len(notes)} notes from {notes_path}")
        print("Measuring keyboard and bars...")
        keyboard, info, speed, landing = calibrate(args.video, args.lowest_black)
        first = max(0, int(args.start * info.fps))
        last = info.frames if args.end is None else min(info.frames, int(args.end * info.fps))
        if first >= last:
            raise ValueError(f"Nothing to draw. The video lasts {info.frames / info.fps:.1f} s.")
        tracks = None
        if not args.no_hands:
            print(f"Finding hands in {last - first} frames...")
            tracks = track_hands(info, keyboard, range(first, last), workers=8)
        print("Drawing...")
        zoom = args.width / info.width
        size = args.width // 2 * 2, int(round(info.height * zoom / 2)) * 2
        painter = Painter(notes, keyboard, info.fps, speed, landing, zoom)
        render(info, painter, tracks, output, first, last, args.speed, size)
    except (ValueError, KeyError, OSError) as error:
        sys.exit(f"Error: {error}")
    print(f"Saved {output} ({time.time() - began:.0f} s)")

    doubtful = [n for n in notes if is_doubtful(n) and first <= n["start"] * info.fps < last]
    if doubtful:
        print(f"{len(doubtful)} notes to check (times in the original video):")
        for n in doubtful:
            print(f"  {n['start']:7.2f} s  {note_name(n['midi']):4} {n['hand']:5} "
                  f"finger {n['finger']}  {n['source']}, confidence {n['confidence']}")


if __name__ == "__main__":
    main()
