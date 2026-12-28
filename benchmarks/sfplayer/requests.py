"""Isolated normal forward float32 requests, batched to amortize Python timing."""
import csv
import ctypes
import sys
import time

import numpy as np

from bench import matrix

requests = ctypes.PyDLL(sys.argv[1]).requests
requests.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_size_t]
requests.restype = None
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(["trial", "ch", "block", "players", "batches", "n_per_batch",
                 "median_us_per_block", "p95_us_per_block"])
for trial in range(1, 4):
    for ch, rate, block, split, mode in matrix("primary"):
        players = ch // 2 if split else 1
        items = (block + 64) * (ch // players)
        requests(256, players, items)
        times = []
        for _ in range(128):
            start = time.perf_counter_ns()
            requests(64, players, items)
            times.append((time.perf_counter_ns() - start) / 64000)
        writer.writerow([trial, ch, block, players, 128, 64,
                         *np.round(np.percentile(times, [50, 95]), 4)])
