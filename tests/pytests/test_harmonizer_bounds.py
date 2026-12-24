"""Bounds and memory-safety regressions for Harmonizer phase and delay-line wrapping.

Designed to run in both single precision (pyo) and double precision (pyo64, with
PYO_TEST_DOUBLE=1), including under AddressSanitizer and UndefinedBehaviorSanitizer.
"""

import os

import numpy as np
import pytest

if os.environ.get("PYO_TEST_DOUBLE") == "1":
    import pyo64 as p
else:
    import pyo as p


BLOCK = 256


def _run_manual(rate, nchnls, blocks, build_fn):
    server = p.Server(sr=rate, nchnls=nchnls, buffersize=BLOCK, audio="manual", duplex=0)
    server.deactivateMidi()
    server.boot()
    captured = []
    try:
        server.setGlobalSeed(123)
        out = build_fn()
        table = p.NewTable(length=(blocks * BLOCK) / rate, chnls=nchnls)
        rec = p.TableRec(out, table).play()
        _keep = (out, rec)
        server.start()
        for _ in range(blocks):
            server.process()
        server.stop()
        if nchnls == 1:
            captured = np.asarray(table.getTable(), dtype=np.float64)[None, :]
        else:
            captured = np.asarray([table[ch].getTable() for ch in range(nchnls)], dtype=np.float64)
    finally:
        server.shutdown()
    assert np.isfinite(captured).all()
    return captured


@pytest.mark.parametrize("rate", [48000, 96000, 192000])
def test_harmonizer_unison_delay_wrap_stays_in_buffer(rate):
    """Float32 xind wrap at winsize=0.15, transpo=0 previously read buffer[sr + 1]."""
    # Cover at least half a window + margin so in_count crosses floor(0.075 * sr).
    blocks = int(np.ceil((0.08 * rate) / BLOCK)) + 4

    def build():
        src = p.Sine([220, 330, 440, 550], mul=0.1)
        voices = [
            p.Harmonizer(src[0], transpo=0, feedback=0.1, winsize=0.15).out(0),
            p.Harmonizer(src[1], transpo=p.Sig(0), feedback=0.1, winsize=0.15).out(1),
            p.Harmonizer(src[2], transpo=0, feedback=p.Sig(0.1), winsize=0.15).out(2),
            p.Harmonizer(src[3], transpo=p.Sig(0), feedback=p.Sig(0.1), winsize=0.15).out(3),
        ]
        return p.Mix(voices, voices=4)

    audio = _run_manual(rate, 4, blocks, build)
    assert np.max(np.abs(audio)) > 0.05


def test_harmonizer_large_phase_step_wraps_safely_all_modes():
    """High transposition with small winsize makes |inc| > 1.0; must stay within ENVELOPE."""
    def build():
        src = p.Sine([220, 330, 440, 550], mul=0.1)
        voices = [
            p.Harmonizer(src[0], transpo=60, feedback=0.1, winsize=0.0005).out(0),
            p.Harmonizer(src[1], transpo=p.Sig(60), feedback=0.1, winsize=0.0005).out(1),
            p.Harmonizer(src[2], transpo=60, feedback=p.Sig(0.1), winsize=0.0005).out(2),
            p.Harmonizer(src[3], transpo=p.Sig(60), feedback=p.Sig(0.1), winsize=0.0005).out(3),
        ]
        return p.Mix(voices, voices=4)

    audio = _run_manual(44100, 4, 8, build)
    assert audio.shape == (4, 8 * BLOCK)
    assert np.isfinite(audio).all()
