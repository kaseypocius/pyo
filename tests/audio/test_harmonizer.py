"""Run in separate Python processes for pyo and pyo64 (see README.md)."""

import os

import numpy as np
import pytest
import soundfile as sf

if os.environ.get("PYO_TEST_DOUBLE") == "1":
    import pyo64 as p
else:
    import pyo as p


BLOCK = 256


def render(path, rate, frequencies, frames, manual=False, transpo=12):
    assert p.getPrecision() == (64 if os.environ.get("PYO_TEST_DOUBLE") == "1" else 32)
    server = p.Server(
        sr=rate,
        nchnls=len(frequencies),
        buffersize=BLOCK,
        audio="manual" if manual else "offline",
        duplex=0,
    )
    server.deactivateMidi()
    server.boot()
    try:
        server.setGlobalSeed(123)
        source = p.Sine(frequencies, mul=0.1)
        if manual:
            # A binary-exact phase step hits both overlap boundaries repeatedly.
            _voices = [
                p.Harmonizer(source[i], transpo=t, feedback=f, winsize=0.0625).out(i)
                for i, (t, f) in enumerate(
                    [(12, 0.1), (p.Sig(12), 0.1), (12, p.Sig(0.1)), (p.Sig(12), p.Sig(0.1))]
                )
            ]
        else:
            _voices = p.Harmonizer(source, transpo=transpo).out()
        server.recordOptions(dur=frames / rate, filename=str(path), sampletype=3)
        server.start()
        if manual:
            server.recstart()
            for _ in range(frames // BLOCK):
                server.process()
            server.recstop()
            server.stop()
    finally:
        server.shutdown()

    audio, actual_rate = sf.read(path, always_2d=True)
    assert actual_rate == rate
    assert audio.shape == (frames, len(frequencies))
    assert np.isfinite(audio).all()
    return audio


def test_overlap_boundaries(tmp_path):
    audio = render(tmp_path / "manual.wav", 65536, [256] * 4, 16384, manual=True)
    assert np.max(np.abs(audio)) > 0.09
    np.testing.assert_allclose(audio[:, 1:], audio[:, [0, 0, 0]], atol=1e-6, rtol=0)
    assert np.max(np.abs(np.diff(audio, axis=0))) < 0.01


@pytest.mark.parametrize(
    "channels,rate", [(2, 44100), (8, 48000), (16, 48000), (50, 96000), (64, 96000), (50, 192000)]
)
def test_octave(tmp_path, channels, rate):
    # Each half-window contains whole cycles, so both delayed tones align.
    frequencies = np.arange(channels) * 20 + 200
    frames = (rate // 4 // BLOCK) * BLOCK
    args = (rate, frequencies.tolist(), frames)
    audio = render(tmp_path / "a.wav", *args)
    np.testing.assert_array_equal(audio, render(tmp_path / "b.wav", *args))
    check_tones(audio[rate // 10 :], frequencies, rate, 2)


def test_downward_shift(tmp_path):
    audio = render(tmp_path / "down.wav", 48000, [220, 440], 24064, transpo=-7)
    check_tones(audio[4800:], [220, 440], 48000, 2 ** (-7 / 12))


def check_tones(steady, frequencies, rate, ratio):
    for samples, freq in zip(steady.T, frequencies):
        rising = np.flatnonzero((samples[:-1] <= 0) & (samples[1:] > 0))
        crossings = rising - samples[rising] / (samples[rising + 1] - samples[rising])
        measured = rate / np.mean(np.diff(crossings))
        assert abs(1200 * np.log2(measured / (ratio * freq))) < 1
        rms = np.sqrt(np.mean(samples**2))
        assert rms == pytest.approx(0.1 * np.sqrt((1 + 2 / np.pi) / 2), rel=0.02)
        assert np.max(np.abs(samples)) <= 0.142
        assert np.max(np.abs(np.diff(samples))) < 0.142 * 2 * np.pi * ratio * freq / rate + 0.001
