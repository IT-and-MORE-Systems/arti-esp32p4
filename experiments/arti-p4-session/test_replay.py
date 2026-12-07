"""Mutation controls against a passing, saved per-boot row sequence."""
import argparse
import copy
import json
from pathlib import Path
from replay import verify_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.records.read_text().splitlines()]
    verify_rows(rows, "ordinary")
    cases = {
        "collateral cancellation": lambda r: r["siblings"].pop(),
        "old slot reused": lambda r: r.update(replacement=r["generation"]),
        "missing replacement": lambda r: r.update(active_after=5),
        "invented heartbeat gap": lambda r: r.update(max_gap=r["max_gap"]-1),
        "progress outside interval": lambda r: r.update(progress_time=r["set_exit"]+1),
        "hidden requester stall": lambda r: r.update(due=r["call"]),
        "false write overlap": lambda r: r.update(overlap=not r["overlap"]),
    }
    for name, mutate in cases.items():
        bad = copy.deepcopy(rows)
        mutate(next(r for r in bad if r["event"] == "trial" and r["before"] and r["call"]>r["due"]))
        try:
            verify_rows(bad, "ordinary")
        except (ValueError, AssertionError, RuntimeError):
            print("REJECTED", name)
        else:
            raise ValueError(f"false acceptance: {name}")


if __name__ == "__main__":
    main()
