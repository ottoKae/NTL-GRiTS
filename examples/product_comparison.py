"""Recompute A2, A3 and A4 comparisons from the local NYC outputs."""

import argparse
from pathlib import Path

from nltgrits.reanalysis import replay

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--window", type=Path, required=True)
    args = parser.parse_args()
    replay(args.report, args.output, args.window)
    print(args.output)
