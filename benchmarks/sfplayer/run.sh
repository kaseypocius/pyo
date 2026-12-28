#!/bin/bash
# A, B, C, D are absolute roots of freshly built in-place trees.
set -eu
export OPENBLAS_NUM_THREADS=1
dest=${1:-measurements}
mkdir -p "$dest"
run() {
    for ((i=0; i<4; i++)); do
        label=${order:i:1}
        PYTHONPATH="${!label}${PYTHONPATH:+:$PYTHONPATH}" python bench.py "$label" \
            "$dest/$1.csv" --trial "$trial" --group "$1" --blocks "$2"
    done
}
trial=0
for order in ADCB BCDA CADB; do
    trial=$((trial+1))
    run primary 10000
done
trial=0
for order in ABCD DCBA; do
    trial=$((trial+1))
    run extended 256
    PYTHONPATH="$D${PYTHONPATH:+:$PYTHONPATH}" python bench.py D "$dest/music.csv" \
        --trial "$trial" --group music --blocks 1024
done
