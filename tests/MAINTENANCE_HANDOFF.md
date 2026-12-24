# Pyo maintenance handoff

## Merged changes as of 2026-12-24

Pyo `master` at `f5a88f7a` includes the four changes below, following the earlier envelope and array fixes in `8d34db9` and `fbd1d57`. [PR #1](https://github.com/kaseypocius/pyo/pull/1) remains open for additional Harmonizer tests and CI.

  1. [PR #2](https://github.com/kaseypocius/pyo/pull/2) — `antigravity/harmonizer-buffer-bounds` (`dc47e1f`): Fixes two remaining out-of-bounds read bugs in `src/objects/harmonizermodule.c` (plus uninitialized `wintmp` in `Harmonizer_new`) and adds `tests/pytests/test_harmonizer_bounds.py` (separate file from PR #1 to avoid merge conflicts):
     - Float32 circular delay-line heap buffer over-read (`self->buffer[sr + 1]` at `winsize=0.15, transpo=0` for `48/96/192 kHz`, confirmed via AddressSanitizer `heap-buffer-overflow`).
     - Multi-wrap phase out-of-bounds `ENVELOPE` read when `|inc| >= 1.0` (e.g. `transpo=60, winsize=0.0005`, confirmed via UBSan `index -1783 out of bounds for type 'float [8193]'`).
  2. [PR #4](https://github.com/kaseypocius/pyo/pull/4) — `antigravity/delay-circular-buffer-bounds` (`11ad28b`): Fixes circular-buffer float32 wrap rounding heap over-reads (`Delay`, `Allpass`), `AllpassWG` pre-clamp `detune` underflow (`heap-use-after-free`), `SDelay` `NaN` signed integer overflow, and adds `NaN`-safe guards + floor-based wrap helpers across `Delay`, `Allpass`, `AllpassWG`, `SDelay`, `SmoothDelay`, `WGVerb`, and `STRev` with `tests/pytests/test_delay_buffer_bounds.py`.
  3. [PR #5](https://github.com/kaseypocius/pyo/pull/5) — `antigravity/lcg-seed-and-oscbank-bounds` (`0ee2b79`): Fixes signed 32-bit LCG integer overflows (`oscbankmodule.c:103,134,157` and `noisemodule.c:54`), `OscBank_clip` heap-buffer-overflow/SEGV, `Chorus_process_ia` missing `depth` clamp (`heap-buffer-overflow`), `Chorus_process_ai` missing `feedback` clamp, and `NaN`/wrap bounds across `Chorus` with `tests/pytests/test_lcg_oscbank_chorus_bounds.py`.
  4. [PR #6](https://github.com/kaseypocius/pyo/pull/6) — `antigravity/oscil-matrix-interp-bounds` (`3803f8d`): Fixes `OscTrig`/`TableRead` `heap-use-after-free`, `SuperSaw`/`Sine`/`SineLoop`/`FM`/`CrossFM`/`SumOsc` UBSan OOB + SEGV, `Osc`/`Pointer2` `cubic` `heap-buffer-overflow`, and `MatrixPointer` SEGV across `src/objects/oscilmodule.c`, `src/objects/matrixmodule.c`, and `src/engine/interpolation.c` with `tests/pytests/test_oscil_matrix_interp_bounds.py`.

## Pending Draft PRs (Round 2, based on `master@24bf433`)

  1. [PR #8](https://github.com/kaseypocius/pyo/pull/8) — `antigravity/phasevoc-bounds-and-wrap` (`08a8f3f`): Fixes `src/objects/phasevocmodule.c` bounds, infinite-loop phase wraps, and non-finite guards across `PVBuffer`, `PVTranspose`, `PVAmpMod`, `PVFreqMod`, `PVAddSynth`, `PVDelay`, `PVFilter`, `PVShift`, `PVBufLoops`, and `PVBufTabLoops` with `tests/pytests/test_phasevoc_bounds.py`.
     - Pre-fix (`24bf433`, 32-bit ASan+UBSan): **51 failed, 8 passed, 13 deselected** (`78.84s`).
     - Post-fix 32-bit ASan+UBSan (`halt_on_error=1`): **72/72 passed** in `test_phasevoc_bounds.py` (`18.76s`) and **310/310 passed** across `*bounds.py`, `test_baseObjects.py`, and `test_functions.py` (`35.40s`).
     - Post-fix 64-bit `pyo64` UBSan (`halt_on_error=1`): **191/191 passed** across `*bounds.py` (`17.84s`).
     - Bit-exact DSP check vs `24bf433` (20 normal finite cases, 48 kHz float32 WAV): **`max_abs_diff = 0.0`**.
  2. [PR #9](https://github.com/kaseypocius/pyo/pull/9) — `antigravity/sfplayer-pan-table-waveguide-bounds` (`fa42741`): Replaces unbounded `SfPlayer`/`SfMarkerLooper` stack VLAs with bounded zero-initialized heap buffers and adds NaN-safe/bounds guards across `Switcher`, `Selector`, `TableMorph`, and `Waveguide` (`src/objects/sfplayermodule.c`, `panmodule.c`, `tablemodule.c`, `delaymodule.c`) with `tests/pytests/test_sfplayer_pan_table_waveguide_bounds.py`.
     - Pre-fix (`24bf433`, 32-bit ASan+UBSan): **22 failed, 11 passed** (`16.61s`).
     - Post-fix 32-bit ASan+UBSan (`halt_on_error=1`): **271/271 passed** across `*bounds.py`, `test_baseObjects.py`, and `test_functions.py` (`18.99s`).
     - Post-fix 64-bit `pyo64` UBSan (`halt_on_error=1`): **152/152 passed** across `*bounds.py` (`9.27s`).
     - Bit-exact DSP check vs `24bf433` (15 normal finite cases, 48 kHz float32 WAV): **`max_abs_diff = 0.0`**.
     - `git merge-tree` vs PR #8: **0 conflicts**.

## Current Linux checks

The four bounds suites passed **119 of 119 tests in single precision** and **119 of 119 in double precision** on Debian 13 x86-64 with Python 3.12.14, GCC and libsndfile 1.2.2. Both runs loaded local extensions built from `f5a88f7a` without sanitizers. Each emitted one pytest deprecation warning from the AnyIO plugin.

Run from the repository root with NumPy, pytest and the libsndfile development headers installed. Start a fresh interpreter for each precision. Importing `pyo64` before pytest collects the tests also selects double precision for modules that import `pyo` directly.

```bash
python setup.py build_ext --inplace --use-double --minimal --fast-compile
python -c 'import pyo, pyo._pyo as ext, pytest, sys; assert pyo.getPrecision() == 32; print(ext.__file__); sys.exit(pytest.main(sys.argv[1:]))' -q tests/pytests/*bounds.py
python -c 'import pyo64, pyo._pyo64 as ext, pytest, sys; assert pyo64.getPrecision() == 64; print(ext.__file__); sys.exit(pytest.main(sys.argv[1:]))' -q tests/pytests/*bounds.py
```

[Cecilia5 #5](https://github.com/kaseypocius/cecilia5/pull/5) records 48 passing checks on Cecilia5 `0d7160f` using Debian Pyo 1.0.6. The earlier combined UBSan sweep below covers the four Pyo changes with Cecilia5.

## Earlier Linux baseline and sanitizer results

- **Host**: Ubuntu 24.04 x86_64, GCC 13, Python 3.12.3, PortAudio 19.6.0, PortMidi 217, liblo 0.31, libsndfile 1.2.2.
- **Baseline (`658c074`)**:
  - Optimized 32-bit `pyo` and 64-bit `pyo64`: passed **8/8** PR #1 Harmonizer tests in both precisions.
  - UBSan (`-fsanitize=bounds,undefined`, `halt_on_error=1`) 32-bit and 64-bit: passed **8/8** PR #1 Harmonizer tests in both precisions.
  - Cecilia5 integration (`kaseypocius/cecilia5@85f5a71`): `check_pitch_window_stability.py` passed **12/12** renders; focused DSP/OSC/offline suites passed **151/151**; full native DSP suites passed **67/67**; Mosaïque suites passed **57/57**; Xvfb GUI suites passed **75 passed, 2 platform skips**.
- **Patched (`antigravity/harmonizer-buffer-bounds`, `dc47e1f`)**:
  - 32-bit ASan+UBSan (`-fsanitize=address,bounds,undefined`, `halt_on_error=1`): **12/12** passed (`test_harmonizer_bounds.py` + PR #1 `test_harmonizer.py`) and **123/123** passed across `test_harmonizer_bounds.py`, `test_baseObjects.py`, and `test_functions.py`.
  - 32-bit `pyo` and 64-bit `pyo64` UBSan (`-fsanitize=bounds,undefined`, `halt_on_error=1`): **12/12** passed in both precisions (`4.53s` / `4.17s`).
  - Bit-exact DSP check vs `658c074` (`-7` semitones, 48 kHz, `winsize=0.1`, 0.5 s): **`max_abs_diff = 0.0`**.
- **Patched (`antigravity/delay-circular-buffer-bounds`, `11ad28b`)**:
  - 32-bit ASan+UBSan (`-fsanitize=address,bounds,undefined`, `halt_on_error=1`): **171/171** passed (`test_delay_buffer_bounds.py` + `test_baseObjects.py` + `test_functions.py`, `2.99s`).
  - 32-bit `pyo` and 64-bit `pyo64` UBSan (`-fsanitize=bounds,undefined`, `halt_on_error=1`): **52/52** passed in both precisions (`0.32s` / `0.31s`).
  - Bit-exact DSP check vs `658c074` (`Delay`, `Allpass`, `AllpassWG`, `SDelay`, `SmoothDelay`, `WGVerb`, `STRev`; 48 kHz, 0.25 s): all **`max_abs_diff = 0.0`**.
- **Patched (`antigravity/lcg-seed-and-oscbank-bounds`, `0ee2b79`)**:
  - 32-bit ASan+UBSan (`halt_on_error=1`): **18/18** passed in `test_lcg_oscbank_chorus_bounds.py` (`0.21s`) and **119/119** passed in `test_baseObjects.py` + `test_functions.py` (`6.85s`).
  - 64-bit `pyo64` UBSan (`halt_on_error=1`): **18/18** passed (`0.16s`).
  - Bit-exact DSP check vs `658c074` (10 finite normal `OscBank`, `Noise`, and `Chorus` cases, 48 kHz, `globalseed=42`): all **`max_abs_diff = 0.0`**.
  - `git merge-tree`: 0 conflicts vs PR #2 and PR #4.
- **Patched (`antigravity/oscil-matrix-interp-bounds`, `3803f8d`)**:
  - 32-bit ASan+UBSan (`halt_on_error=1`): **45/45** passed in `test_oscil_matrix_interp_bounds.py` (`0.21s`).
  - 64-bit `pyo64` UBSan (`halt_on_error=1`): **45/45** passed (`0.14s`).
  - Bit-exact DSP check vs `658c074` (23 finite normal `Sine`, `SineLoop`, `FM`, `CrossFM`, `SumOsc`, `SuperSaw`, `Osc`, `OscLoop`, `OscTrig`, `Pointer`, `Pointer2`, `TableRead`, and `MatrixPointer` cases, 48 kHz, `globalseed=42`): all **`max_abs_diff = 0.0`**.
  - `git merge-tree`: 0 conflicts vs PR #2, PR #4, and PR #5.
- **Combined Cecilia5 native DSP UBSan sweep (PR #2 + PR #4 + PR #5 + PR #6, `--minimal --fast-compile`, 32-bit UBSan `halt_on_error=1`)**:
  - **67/67 passed** (`563.38s`) across `test_shipped_modules`, `test_spectral_audio`, `test_synthesis_audio`, `test_new_synthesis_audio`, `test_physical_and_spatial_audio`, `test_ultimate_wavetable`, `test_core_dsp_utilities`, and `test_detuned_voice_routing` with **0 UBSan errors** (using a headless `pa_get_default_devices_from_host` shim for `--minimal` pyo).

## Remaining Work (Requires macOS / Apple Silicon / Hardware)

- **Untested on Apple Silicon (macOS arm64)**: Native arm64 builds of both `pyo` and `pyo64` (including `-fsanitize=address,bounds`), verification of extension paths inside Cecilia5, and CoreAudio real-time / loopback validation (see `kaseypocius/cecilia5` `tests/COREAUDIO_VALIDATION.md`).
- **Noted upstream limitation (unmodified here)**: `Server_process_gui` in `src/engine/servermodule.c` dispatches `setRms` only for `nchnls` 1..16 (and reports squared amplitudes). Cecilia5's offline peak bug is fixed at the application layer in `kaseypocius/cecilia5` ([merged PR #4](https://github.com/kaseypocius/cecilia5/pull/4)) without modifying pyo's live GUI callback semantics.
