"""
Check doubtful fingers one by one.

Usage:
    python review_notes.py data/videoplayback.mp4
    python review_notes.py data/videoplayback.mp4 --at 118.4

A window repeats the moment of each doubtful note in slow motion. The left view shows
the plain picture with arrows at the key. The right view shows what the program saw.

Keys:
    1-5         set the finger (1 is the thumb)
    Enter       accept the suggested finger
    Space       skip this note
    Backspace   go back to the previous note
    0           remove your answer
    P           pause;  , and .  move one frame;  - and +  change the speed
    Q or Esc    stop; your answers are kept

Each answer is saved at once in <video name>_corrections.csv. The notes files (JSON and
CSV) are updated when you stop. video_to_notes.py uses the corrections in later runs.
"""

import argparse
import sys
from pathlib import Path

import cv2

from src.review import start_review

WINDOW = "Review fingers"


def show(review):
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    height, width = review.picture().shape[:2]
    cv2.resizeWindow(WINDOW, width, height)
    try:
        while not review.done:
            cv2.imshow(WINDOW, review.picture())
            key = cv2.waitKey(review.delay)
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break  # the window was closed
            if key >= 0:
                review.press(key & 0xFF)
            else:
                review.next_frame()
    finally:
        cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("notes", type=Path, nargs="?",
                        help="JSON file with the notes (default: <video name>_notes.json)")
    parser.add_argument("--at", type=float, nargs="+", default=[], metavar="SECONDS",
                        help="review the notes that play at these times, doubtful or not")
    parser.add_argument("--lowest-black", type=int, metavar="MIDI",
                        help="same value as used for video_to_notes.py")
    args = parser.parse_args()
    notes_path = args.notes or args.video.with_name(args.video.stem + "_notes.json")
    if notes_path.suffix.lower() != ".json":
        parser.error("the notes file must be the .json file")
    try:
        review = start_review(args.video, notes_path, args.at, args.lowest_black)
        if review is None:
            print("There are no doubtful notes left. Use --at to check a specific moment.")
            return
        print(f"{len(review.indexes)} notes to review")
        try:
            show(review)
        finally:
            review.file.save()
    except (ValueError, KeyError, OSError) as error:
        sys.exit(f"Error: {error}")
    print(f"{len(review.answered)} answers saved in {review.corrections_file}")
    print(f"Updated {notes_path} and {notes_path.with_suffix('.csv')}")


if __name__ == "__main__":
    main()
