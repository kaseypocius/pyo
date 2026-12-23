# Harmonizer audio regression

The fork and upstream master both pointed to `658c0744` during testing,
92 commits beyond 1.0.6 (`e7f90c2d`) and 13 beyond 1.1.0. Upstream
[8d34db92](https://github.com/belangeo/pyo/commit/8d34db9216272043c856cc1af769b5f49663aa28)
already fixes the endpoint. Use a build containing that commit for Cecilia.

## Why check bounds as well as audio?

The starting phase is 1.0. In 1.0.6 the linear interpolator reads entries
8192 and 8193 of an 8193-element envelope. The latter read is undefined.
Even with a zero fractional weight, multiplying NaN by zero propagates NaN.
Feedback can then carry it into later samples. Audio-rate feedback also
allowed the second overlap to land on 1.0 in two paths.

The [Cecilia patch](https://github.com/kaseypocius/cecilia5/blob/74b456b0efcbc1f0ef4f3e7bea6d57389d9d1ee2/patches/pyo-1.0.6-harmonizer.patch)
uses the final entry directly. Upstream wraps phase 1 to 0 before computing
both envelope and delay. The table ends near zero (−8.74e−8) and begins
at zero. The fixes need not be bit-identical. Keep the upstream behavior
and existing defaults. Applying another endpoint guard would duplicate it.

## Run locally

Use a fresh checkout, a virtual environment, Python development headers and
libsndfile development files. Build serially because both extensions share
temporary object paths. Run each precision in a fresh interpreter.

```sh
python -m pip install setuptools pytest numpy soundfile
CFLAGS="-fsanitize=bounds" LDFLAGS="-fsanitize=bounds" \
  python setup.py build_ext --inplace --minimal --use-double --fast-compile --force
export UBSAN_OPTIONS=halt_on_error=1
python -m pytest -q -s tests/audio/test_harmonizer.py
PYO_TEST_DOUBLE=1 python -m pytest -q -s tests/audio/test_harmonizer.py
```

For optimized measurements omit the sanitizer flags and `--fast-compile`.
The tests use seed 123, 256-frame blocks and float WAV capture in both
precisions. The recording path stores float32 even for double DSP.

* Manual processing at 65,536 Hz with a 62.5 ms window gives an exact
  1/4096 phase step at +12 semitones. The four scalar/stream combinations
  must match within 1e−6 absolute with 0.1 feedback. The 256 Hz input
  must produce audible output and adjacent steps below 0.01, allowing
  headroom above the expected 512 Hz sine slope.
* Offline octave renders use distinct 200 + 20k Hz tones in channel k.
  Each half of the default 100 ms window spans whole cycles, aligning the
  overlap signals. Check the sample rate, exact frame and channel counts,
  finiteness from frame zero and exact repeat equality. After one window,
  estimate pitch per channel from interpolated rising zero crossings.
  A one-cent bound allows phase rounding while detecting channel swaps.
  A separate 220/440 Hz test exercises −7 semitones.
* For aligned sine windows the mean squared envelope sum is 1 + 2/π.
  Allow 2% RMS error for partial cycles, interpolation and window coverage.
  Peak must stay below 0.142 (rounded up from 0.1√2). Bound adjacent
  changes by the peak times angular frequency per sample plus 0.001 for
  envelope movement and interpolation. These bounds apply to these tones.

## Linux baseline

Debian 13 x86-64, Python 3.13.5, GCC, no audio device. A manual stereo
probe used 220/330 Hz at amplitude 0.1, −7 semitones, feedback 0.1 and
100 blocks at each of 44.1, 48 and 96 kHz.

| Single precision | NaNs per rate / 51,200 samples | Tests passed |
| --- | ---: | ---: |
| Debian python3-pyo 1.0.6-1 | 51,200 | 0/8 |
| 1.0.6 optimized source | 51,200 | 0/8 |
| Same build with Cecilia patch | 0 | 8/8 |
| Fork at 658c0744 | 0 | 8/8 |

The unoptimized 1.0.6 bounds build produced finite audio but reported
index 8193 at lines 77, 163, 248, 336, 270 and 358 of harmonizermodule.c.
Both fork precisions passed all eight tests with fatal bounds checks.

### Optimized fork results

Both builds passed 8/8. Each octave render repeated exactly within its
precision. Values below are maximum absolute pitch error across channels
and median wall time for three calls to `render`, including server setup,
file I/O and validation. Each render covers up to 250 ms rounded down to
whole blocks. Shared Linux host timings are indicative only.

| Channels | Hz | Frames | Cents 32 / 64 | ms 32 / 64 |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 44100 | 11008 | 0.05113 / 0.00003 | 1.21 / 1.45 |
| 8 | 48000 | 11776 | 0.03140 / 0.00006 | 4.91 / 5.91 |
| 16 | 48000 | 11776 | 0.03140 / 0.00012 | 13.62 / 11.24 |
| 50 | 96000 | 23808 | 0.12114 / 0.00004 | 46.82 / 49.45 |
| 64 | 96000 | 23808 | 0.12114 / 0.00015 | 58.69 / 49.20 |
| 50 | 192000 | 47872 | 0.16009 / 0.00001 | 96.43 / 81.87 |

Maximum steady-state octave RMS deviations were 0.506% and 0.517%
(rounded up), peaks 0.141419 and 0.141421, and adjacent changes
0.026958 and 0.026984. The largest absolute sample difference between
precisions was 0.03875 (rounded up) at 192 kHz. Small pitch differences
accumulate phase, so cross-precision sample equality is not an assertion.

### Cecilia5 integration

Used the unchanged [PR 2 fixtures](https://github.com/kaseypocius/cecilia5/pull/2)
at `74b456b0`, wxPython 4.2.3 and single-precision pyo. From Cecilia's root
with the built pyo directory, Cecilia root and tests on PYTHONPATH, run
each command in a fresh process. Studio requires a display (Xvfb here)
and a full pyo build with PortAudio available for device discovery.

```sh
python tests/check_pitch_window_stability.py --repeats 2 --report-prefix pitch_endpoint
CECILIA_DSP_TESTS=1 python -m unittest \
  test_shipped_modules.UncoveredShippedModulesAudioTests.test_pitch_modules \
  test_shipped_modules.UncoveredShippedModulesAudioTests.test_multiband_modules
CECILIA_GUI_TESTS=1 python -m unittest test_offline_ui
```

Debian 1.0.6 failed all 12 renders, all three affected shipped-module
subtests and the Studio export. The fork passed all three commands.
ChordMaker, Harmonizer and MultiBandHarmonizer produced 36,017-frame
eight-channel masters and taps at 48 kHz. Maximum comparison error across
PCM32 and repeat checks was 2.32830644e−10. The isolated 1.0.6 endpoint
patch also passed the 12-render check. Studio's 44.1 kHz master,
StochGrains stem and Harmonizer stem each had 66,150 frames on the fork.

### Physical M1 Max follow-up

- Build both precisions natively on arm64. Verify the extension paths in
  Cecilia and repeat the audio tests and Studio exports.
- Check CoreAudio channel maps with isolated tones at supported rates
  and widths. Verify aggregate device clocking if used.
- Sweep pitch and feedback through window boundaries at working buffer
  sizes. Monitor clicks, dropouts, CPU load and sustained playback, then
  compare a captured loopback with a latency-aligned offline reference.
