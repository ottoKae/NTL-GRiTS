"""Query one native pixel within the verified A2 window."""

import argparse
from pathlib import Path

from nltgrits.window_series import query

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--point", type=float, nargs=2, metavar=tuple("LON LAT".split()), required=True
    )
    args = parser.parse_args()
    report = query(args.window, args.output, point=args.point)
    print(report["pixels"], "pixels", args.output / "run.json")
