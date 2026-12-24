import math
import os
import struct
import tempfile

import pytest

if os.environ.get("PYO_TEST_DOUBLE") == "1":
    import pyo64 as pyo
else:
    import pyo


def _read_wav_float32(path):
    with open(path, "rb") as f:
        riff = f.read(12)
        assert len(riff) == 12 and riff[:4] == b"RIFF" and riff[8:12] == b"WAVE"
        while True:
            hdr = f.read(8)
            assert len(hdr) == 8, "Missing WAV data chunk"
            cid, csize = hdr[:4], struct.unpack("<I", hdr[4:8])[0]
            if cid == b"data":
                raw = f.read(csize)
                assert len(raw) >= 4 and len(raw) % 4 == 0
                return struct.unpack(f"<{len(raw) // 4}f", raw)
            f.seek(csize + (csize & 1), os.SEEK_CUR)


def _assert_finite_wav(path):
    samples = _read_wav_float32(path)
    assert samples
    assert all(math.isfinite(x) for x in samples)


def _nan_sig():
    tab = pyo.DataTable(size=256, init=[float("nan")] * 256)
    return pyo.TableIndex(tab, pyo.Sig(0))


def _render(sr, nchnls, dur, build_fn):
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, "out.wav")
        server = pyo.Server(sr=sr, nchnls=nchnls, buffersize=256, duplex=0, audio="offline")
        server.boot()
        server.recordOptions(dur=dur, filename=out_path, fileformat=0, sampletype=3)
        try:
            objs = build_fn()
            server.start()
        finally:
            objs = None
            server.shutdown()
        _assert_finite_wav(out_path)


@pytest.mark.parametrize("mode", ["ii", "ai", "ia", "aa"])
def test_delay_rounding_wrap_and_nan_delay(mode):
    def build():
        src = pyo.Sig(0.5)
        d_val = 1.001 / 48000.0
        f_val = 0.5
        delay = pyo.Sig(d_val) if mode[0] == "a" else d_val
        feedback = pyo.Sig(f_val) if mode[1] == "a" else f_val
        obj = pyo.Delay(src, delay=delay, feedback=feedback, maxdelay=5.0).out()
        return (src, delay, feedback, obj)

    _render(48000, 1, 0.05, build)


@pytest.mark.parametrize("mode", ["ai", "aa"])
def test_delay_nan_audio_delay_is_finite(mode):
    def build():
        src = pyo.Sig(0.5)
        delay = _nan_sig()
        feedback = pyo.Sig(0.5) if mode[1] == "a" else 0.5
        obj = pyo.Delay(src, delay=delay, feedback=feedback, maxdelay=1.0).out()
        return (src, delay, feedback, obj)

    _render(48000, 1, 0.05, build)


@pytest.mark.parametrize("mode", ["ii", "ai", "ia", "aa"])
def test_allpass_rounding_wrap_and_nan_delay(mode):
    def build():
        src = pyo.Sig(0.5)
        d_val = 1.001 / 48000.0
        f_val = 0.5
        delay = pyo.Sig(d_val) if mode[0] == "a" else d_val
        feedback = pyo.Sig(f_val) if mode[1] == "a" else f_val
        obj = pyo.Allpass(src, delay=delay, feedback=feedback, maxdelay=5.0).out()
        return (src, delay, feedback, obj)

    _render(48000, 1, 0.05, build)


@pytest.mark.parametrize("mode", ["ai", "aa"])
def test_allpass_nan_audio_delay_is_finite(mode):
    def build():
        src = pyo.Sig(0.5)
        delay = _nan_sig()
        feedback = pyo.Sig(0.5) if mode[1] == "a" else 0.5
        obj = pyo.Allpass(src, delay=delay, feedback=feedback, maxdelay=1.0).out()
        return (src, delay, feedback, obj)

    _render(48000, 1, 0.05, build)


@pytest.mark.parametrize("mode", ["iii", "aii", "iai", "iia", "aai", "aia", "iaa", "aaa"])
@pytest.mark.parametrize("detune_val", [-1.5, -2.0, -5.0, 2.5])
def test_allpasswg_clamps_detune_before_freqshift(mode, detune_val):
    def build():
        src = pyo.Sig(0.5)
        freq = pyo.Sig(20.0) if mode[0] == "a" else 20.0
        feed = pyo.Sig(0.5) if mode[1] == "a" else 0.5
        detune = pyo.Sig(detune_val) if mode[2] == "a" else detune_val
        obj = pyo.AllpassWG(src, freq=freq, feed=feed, detune=detune, minfreq=20.0).out()
        return (src, freq, feed, detune, obj)

    _render(48000, 1, 0.05, build)


@pytest.mark.parametrize("mode", ["aii", "iia", "aia", "aaa"])
def test_allpasswg_nan_controls_are_finite(mode):
    def build():
        src = pyo.Sig(0.5)
        freq = _nan_sig() if mode[0] == "a" else 20.0
        feed = pyo.Sig(0.5) if mode[1] == "a" else 0.5
        detune = _nan_sig() if mode[2] == "a" else 0.5
        obj = pyo.AllpassWG(src, freq=freq, feed=feed, detune=detune, minfreq=20.0).out()
        return (src, freq, feed, detune, obj)

    _render(48000, 1, 0.05, build)


def test_sdelay_and_smoothdelay_nan_audio_delay():
    def build_sdelay():
        src = pyo.Sig(0.5)
        delay = _nan_sig()
        obj = pyo.SDelay(src, delay=delay, maxdelay=0.5).out()
        return (src, delay, obj)

    def build_smoothdelay():
        src = pyo.Sig(0.5)
        delay = _nan_sig()
        obj = pyo.SmoothDelay(src, delay=delay, feedback=0.5, crossfade=0.01, maxdelay=0.5).out()
        return (src, delay, obj)

    _render(48000, 1, 0.05, build_sdelay)
    _render(48000, 1, 0.05, build_smoothdelay)


@pytest.mark.parametrize("sr", [48000, 96000, 192000])
def test_wgverb_and_strev_bounds(sr):
    def build_wgverb():
        src = pyo.Sig(0.25)
        obj = pyo.WGVerb(src, feedback=0.8, cutoff=5000.0, bal=0.5).out()
        return (src, obj)

    def build_strev():
        src = pyo.Sig(0.25)
        obj = pyo.STRev(src, inpos=0.5, revtime=1.0, cutoff=5000.0, bal=0.5, roomSize=4.0).out()
        return (src, obj)

    _render(sr, 2, 0.05, build_wgverb)
    _render(sr, 2, 0.05, build_strev)
