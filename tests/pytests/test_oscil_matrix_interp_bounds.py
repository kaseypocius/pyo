"""Regression tests for oscilmodule, matrixmodule, and interpolation bounds."""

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


def _render_samples(build_fn, dur=0.02):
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


@pytest.mark.parametrize("interp", [1, 2, 3, 4])
@pytest.mark.parametrize(
    "case",
    [
        "neg_phase_scalar",
        "large_phase_scalar",
        "nan_phase_sig",
        "nan_freq_sig",
        "nan_both_sig",
    ],
)
def test_osctrig_phase_and_freq_stay_in_bounds(interp, case):
    def build():
        table = pyo.HarmTable([1.0])
        trig = pyo.Metro(0.1).play()
        nan = float("nan")
        if case == "neg_phase_scalar":
            return pyo.OscTrig(table, trig, freq=220.0, phase=-0.5, interp=interp)
        if case == "large_phase_scalar":
            return pyo.OscTrig(table, trig, freq=220.0, phase=3.0, interp=interp)
        if case == "nan_phase_sig":
            return pyo.OscTrig(table, trig, freq=220.0, phase=pyo.Sig(nan), interp=interp)
        if case == "nan_freq_sig":
            return pyo.OscTrig(table, trig, freq=pyo.Sig(nan), phase=0.25, interp=interp)
        return pyo.OscTrig(table, trig, freq=pyo.Sig(nan), phase=pyo.Sig(nan), interp=interp)

    samples = _render_samples(build)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)


@pytest.mark.parametrize(
    "freq_factory,loop",
    [
        (lambda: -96000.0, True),
        (lambda: 96000.0, True),
        (lambda: pyo.Sig(-96000.0), True),
        (lambda: pyo.Sig(float("nan")), True),
        (lambda: -20.0, False),
        (lambda: 20.0, False),
    ],
)
def test_tableread_extreme_and_nonfinite_freq_stay_in_bounds(freq_factory, loop):
    def build():
        table = pyo.HarmTable([1.0])
        return pyo.TableRead(table, freq=freq_factory(), loop=loop, interp=4).play()

    samples = _render_samples(build, dur=0.05)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)


@pytest.mark.parametrize(
    "detune_factory,bal_factory",
    [
        (lambda: pyo.Sig(float("nan")), lambda: 0.7),
        (lambda: 0.5, lambda: pyo.Sig(float("nan"))),
        (lambda: float("nan"), lambda: 0.7),
        (lambda: 0.5, lambda: float("nan")),
    ],
)
def test_supersaw_nan_detune_and_bal_stay_in_bounds(detune_factory, bal_factory):
    samples = _render_samples(
        lambda: pyo.SuperSaw(freq=220.0, detune=detune_factory(), bal=bal_factory())
    )
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)


@pytest.mark.parametrize(
    "name,factory",
    [
        ("sine_nan_freq", lambda: pyo.Sine(freq=pyo.Sig(float("nan")))),
        ("sine_nan_phase", lambda: pyo.Sine(freq=220.0, phase=pyo.Sig(float("nan")))),
        ("sine_inf_freq", lambda: pyo.Sine(freq=pyo.Sig(float("inf")))),
        ("sineloop_nan_freq", lambda: pyo.SineLoop(freq=pyo.Sig(float("nan")), feedback=0.5)),
        ("fm_nan_carrier", lambda: pyo.FM(carrier=pyo.Sig(float("nan")))),
        ("crossfm_nan_carrier", lambda: pyo.CrossFM(carrier=pyo.Sig(float("nan")))),
        ("sumosc_nan_freq", lambda: pyo.SumOsc(freq=pyo.Sig(float("nan")))),
        ("osc_nan_freq", lambda: pyo.Osc(pyo.HarmTable([1.0]), freq=pyo.Sig(float("nan")), interp=4)),
        (
            "osc_nan_phase",
            lambda: pyo.Osc(pyo.HarmTable([1.0]), freq=220.0, phase=pyo.Sig(float("nan")), interp=4),
        ),
        (
            "oscloop_nan_freq",
            lambda: pyo.OscLoop(pyo.HarmTable([1.0]), freq=pyo.Sig(float("nan")), feedback=0.5),
        ),
        ("pointer_nan", lambda: pyo.Pointer(pyo.HarmTable([1.0]), index=pyo.Sig(float("nan")))),
        (
            "pointer2_nan",
            lambda: pyo.Pointer2(pyo.HarmTable([1.0]), index=pyo.Sig(float("nan")), interp=4),
        ),
    ],
)
def test_oscil_nonfinite_inputs_stay_in_bounds(name, factory):
    samples = _render_samples(factory)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples), name


@pytest.mark.parametrize(
    "x,y",
    [
        (float("nan"), float("nan")),
        (float("inf"), 0.5),
        (float("-inf"), 0.5),
    ],
)
def test_matrixpointer_nonfinite_coords_stay_in_bounds(x, y):
    def build():
        mat = pyo.NewMatrix(16, 16, [[0.1] * 16] * 16)
        return pyo.MatrixPointer(mat, pyo.Sig(x), pyo.Sig(y))

    samples = _render_samples(build)
    assert len(samples) > 0
    assert all(math.isfinite(s) for s in samples)
