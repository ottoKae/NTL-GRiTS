"""Query one center-selected rectangle including water within the verified A2 window."""

import argparse
from pathlib import Path

from nltgrits.window_series import query

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--bbox",
        type=float,
        nargs=4,
        metavar=tuple("WEST SOUTH EAST NORTH".split()),
        required=True,
    )
    args = parser.parse_args()
    report = query(args.window, args.output, bbox=args.bbox)
    print(report["pixels"], "pixels", args.output / "run.json")
