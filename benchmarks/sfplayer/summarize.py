"""Report typical trial statistics, keeping the worst maximum and all misses."""
import csv
import sys
from pathlib import Path
from statistics import median

root = Path(sys.argv[1])


def read(name):
    with (root / name).open() as f:
        return list(csv.DictReader(f))


def key(row):
    return row["build"], int(row["ch"]), int(row["block"]), int(row["players"])


allocation = {key(r): int(r["calls"]) / int(r["n"]) for r in read("count.csv")}
print("# Primary results\n")
print("Times in µs. Median across three trial estimates per percentile, worst observed max,")
print("total misses per 30,000 callbacks. Headroom at typical trial P99.9.")
print("Calls include wrap requests from the separate 2,048-block probe.\n")
for filename, builds in [("primary.csv", "ABCD"), ("paired.csv", "DE")]:
    rows = read(filename)
    print("## Initial comparison\n" if builds == "ABCD" else "## Candidate comparison\n")
    for split in (False, True):
        print("### Concurrent stereo files\n" if split else "### Single file\n")
        print("| Build | Channels | Buffer | Sample rate | Median | P99 | P99.9 | Max | Allocations/callback | Deadline misses | Headroom |")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for channels in (50, 64):
            for block in (64, 128, 256):
                for build in builds:
                    case = build, channels, block, channels // 2 if split else 1
                    trials = [r for r in rows if key(r) == case]
                    assert sorted(int(r["trial"]) for r in trials) == [1, 2, 3]
                    assert all(r["n"] == "10000" and r["hz"] == "48000" for r in trials)
                    med, p99, p999, head = [
                        median(float(r[k]) for r in trials)
                        for k in ("median_us", "p99_us", "p999_us", "p999_headroom_pct")
                    ]
                    maximum = max(float(r["max_us"]) for r in trials)
                    misses = sum(int(r["misses"]) for r in trials)
                    print(f"| {build} | {channels} | {block} | 48000 | {med:.2f} | {p99:.2f} | "
                          f"{p999:.2f} | {maximum:.2f} | {allocation[case]:.3f} | {misses} | {head:.1f}% |")
        print()
