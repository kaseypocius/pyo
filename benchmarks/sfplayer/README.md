# SfPlayer playback study

See [findings](REPORT.md), [primary tables](PRIMARY.md) and [raw trial summaries](results).
These are optional measurements. No performance threshold belongs in pytest.

## Build five trees

Use a clean checkout of this study branch. On Apple Silicon run a native terminal.
Install Xcode Command Line Tools with `xcode-select --install` if absent. With Homebrew:

```bash
test "$(uname -m)" = arm64
brew install python@3.12 libsndfile portaudio portmidi liblo
"$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
source .venv/bin/activate
python -m pip install -U pip setuptools wheel numpy pytest
export BREW_OPT_ROOT="$(brew --prefix)/opt"
export CC=clang
python -c 'import platform; assert platform.machine() == "arm64"'
```

On Linux use Python 3.12 with setuptools, wheel, pytest, numpy, GCC and libsndfile
development headers. Use Bash for these commands, from the study repository root.
All paths below are local. Creating the D merge requires a configured Git identity.

```bash
set -e
study=$PWD
root=$(mktemp -d)
export A=$root/A B=$root/B C=$root/C D=$root/D E=$root/E
git fetch origin refs/pull/8/head refs/pull/9/head
git worktree add --detach "$A" 24bf433cfd35d7ac71d2388623e6664e9ba59bfa
git worktree add --detach "$B" 08a8f3fb18e31395c5624ff2cde305e80e046161
git worktree add --detach "$C" fa427414124dbfbe046789cb073d32c542f3dac7
git worktree add --detach "$D" 08a8f3fb18e31395c5624ff2cde305e80e046161
git -C "$D" merge --no-edit fa427414124dbfbe046789cb073d32c542f3dac7
git worktree add --detach "$E" "$(git -C "$D" rev-parse HEAD)"
git diff fa427414124dbfbe046789cb073d32c542f3dac7 HEAD -- src/objects/sfplayermodule.c | git -C "$E" apply -
for tree in "$D" "$A" "$B" "$C" "$E"; do
  (cd "$tree" && python setup.py build_ext --inplace --minimal --use-double)
done
set +e  # collect all four outcomes including the known float-WAV equality failure
for tree in "$D" "$E"; do
 for mod in pyo pyo64; do
  (cd "$tree" && PYTHONPATH="$tree" python -c "import $mod as p, pytest, sys; print(p.getPrecision(), p.__file__); sys.exit(pytest.main(sys.argv[1:]))" -q tests/pytests "$study/tests/pytests/test_sfplayer_playback.py")
 done
done
set -e
```

Use a writable HOME and keep PYTHONPATH absolute for subprocesses. For a GCC
diagnostic repeat in a separate worktree to keep timing binaries clean:

```bash
git worktree add --detach "$root/debug" "$(git -C "$D" rev-parse HEAD)"
(
  cd "$root/debug"
  # To test E instead, run this line before building in a fresh debug tree.
  # git -C "$study" diff fa427414 HEAD -- src/objects/sfplayermodule.c | git apply -
  export CC=gcc CFLAGS="-fsanitize=address,bounds,undefined -fno-omit-frame-pointer"
  export LDFLAGS="-fsanitize=address,bounds,undefined"
  python setup.py build_ext --inplace --minimal --use-double --fast-compile
  for mod in pyo pyo64; do
    LD_PRELOAD="$(gcc -print-file-name=libasan.so)" PYTHONPATH="$PWD" \
    ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    python -c "import $mod,pytest,sys; sys.exit(pytest.main(sys.argv[1:]))" \
      -q tests/pytests "$study/tests/pytests/test_sfplayer_playback.py"
  done
)
```

## Measurements and nulls

```bash
cd "$study/benchmarks/sfplayer"
out=$root/results
mkdir "$out"
bash run.sh "$out"
bash candidate.sh "$out"
for trial in 1 2; do
  for label in A B C D E; do
    PYTHONPATH="${!label}" python bench.py "$label" "$out/mono.csv" --trial "$trial" --group mono --blocks 256
  done
done
if [ "$(uname -s)" = Linux ]; then
cc -O2 -fPIC -shared $(python3-config --includes) count.c -o "$root/count.so"
else
clang -O2 -bundle -undefined dynamic_lookup -I"$(python -c 'import sysconfig;print(sysconfig.get_path("include"))')" count.c -o "$root/count.so"
fi
for label in A B C D E; do
  PYTHONPATH="${!label}" python bench.py "$label" "$out/count.csv" --blocks 2048 --probe "$root/count.so"
done
python requests.py "$root/count.so" > "$out/requests.csv"
for bits in 32 64; do
  flag=""
  if [ "$bits" = 64 ]; then flag=--double; fi
  PYTHONPATH="$D" python null.py "$root/d$bits.npz" --write $flag
  PYTHONPATH="$C" python null.py "$root/d$bits.npz" --report "$out/null$bits.json" $flag
  PYTHONPATH="$E" python null.py "$root/d$bits.npz" --report "$out/candidate$bits.json" $flag
done
python summarize.py "$out" > "$root/PRIMARY.md"
```

The count probe wraps CPython's RAW
calloc in a dedicated process during manual processing. Do not load it in a
threaded audio application. Use headers for the running interpreter.
For a later candidate substitute its absolute root for E in the comparison.
Never overwrite D's NPZ with candidate output. The last row of each render is
the trigger, all indices zero-based. Bit differences, including signed zero,
fail the comparison. No fixtures are retained by the timing harness. Generate a
standalone 1-second example with
`python -c 'from bench import *; fixture(Path("example.wav"), 64, 48000, 48000)'`
outside versioned output. Use a fresh destination for each study as CSV runs append.
For a quick run use `PYTHONPATH="$D" python bench.py D "$root/quick.csv" --blocks 512`.
Add `--double` for pyo64. On Linux the recorded run used `taskset -c 2 bash run.sh "$out"`.
There is no CPU affinity requirement on macOS.

## M1 Max concert check (untested here)

Build full extensions in a **fresh** worktree to activate PortAudio over CoreAudio.
Use the same interpreter architecture and Python minor version as Cecilia5.

```bash
export LIVE="$root/live"
git -C "$study" worktree add --detach "$LIVE" "$(git -C "$D" rev-parse HEAD)"
# For E, run this before building. For D, omit the next line.
git -C "$study" diff fa427414124dbfbe046789cb073d32c542f3dac7 HEAD -- src/objects/sfplayermodule.c | git -C "$LIVE" apply -
(cd "$LIVE" && python setup.py build_ext --inplace --use-double)
export PYTHONPATH="$LIVE"
python -c 'import pyo as p, pyo._pyo as e;print(e.__file__);p.pa_list_devices();print(p.pa_get_output_devices())'
python -c 'import pyo64 as p, pyo._pyo64 as e;print(e.__file__,p.getPrecision())'
system_profiler SPAudioDataType > "$out/audio.txt"
read -p "PortAudio device number for the CoreAudio output: " device
python -c "import pyo;print(pyo.pa_get_output_max_channels($device))"
```

In Audio MIDI Setup choose the external device or create an Aggregate Device,
set all components to 48 kHz, verify the master clock, drift correction for
unsynchronised members and actual output order. Check at least 50 or 64
available outputs as appropriate. Repeat selection after device changes.
Mute speaker feeds, route into a recorder first and start with low monitor gain.
The test sends different continuous tones (197 + 7 × channel index Hz, about
−52 dBFS peak each). Verify every route and check for swaps and bleed.

```bash
python live.py "$device" 50 256 --minutes 1
python live.py "$device" 64 256 --minutes 1 --split
# In a second terminal save CoreAudio diagnostics while testing
# log stream --style compact --predicate 'process == "coreaudiod"' > coreaudio.log
for n in 50 64; do
  for block in 256 128 64; do
    for layout in single stereo; do
      flag=""
      if [ "$layout" = stereo ]; then flag=--split; fi
      id=$n-$block-$layout
      python live.py "$device" "$n" "$block" --minutes 60 $flag > "$out/$id.log" 2>&1 &
      pid=$!
      while kill -0 "$pid" 2>/dev/null; do
        ps -p "$pid" -o pid,%cpu,rss,etime >> "$out/$id.cpu" || break
        sleep 5
      done
      wait "$pid"
    done
  done
done
```

Repeat with a separate fresh LIVE worktree for the other build. Repeat the selected show configuration with `--double` if applicable. Verify actual
rate and block in logs and hardware control panel. Record OS, device/firmware,
clock, power, thermal state, sample rate, buffer, launcher and full project load.
Use the interface or host's overload counter when available, record before/after
counts and timestamps and make an independent multichannel loopback recording.
Check for missing or repeated samples and phase discontinuities against the
tones after aligning clocks and recording delay. A dropout and a logged
overload may describe the same event. Keep both records separate.
PortAudio status flags are discarded in src/engine/ad_portaudio.c:53–64,117–128.
Absent a reliable counter report xruns as unknown. Console logs alone cannot
establish zero. Run a second rehearsal at least as long as the concert with
actual Cecilia5 patches, file changes, spatialization, GUI and controllers.
Verify the loaded extension paths and precision **inside that process**.
Check every transition, CPU spikes, sustained RSS growth and device stability.
Use a larger buffer and retest if any discontinuity occurs. Keep a tested
fallback configuration.

### Optional manual native-extension smoke scripts

These run the repository's applicable Valgrind workload scripts in plain
Python. Install Valgrind and the matching debug interpreter separately if
you also want to use tests/valgrind/run_all.sh with a full build.

```bash
for tree in "$D" "$E"; do
  (cd "$tree/tests/valgrind"
   for mod in pyo pyo64; do
     for script in test_memleak_*.py; do
       case "$script" in *dsl*|*masteronly*) continue ;; esac
       PYTHONPATH="$tree" python -c "import $mod,runpy;runpy.run_path('$script',run_name='__main__')"
     done
   done)
done
```
