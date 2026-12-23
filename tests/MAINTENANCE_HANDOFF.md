# Maintenance Handoff — pyo

Concise cross-agent status tracker for **Codex**, **Antigravity**, and the repository owner.

## Baseline & Branches (2026-12-23)

- **`kaseypocius/pyo` `master`**: `658c074` (includes upstream `8d34db9` Harmonizer envelope endpoint fix and `fbd1d57` array bounds fixes).
- **Open Codex PR**:
  - PR #1 (`fix/harmonizer-envelope`) — Adds `.github/workflows/harmonizer.yml`, `tests/audio/README.md`, and `tests/audio/test_harmonizer.py`. Do not modify or merge without authorization.
- **Antigravity Draft PRs open for review**:
  1. [PR #2](https://github.com/kaseypocius/pyo/pull/2) — `antigravity/harmonizer-buffer-bounds` (`dc47e1f`): Fixes two remaining out-of-bounds read bugs in `src/objects/harmonizermodule.c` (plus uninitialized `wintmp` in `Harmonizer_new`) and adds `tests/pytests/test_harmonizer_bounds.py` (separate file from PR #1 to avoid merge conflicts):
     - Float32 circular delay-line heap buffer over-read (`self->buffer[sr + 1]` at `winsize=0.15, transpo=0` for `48/96/192 kHz`, confirmed via AddressSanitizer `heap-buffer-overflow`).
     - Multi-wrap phase out-of-bounds `ENVELOPE` read when `|inc| >= 1.0` (e.g. `transpo=60, winsize=0.0005`, confirmed via UBSan `index -1783 out of bounds for type 'float [8193]'`).
  2. [PR #4](https://github.com/kaseypocius/pyo/pull/4) — `antigravity/delay-circular-buffer-bounds` (`11ad28b`): Fixes circular-buffer float32 wrap rounding heap over-reads (`Delay`, `Allpass`), `AllpassWG` pre-clamp `detune` underflow (`heap-use-after-free`), `SDelay` `NaN` signed integer overflow, and adds `NaN`-safe guards + floor-based wrap helpers across `Delay`, `Allpass`, `AllpassWG`, `SDelay`, `SmoothDelay`, `WGVerb`, and `STRev` with `tests/pytests/test_delay_buffer_bounds.py`.
  3. [PR #3](https://github.com/kaseypocius/pyo/pull/3) — `antigravity/maintenance-handoff`: This handoff document.

## Verified Environment & Results (Linux x86_64)

- **Host**: Ubuntu 24.04 x86_64, GCC 13, Python 3.12.3, PortAudio 19.6.0, PortMidi 217, liblo 0.31, libsndfile 1.2.2.
- **Baseline (`658c074`)**:
  - Optimized 32-bit `pyo` and 64-bit `pyo64`: passed **8/8** PR #1 Harmonizer tests in both precisions.
  - UBSan (`-fsanitize=bounds,undefined`, `halt_on_error=1`) 32-bit and 64-bit: passed **8/8** PR #1 Harmonizer tests in both precisions.
  - Cecilia5 integration (`kaseypocius/cecilia5@85f5a71`): `check_pitch_window_stability.py` passed **12/12** renders; focused DSP/OSC/offline suites passed **151/151**; full native DSP suites passed **67/67**; Mosaïque suites passed **57/57**; Xvfb GUI suites passed **75/75** (2 platform skips).
- **Patched (`antigravity/harmonizer-buffer-bounds`, `dc47e1f`)**:
  - 32-bit ASan+UBSan (`-fsanitize=address,bounds,undefined`, `halt_on_error=1`): **12/12** passed (`test_harmonizer_bounds.py` + PR #1 `test_harmonizer.py`) and **123/123** passed across `test_harmonizer_bounds.py`, `test_baseObjects.py`, and `test_functions.py`.
  - 32-bit `pyo` and 64-bit `pyo64` UBSan (`-fsanitize=bounds,undefined`, `halt_on_error=1`): **12/12** passed in both precisions (`4.53s` / `4.17s`).
  - Bit-exact DSP check vs `658c074` (`-7` semitones, 48 kHz, `winsize=0.1`, 0.5 s): **`max_abs_diff = 0.0`**.
- **Patched (`antigravity/delay-circular-buffer-bounds`, `11ad28b`)**:
  - 32-bit ASan+UBSan (`-fsanitize=address,bounds,undefined`, `halt_on_error=1`): **171/171** passed (`test_delay_buffer_bounds.py` + `test_baseObjects.py` + `test_functions.py`, `2.99s`).
  - 32-bit `pyo` and 64-bit `pyo64` UBSan (`-fsanitize=bounds,undefined`, `halt_on_error=1`): **52/52** passed in both precisions (`0.32s` / `0.31s`).
  - Bit-exact DSP check vs `658c074` (`Delay`, `Allpass`, `AllpassWG`, `SDelay`, `SmoothDelay`, `WGVerb`, `STRev`; 48 kHz, 0.25 s): all **`max_abs_diff = 0.0`**.

## Remaining Work (Requires macOS / Apple Silicon / Hardware)

- **Untested on Apple Silicon (macOS arm64)**: Native arm64 builds of both `pyo` and `pyo64` (including `-fsanitize=address,bounds`), verification of extension paths inside Cecilia5, and CoreAudio real-time / loopback validation (see `kaseypocius/cecilia5` `tests/COREAUDIO_VALIDATION.md`).
- **Noted upstream limitation (unmodified here)**: `Server_process_gui` in `src/engine/servermodule.c` dispatches `setRms` only for `nchnls` 1..16 (and reports squared amplitudes). Cecilia5's offline peak bug is fixed at the application layer in `kaseypocius/cecilia5` (`antigravity/offline-true-peak-reporting`) without modifying pyo's live GUI callback semantics.
