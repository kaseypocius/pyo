# SfPlayer performance and regression study

[Reproduction and M1 Max procedure](README.md) · [50/64-channel results by layout](PRIMARY.md) · [machine-readable data](results)

## Executive summary

Adding #9 to #8 raised median callback time by 9.11% in the typical
matched primary comparison. The scratch candidate removed all observed
RAW calloc requests in the primary probe and reduced the paired median by
1.28%. Trigger and audio renders matched bit for bit at both precisions.
Deadline misses were effectively unchanged. Keep the correctness fixes
and hold the performance commit for a hardware rehearsal.

## Scope and provenance

| Build | Source | Scope |
|---|---|---|
| A | 24bf433cfd35d7ac71d2388623e6664e9ba59bfa | Common master |
| B | 08a8f3fb18e31395c5624ff2cde305e80e046161 | #8 alone |
| C | fa427414124dbfbe046789cb073d32c542f3dac7 | #9 alone |
| D | 363e46aabfe611c1558b4db277737ab247d9aedc | Local B + C, tree 514068a8a31b7287acded0986cc90bf9f4b6384c |
| E | f3da1b85d365ad1667acb4a6b727516b006be1de | Local D + candidate, tree f01b9d108bc8b36f9a571d3954867c5bee72d659 |

Local integration commits identify tested sources. Recreate from the PR tips
and the study's SfPlayer diff (commit b14181ee), comparing trees since merge metadata varies.
D and E were detached. The submission builds on C to avoid carrying #8 in the diff.

**Source inspection.** Both PRs branch independently from A. No overlapping
files, prior application or conflicts. #8 updates phasevocmodule.c and its new
phase-vocoder regression suite. It changes no SfPlayer code. #9 changes
sfplayermodule.c (including marker playback), panmodule.c, tablemodule.c and
delaymodule.c, with tests for SfPlayer, Switch, Selector, TableMorph and
Waveguide. Existing coverage emphasizes offline completion and finite samples.
The maintenance handoff, setup.py and platform workflow inform the test commands.
No separate contribution guide or AGENTS.md was present. CI's pytest step
tolerates failures. Here results are recorded directly.

### Processing path (line numbers in C/D unless indicated)

* pyo/lib/players.py:97–129 constructs one reader per expanded path, one
  SfPlay and one trigger dummy per channel. Lines 132–164 require matching
  channel count on replacement. Reconstruct for a different width.
* src/objects/sfplayermodule.c, SfPlayer_new:415–487 opens libsndfile,
  computes file/server rate ratio, establishes offset and retains planar
  output and trigger arrays. SfPlayer_play/out:493–505 reset position.
  SfPlayer_setSound:512–546 reopens, refreshes rate and resets position.
  SfPlayer_dealloc:399–412 closes and frees owned arrays.
* SfPlayer_compute_next_data_frame:377 calls SfPlayer_readframes_i:61–368.
  Scalar speed or the first control sample in a block sets direction and
  delta = |speed| × file rate / server rate. #9 handles nonfinite/zero
  input, limits the read window and clamps indices. Zero speed clears audio.
  The window has round(block × delta) + 64 frames, subject to the existing
  limit. A/B:71–76 use variable-length stack arrays. C/D:107–118 request
  two zeroed heap arrays then free at 365–367, including early EOF cleanup.
* Forward (120–218) seeks and reads interleaved samples, with another
  allocation for a looping tail at 165. Reverse (219–363) can allocate
  twice more near the beginning (270,290), reverses each plane and decrements
  position. The reader performs a single wrap read. Very short loops can
  include silence after that read. This study preserves that behaviour.
  Trigger placement is block-relative. EOF can stop the reader on the
  following block. No change to existing calls into Python at stop.
* SF_READ selects sf_read_float/double (include/pyomodule.h:841,938).
  Both paths deinterleave, then interpolate each channel (190–213,313–353).
  SfPlay_compute_next_data_frame:715 copies the selected output and applies
  postprocessing. Server_process_buffers (src/engine/servermodule.c:402–510)
  handles active streams, mixing, GIL and float device output. File I/O,
  decoding, deinterleaving, interpolation, channel mixing and server work
  predate #9. Index types and guards also changed, so the PR delta cannot
  be assigned solely to the allocator.

## Method and limitations

**Verified experimentally.** Debian 13 x86-64 VM, AMD EPYC 9V74, three vCPUs,
two CPU-equivalents quota per 100 ms, 8 GiB cgroup memory, no /dev/snd.
CPython 3.12.14, setuptools 84.2.1, pytest 9.2.0, NumPy 2.3.5,
GCC 14.2.0, libsndfile 1.2.2 (Debian 1.2.2-2+deb13u1).
Used local development headers and the matching system shared library.
CC=gcc, LDSHARED="gcc -shared", setup.py build_ext --inplace --minimal,
--use-double for both variants. No PortAudio, MIDI, OSC, JACK or wx.
Separate worktrees reused object files only for identical sources within a
precision and flag set. Release compiler arguments (include paths omitted):

```
-fno-strict-overflow -Wsign-compare -Wunreachable-code -DNDEBUG -g -O3 -Wall -O3
-fstack-protector -fstack-clash-protection -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=2
-fno-omit-frame-pointer -mno-omit-leaf-frame-pointer -fPIC -fPIC
-Wno-strict-prototypes -Wno-strict-aliasing -Wno-incompatible-pointer-types -O3 -g0 -DNDEBUG
```

Using manual Server.process() invokes native processing synchronously, as fast
as possible. This measures processing throughput and simulated callback budgets,
including Python dispatch. No pacing or physical output. The existing offline
suite separately checks render behaviour. No hardware latency or xrun data.
PCM16 WAVs contain 32,768 frames of distinct channel tones generated immediately
before use. Physical outputs = 0, logical outputs = ch. For 50/64 channels
one file produces 101/129 active streams, 25/32 stereo files produce 125/160
including triggers. width is per file and players counts readers. active is
sampled after warmup. Equal aggregate channels do not imply equal I/O work.

Each primary cell uses 128 warmup calls (first measured separately), then
10,000 blocks × 3 fresh process trials. Configurations shuffle by trial.
CPU 2 affinity, compilation paused for initial primary and no concurrent
study workload intended for paired primary. perf_counter_ns brackets each
process call. Warm-cache initial playback is distinct from a cold disk test.
No cache flush. Results include file seeks, decoding and VM scheduling.
CSV wall_ms includes loop overhead and occasional control updates outside
timed calls. Audio duration in seconds = n × block / hz. CPU is process
CPU time / elapsed wall time, typically near 100% for unpaced processing.
Peak RSS is cumulative per process including fixture generation, unsuitable
for estimating per-player memory. Times are µs, sd is population deviation,
percentiles use NumPy linear interpolation. Deadline in ms = 1000 × block / hz,
budget % = 100 × time / deadline in matching units, headroom = 100 − budget %.
Negative headroom indicates overrun. See PRIMARY.md for all primary cells.
A trial P99.9 spans only around ten extreme observations. No spikes discarded.

## Before optimization

**Verified experimentally.** First pass covered 1,440,000 callbacks. Below are
medians of 36 trial summaries per build except total misses and worst max.
All times in µs. These mixed cell statistics are descriptive. Pair by layout,
channels, block and trial to estimate differences.

|Build|First|Mean|Median|P95|P99|P99.9|SD|Max|Misses / 360k|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|A|138.1|87.5|57.5|179|558|2462|202|91240|424|
|B|126.3|94.9|56.8|199|691|2562|232|46330|539|
|C|133.6|94.6|62.5|197|626|2324|193|97054|348|
|D|165.1|93.2|62.3|192|535|2344|189|60266|456|

B→D median time rose in 36/36 comparisons, median relative change +9.11%.
For single files trial median changes were +8.17%, +7.79%, +8.18%.
Stereo groups saw +11.75%, +12.16%, +12.45%. Typical absolute increases
were 3.60 and 8.06 µs (0.163 and 0.306 **percentage points** of budget).
A→C rose 8.77% (32/36). Controls A→B +0.03% and C→D −0.01% support
attribution to #9 over #8. B→D P99.9 moved −2.73% overall, increasing
in only 16/36. P99 and variability also lack a consistent penalty.
Substantial missed deadlines and extreme pauses even on A preclude a
causal xrun claim.

### Temporary storage

Separate 2,048-callback runs per case (count.csv) measured requests to the
CPython RAW calloc slot, without timing hooks. These counts match the code,
including one extra 64-frame pad per reader every 32768/block callbacks.
A/B and E recorded zero. This does not count stack storage, all heap calls
or internal allocations in libraries. Normal C/D calls = 2 × players and
float bytes = 8 × ch × (block + 64) at unit speed. Double bytes are twice
that by inspection. Numbers below exclude infrequent wrap requests.
The last two columns are isolated microbenchmarks (requests.csv), median of
three trial medians for the same two calloc/free pairs per reader,
in batches of 64 blocks without file access, DSP,
intervening writes or first-touch cost. Scheduling and allocator state can
change results. These estimates cannot be subtracted from playback times.

|Channels|Block|Requests one / stereo group|Bytes either|One µs|Group µs|
|---|---:|---:|---:|---:|---:|
|50|64|2 / 50|51,200|0.757|1.683|
|50|128|2 / 50|76,800|0.899|4.380|
|50|256|2 / 50|128,000|1.653|4.071|
|64|64|2 / 64|65,536|0.937|2.039|
|64|128|2 / 64|98,304|1.155|5.613|
|64|256|2 / 64|163,840|2.201|5.817|

**Decision before editing.** The consistent median cost, independent request
timings and up to 48,000 ordinary allocation requests per second at 48 kHz
warranted a bounded reuse experiment. Better tail latency was unproven.

### Candidate

E reserves a single per-reader allocation at construction, sized for two
planes at the existing maximum of floor(262144 / channels) or block + 64,
whichever is larger. The active input region is cleared for partial reads.
The second region is fully overwritten. Wrap reads go directly to their
final interleaved offsets. No new synchronization, stack arrays, public
interfaces or DSP changes. Release is in SfPlayer_dealloc. The frame cap
does not depend on speed or file rate, and setPath preserves channel count.
If reservation fails or a window exceeds capacity, the previous pair of
temporary requests remains available with the existing silence-on-failure
path. This is not an unconditional allocation-free guarantee.

For tested widths the reservation is about 2 MiB per float reader, 4 MiB
per double reader, up to 64/128 MiB for 32 concurrent stereo players.
This is capacity, not measured residency. Demand-zero pages can still
incur first-touch costs. The tradeoff matters at high instance counts.

## Additional workload coverage

The manual extended sweep uses all 7 channel counts × 3 rates × 6 block
sizes across A–E, excluding the primary cells already covered. For 8+
channels the second layout uses separate stereo files. One channel has
no split. At two channels the stereo grouping duplicates the single file,
so both observations are retained as repeats and mono.csv supplements them
with two independent mono players. Two trials of 256 callbacks per secondary
cell are throughput smoke tests. The 2,220 extended rows and 180 dual-mono
rows cover 614,400 callbacks. Concurrent builds and tests competed for CPU
during this sweep. Do not interpret these short-run tails as a performance
ranking.

music.csv adds D/E at 50/64 channels, 48 kHz, 128 frames, both layouts,
two trials × 1,024 calls per scenario. Reverse −1, fractional 0.75,
varying 1.25/−0.5/0.75/1, half-block looping files, repeated restart,
same-width file swaps and non-looping segments restarted every 16 blocks.
The latter covers file ends, while the automated tests check silence after EOF.
Control actions are outside the per-call timer. These are 114,688 further
calls under shared load. Use them to exercise the paths, especially wrap
reads, not to predict a concert's failure rate.

## Regression and sonic results

**Verified experimentally.** Same-precision TableRec captures at the native
sample type before server output conversion. Each comparison covers 24 cases,
1,949,696 values including first-channel trigger rows, 2/50/64 channels,
2,048 frames per case. PCM16 impulses, distinct tones, seeded noise, ramp,
silence, rate conversion, interpolation 1–4, forward/reverse, direction
changes, gain, replacement, short loops and non-looping ends. Each run
checked finite values. Null comparisons use integer views of float bits.

|Comparison|Bits|Max absolute|RMS|Different|First|Channels|
|---|---:|---:|---:|---:|---|---|
|D vs C|32|0|0|0|none|none|
|D vs C|64|0|0|0|none|none|
|D vs E|32|0|0|0|none|none|
|D vs E|64|0|0|0|none|none|

See null32/64.json and candidate32/64.json. This tests equivalence to the
combined reference rather than assuming A is correct. Independent expected
sample tests check gain, impulse isolation and order, loop placement, EOF
triggers and silence, fractional ramp positions, existing reverse offset,
start/stop and same-width replacement, reconstruction for different widths,
repeated sessions, control signals and clearing after a short read. They
exercise all six block sizes at both high counts without timing assertions.

|Optimized compiler builds|Single|Double|
|---|---|---|
|A, original suite|240 passed|239 passed, 1 failed|
|D, existing suite|345 passed|344 passed, 1 failed|
|E, existing suite|345 passed|344 passed, 1 failed|
|D and E, new tests per build|14 passed|14 passed|

Counts separate the new file, run again after adding its last test.
Both PR suites passed in D and E. The sole double failure on all three
is tests/pytests/test_baseObjects.py:641, TestPyoTableObject.test_save.
A double HarmTable value 0.0007669903187427045 becomes
0.0007669902988709509 in a 32-bit float WAV. The test requires exact
equality. Unchanged. Initial attempts with a read-only home and missing
absolute PYTHONPATH produced unrelated file errors and failed subprocess
imports. Corrected by rerunning with a writable home and explicit tree.

The manual-server scripts in tests/valgrind also completed in plain Python
(18 scripts × D/E × both precisions = 72 successful processes). The runner
excludes DSL and the minimal build lacks MIDI/OSC for the two masteronly
scripts. Neither Valgrind nor python3d was installed, so these are execution
checks only. No separate native unit suite under tests. Interactive examples,
device enumeration, external Pure Data embedding, full driver builds and
Cecilia5 were outside the available headless checks.

**Diagnostic builds.** GCC --minimal --fast-compile (-O0),
-fsanitize=address,bounds,undefined -fno-omit-frame-pointer, matching
linker sanitizers, libasan preloaded, both runtimes halt on error, leak
detection off. D and E each passed 359/359 single and 358/359 double
with only the same WAV equality assertion. No sanitizer finding was
reported. These runs do not rule out leaks or prove thread safety.

## Direct candidate comparison

The separate paired.csv campaign alternates D/E, E/D, D/E. Same
configurations, warmup, CPU, trial seeds and timing settings, 720,000
additional callbacks. Background study compiles and regression runs ended
before this pass. Compare within this campaign to reduce host drift.
The secondary E sweep ran before this paired replication, after the
complete initial A–D primary campaign. Values below summarize 18 trial
rows per layout and build in µs, using medians of estimates, worst
observed maximum and total misses / 180,000.

|Build|Layout|Median|P95|P99|P99.9|Max|Mean|SD|Misses|Median budget|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|D|One|54.04|126.67|313.46|1868.81|57186.72|74.31|148.81|111|2.141%|
|E|One|53.50|124.99|266.93|2094.54|128259.35|74.87|231.83|154|2.114%|
|D|Stereo group|74.26|230.33|645.72|2748.95|57353.32|118.85|253.89|263|2.955%|
|E|Stereo group|72.54|166.65|413.36|2249.26|103616.95|98.80|229.63|218|2.842%|

**Verified experimentally.** E reduced the median in 32/36 comparisons,
18/18 for a single file and 14/18 for groups. The median paired saving
was 0.527 µs (1.05%) and 1.497 µs (2.06%), respectively. That buys just
0.020 and 0.062 percentage points of deadline headroom. Across all cases
the paired median fell 1.28%. Trial changes were −1.13%, −2.44%, −1.18%.
P99 improved in 24/36 and P99.9 in 21/36, but P99.9 trial changes
were −28.51%, −33.72%, +12.98%. SD increased in half. Misses went from
374 to 372 per 360,000 blocks. The worst call grew from 57.35 to
128.26 ms. The unpaced process used roughly one core on both builds.
Peak process RSS over the campaign was 96,160 vs 106,800 KiB.
First-call time typically increased by 12.62 µs across matched cells
(58.37 µs in stereo groups). There is only one initial call per trial.

**Inferred.** Removing scratch requests and redundant copies recovers
a small part of #9's median overhead. The differing first-call behaviour
is consistent with deferred page costs, but does not identify their cause.
One cannot isolate a unique allocator cost from changed clearing, read
destinations, guards, indexing and memory layout. Even the controls have
large pauses. There is insufficient evidence of a sustained tail or
deadline improvement. For example the two layouts moved in opposite
directions on total misses. Do not convert these counts into xrun rates.

## Disposition

Review #8 and #9 independently. Suggested order is #8 then #9, solely
for ease of retesting. Retarget this stacked draft to master after #9.
The measurement and regression work can land independently of b14181ee.
**Hold the optimization for hardware validation.** The measured removal
of callback allocation and repeatable small median savings justify the
candidate, but a live reliability benefit remains unconfirmed given its
reservation cost and the initial-call results.

**Requires local hardware validation.** Compare D and E under the intended
M1 Max, CoreAudio and Cecilia5 concert load. Follow README.md with the same
devices, clocks, buffer, temperature and representative file changes.
Record startup, CPU, memory pressure and dropouts with the actual aggregate
or external interface. Prefer merging the candidate if that comparison
confirms the allocation benefit without added startup stalls, memory pressure
or tail regressions. There is no macOS, Cecilia5, CoreAudio or physical xrun
verification from this VM.
