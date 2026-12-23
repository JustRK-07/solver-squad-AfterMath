"""Run both evaluations and save results.json: python -m evaluation.run

Seeds 0 and up are the reported worlds. Tuning only ever used seeds from 1000.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

from evaluation import matching, simulate

RESULTS = Path(__file__).parent / "results.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worlds", type=int, default=32)
    parser.add_argument("--processes", type=int, default=4)
    args = parser.parse_args()
    with Pool(args.processes) as pool:
        worlds = pool.map(simulate.play_all, range(args.worlds), chunksize=1)
    results = {
        "simulation": simulate.summarise(worlds),
        "matching": matching.run(matching.real_outages()),
    }
    RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for row in results["simulation"]["policies"].values():
        print(f"{row['attempts']:.2f} attempts  {row['first_try']:.0%} first try  {row['label']}")
    for split in ("dev", "test"):
        print(split, results["matching"][split])


if __name__ == "__main__":
    main()
