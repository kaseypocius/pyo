"""Regression tests for LCG unsigned overflow, OscBank bounds, and Chorus bounds."""

import math
import os
import struct
import tempfile

import pytest

import pyo


SR = 48000
BUFSIZE = 64


def _read_float32_wav(path):
    """Read RIFF float32 WAV samples without calling pyo after server shutdown."""
    with open(path, "rb") as fh:
        data = fh.read()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    pos = 12
    audio_format = None
    channels = None
    bits = None
    payload = None
    while pos + 8 <= len(data):
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        pos += 8
        chunk = data[pos : pos + chunk_size]
        pos += chunk_size + (chunk_size & 1)
        if chunk_id == b"fmt ":
            audio_format, channels, _sr, _br, _ba, bits = struct.unpack_from("<HHIIHH", chunk, 0)
        elif chunk_id == b"data":
            payload = chunk
    assert audio_format == 3 and bits == 32 and channels and payload is not None
    count = len(payload) // 4
    return struct.unpack(f"<{count}f", payload[: count * 4])


def _render_samples(build_fn, dur=0.05):
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = os.path.join(tmp, "out.wav")
        server = pyo.Server(sr=SR, nchnls=1, buffersize=BUFSIZE, duplex=0, audio="offline")
        server.verbosity = 0
        server.boot()
        server.globalseed = 42
        try:
            server.recordOptions(dur=dur, filename=wav_path, fileformat=0, sampletype=3)
            obj = build_fn()
            obj.out()
            server.start()
        finally:
            if server.getIsBooted():
                server.shutdown()
        return _read_float32_wav(wav_path)


def test_oscbank_lcg_seed_modes_are_finite_and_ub_free():
    def build():
        table = pyo.HarmTable([1.0, 0.5])
        return pyo.OscBank(
            table,
            freq=220.0,
            spread=0.05,
            slope=0.9,
            frndf=5.0,
            frnda=0.2,
            arndf=5.0,
            arnda=0.2,
            num=8,
            fjit=True,
            mul=0.1,
        )

    samples = _render_samples(build, dur=0.05)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)
    assert any(abs(s) > 1e-4 for s in samples)


@pytest.mark.parametrize(
    "freq_factory",
    [
        lambda: -48000.0,
        lambda: -48000.0 + 1e-4,
        lambda: -1e-4,
        lambda: pyo.Sig(float("nan")),
        lambda: pyo.Sig(float("inf")),
        lambda: pyo.Sig(float("-inf")),
    ],
)
def test_oscbank_negative_and_nonfinite_freq_stay_in_bounds(freq_factory):
    def build():
        table = pyo.HarmTable([1.0])
        return pyo.OscBank(table, freq=freq_factory(), spread=0.0, num=4, mul=0.2)

    samples = _render_samples(build, dur=0.02)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)


def test_noise_cheap_lcg_is_ub_free_and_bipolar():
    def build():
        noise = pyo.Noise(mul=1.0)
        noise.setType(1)
        return noise

    samples = _render_samples(build, dur=0.05)
    assert len(samples) > 0
    assert all(math.isfinite(s) and -1.0 <= s <= 1.0 for s in samples)
    assert min(samples) < -0.5
    assert max(samples) > 0.5


def test_chorus_ia_clamps_depth_and_avoids_heap_overflow():
    samples = _render_samples(
        lambda: pyo.Chorus(pyo.Sig(0.5), depth=10.0, feedback=pyo.Sig(0.5), bal=1.0),
        dur=1.5,
    )
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)


@pytest.mark.parametrize("mode", ["ii", "ai", "ia", "aa"])
@pytest.mark.parametrize("bal_kind", ["scalar", "audio"])
def test_chorus_nonfinite_params_stay_in_bounds(mode, bal_kind):
    def build():
        nan = float("nan")
        if mode == "ii":
            depth, feedback = nan, nan
        elif mode == "ai":
            depth, feedback = pyo.Sig(nan), nan
        elif mode == "ia":
            depth, feedback = nan, pyo.Sig(nan)
        else:
            depth, feedback = pyo.Sig(nan), pyo.Sig(nan)
        bal = nan if bal_kind == "scalar" else pyo.Sig(nan)
        return pyo.Chorus(pyo.Sig(0.5), depth=depth, feedback=feedback, bal=bal)

    samples = _render_samples(build, dur=0.02)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)


def test_chorus_inf_depth_and_ai_feedback_clamp():
    inf_samples = _render_samples(
        lambda: pyo.Chorus(pyo.Sig(0.5), depth=pyo.Sig(float("inf")), feedback=0.5, bal=1.0),
        dur=0.02,
    )
    assert len(inf_samples) > 0
    assert all(math.isfinite(s) for s in inf_samples)

    ai_fb_samples = _render_samples(
        lambda: pyo.Chorus(pyo.Sig(0.5), depth=pyo.Sig(1.0), feedback=2.0, bal=1.0),
        dur=0.25,
    )
    aa_fb_samples = _render_samples(
        lambda: pyo.Chorus(pyo.Sig(0.5), depth=pyo.Sig(1.0), feedback=pyo.Sig(2.0), bal=1.0),
        dur=0.25,
    )
    assert all(math.isfinite(s) for s in ai_fb_samples)
    assert all(math.isfinite(s) for s in aa_fb_samples)
    assert max(abs(a - b) for a, b in zip(ai_fb_samples, aa_fb_samples)) == 0.0
