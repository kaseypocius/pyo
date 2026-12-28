"""Optional manual playback study. Select an in-place build with PYTHONPATH."""
import argparse
import csv
import ctypes
import gc
import itertools
import random
import resource
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np


def fixture(path, channels, rate, frames, offset=0):
    if not path.exists():
        phase = np.arange(frames)[:, None] * (197 + 7 * (offset + np.arange(channels)))
        data = (8192 * np.sin(2 * np.pi / rate * phase)).astype("<i2")
        with wave.open(str(path), "wb") as f:
            f.setparams((channels, 2, rate, frames, "NONE", ""))
            f.writeframes(data.tobytes())
    return str(path)


def matrix(group):
    primary = list(itertools.product((50, 64), (48000,), (64, 128, 256), (False, True)))
    if group == "primary":
        return [(*case, "forward") for case in primary]
    if group == "mono":
        return [(2, rate, block, True, "dual_mono") for rate in (44100, 48000, 96000)
                for block in (32, 64, 128, 256, 512, 1024)]
    if group == "music":
        return [(*case, mode) for case in primary if case[2] == 128
                for mode in ("reverse", "fraction", "vary", "short", "restart", "replace", "once")]
    return [(*case, "forward") for case in itertools.product(
        (1, 2, 8, 16, 32, 50, 64), (44100, 48000, 96000),
        (32, 64, 128, 256, 512, 1024), (False, True))
        if case not in primary and not (case[0] == 1 and case[3])]


def measure(pyo, root, case, n, probe):
    channels, rate, block, split, mode = case
    width = min(2, channels) if split else channels
    if mode == "dual_mono":
        width = 1
    frames = {"short": block // 2, "once": block * 15 + 1}.get(mode, 32768)

    def paths(shift):
        return [fixture(root / f"{width}-{rate}-{frames}-{i}.wav", width, rate, frames, i)
                for i in range(shift, channels + shift, width)]

    files = paths(0)
    other = paths(100) if mode == "replace" else None
    server = pyo.Server(sr=rate, buffersize=block, nchnls=channels, audio="manual").boot()
    speed = {"reverse": -1, "fraction": 0.75}.get(mode, 1)
    players = [pyo.SfPlayer(f, loop=mode != "once", speed=speed).out(i * width)
               for i, f in enumerate(files)]
    server.start()
    process = server.process
    clock = time.perf_counter_ns
    start = clock()
    process()
    first_us = (clock() - start) / 1000
    for _ in range(127):
        process()
    active = sum(s.isPlaying() for s in server.getStreams())
    assert active >= channels + len(players) or mode == "once"
    row = dict(ch=channels, hz=rate, block=block, width=width, players=len(players),
               active=active, mode=mode, n=n)
    if probe:
        stats = (ctypes.c_size_t * 2)()
        probe.count_blocks(ctypes.py_object(process), n, stats)
        row.update(calls=stats[0], bytes=stats[1])
    else:
        times = [0] * n
        cpu = time.process_time_ns()
        wall = clock()
        for i in range(n):
            if i % 16 == 0:
                for j, obj in enumerate(players):
                    if mode == "vary":
                        obj.speed = (1.25, -0.5, 0.75, 1)[i // 16 % 4]
                    elif mode in ("restart", "once"):
                        obj.stop()
                        obj.out(j * width)
                    elif mode == "replace":
                        obj.setPath((files if i % 32 else other)[j])
            t = clock()
            process()
            times[i] = clock() - t
        wall = clock() - wall
        cpu = time.process_time_ns() - cpu
        us = np.array(times) / 1000
        deadline = block * 1e6 / rate
        median, p95, p99, p999 = np.percentile(us, [50, 95, 99, 99.9])
        row.update(first_us=first_us, wall_ms=wall / 1e6, cpu_pct=100 * cpu / wall,
                   peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss /
                   (1024 if sys.platform == "darwin" else 1),
                   mean_us=us.mean(), sd_us=us.std(), median_us=median, p95_us=p95,
                   p99_us=p99, p999_us=p999, max_us=us.max(), deadline_us=deadline,
                   misses=int(sum(us > deadline)), median_pct=100 * median / deadline,
                   p999_headroom_pct=100 - 100 * p999 / deadline)
    server.stop()
    server.shutdown()
    return {k: round(float(v), 4) if isinstance(v, float) else v for k, v in row.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build")
    parser.add_argument("csv")
    parser.add_argument("--trial", type=int, default=1)
    parser.add_argument("--blocks", type=int, default=10000)
    parser.add_argument("--group", choices=["primary", "music", "extended", "mono"], default="primary")
    parser.add_argument("--double", action="store_true")
    parser.add_argument("--probe")
    args = parser.parse_args()
    if args.double:
        import pyo64 as pyo
    else:
        import pyo
    assert pyo.getPrecision() == (64 if args.double else 32)
    probe = ctypes.PyDLL(args.probe) if args.probe else None
    if probe and args.group == "music":
        parser.error("probe runs require continuous forward playback")
    cases = matrix(args.group)
    random.Random(args.trial).shuffle(cases)
    with tempfile.TemporaryDirectory() as tmp, open(args.csv, "a", newline="") as f:
        for case in cases:
            gc.collect()
            row = dict(build=args.build, bits=pyo.getPrecision(), trial=args.trial,
                       **measure(pyo, Path(tmp), case, args.blocks, probe))
            writer = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
            if not f.tell():
                writer.writeheader()
            writer.writerow(row)
            f.flush()


if __name__ == "__main__":
    main()
