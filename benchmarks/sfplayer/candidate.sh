#!/bin/bash
# E is the D source with the candidate applied. Use a fresh output directory.
set -eu
export OPENBLAS_NUM_THREADS=1
dest=${1:-candidate}
mkdir -p "$dest"
for trial in 1 2 3; do
    order=DE
    if [ "$trial" = 2 ]; then order=ED; fi
    for i in 0 1; do
        label=${order:i:1}
        PYTHONPATH="${!label}${PYTHONPATH:+:$PYTHONPATH}" python bench.py "$label" \
            "$dest/paired.csv" --trial "$trial" --blocks 10000
    done
done
for trial in 1 2; do
    PYTHONPATH="$E${PYTHONPATH:+:$PYTHONPATH}" python bench.py E "$dest/extended.csv" \
        --trial "$trial" --group extended --blocks 256
    PYTHONPATH="$E${PYTHONPATH:+:$PYTHONPATH}" python bench.py E "$dest/music.csv" \
        --trial "$trial" --group music --blocks 1024
done
