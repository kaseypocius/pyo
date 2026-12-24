import math
import os
import struct
import subprocess
import sys
import tempfile

import pytest


def _read_wav_f32(path):
    with open(path, "rb") as f:
        data = f.read()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    pos = 12
    fmt = None
    raw = None
    while pos + 8 <= len(data):
        cid, csize = struct.unpack_from("<4sI", data, pos)
        pos += 8
        if cid == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", data, pos)
        elif cid == b"data":
            raw = data[pos : pos + csize]
        pos += csize + (csize & 1)
    assert fmt is not None and raw is not None
    audio_fmt, nch, sr, _, _, bps = fmt
    assert audio_fmt == 3 and bps == 32
    samples = struct.unpack(f"<{len(raw) // 4}f", raw)
    return nch, sr, samples


def _render_and_check(code_body, dur=0.1, sr=44100, buffersize=256, timeout=8):
    """Run an isolated offline render so infinite loops fail cleanly via timeout."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = tf.name
    try:
        import pyo

        prec = pyo.getPrecision()
        mod = "pyo64" if prec == 64 else "pyo"
        script = f"""
import math, struct
import {mod} as pyo
s = pyo.Server(audio='offline', nchnls=1, sr={sr}, buffersize={buffersize}).boot()
s.recordOptions(dur={dur}, filename={wav_path!r}, fileformat=0, sampletype=3)
{code_body}
s.start()
"""
        env = os.environ.copy()
        r = subprocess.run(
            [sys.executable, "-c", script],
            cwd="/tmp",
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        assert r.returncode == 0, f"Render failed (rc={r.returncode}):\n{r.stderr}"
        nch, out_sr, samples = _read_wav_f32(wav_path)
        assert nch == 1 and out_sr == sr
        assert len(samples) > 0
        assert all(math.isfinite(x) for x in samples), "Non-finite output sample detected"
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


# --- PVBuffer ---

@pytest.mark.parametrize(
    "index_expr,pitch_expr,length",
    [
        ("pyo.Sig(1.0)", "1.0", 0.1),
        ("pyo.Sig(0.5)", "1.0", 0.0001),
        ("pyo.Sig(0.5)", "-2.0", 0.1),
        ("pyo.Sig(0.5)", "pyo.Sig(-2.0)", 0.1),
        ("pyo.Sig(float('nan'))", "1.0", 0.1),
        ("pyo.Sig(0.5)", "pyo.Sig(float('nan'))", 0.1),
        ("pyo.Sig(0.5)", "pyo.Sig(float('inf'))", 0.1),
        ("pyo.Sig(0.5)", "pyo.Sig(1e20)", 0.1),
        ("pyo.Sig(0.5)", "float('nan')", 0.1),
        ("pyo.Sig(0.5)", "float('inf')", 0.1),
    ],
)
def test_pvbuffer_bounds_and_nonfinite(index_expr, pitch_expr, length):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
pvb = pyo.PVBuffer(pva, index={index_expr}, pitch={pitch_expr}, length={length})
out = pyo.PVSynth(pvb).out()
""",
        dur=0.15,
    )


# --- PVTranspose ---

@pytest.mark.parametrize(
    "transpo_expr",
    [
        "-2.0",
        "pyo.Sig(-2.0)",
        "float('nan')",
        "pyo.Sig(float('nan'))",
        "float('inf')",
        "pyo.Sig(float('inf'))",
        "1e20",
        "pyo.Sig(1e20)",
    ],
)
def test_pvtranspose_bounds_and_nonfinite(transpo_expr):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
pvt = pyo.PVTranspose(pva, transpo={transpo_expr})
out = pyo.PVSynth(pvt).out()
""",
        dur=0.05,
    )


# --- PVAmpMod ---

@pytest.mark.parametrize(
    "basefreq_expr,spread_expr",
    [
        ("10.0", "200.0"),
        ("pyo.Sig(10.0)", "200.0"),
        ("10.0", "pyo.Sig(200.0)"),
        ("pyo.Sig(10.0)", "pyo.Sig(200.0)"),
        ("float('nan')", "0.0"),
        ("pyo.Sig(float('nan'))", "0.0"),
        ("10.0", "pyo.Sig(float('nan'))"),
        ("pyo.Sig(float('inf'))", "pyo.Sig(float('inf'))"),
        ("-500.0", "10.0"),
        ("0.0", "200.0"),
    ],
)
def test_pvampmod_wrap_and_nonfinite(basefreq_expr, spread_expr):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
pvm = pyo.PVAmpMod(pva, basefreq={basefreq_expr}, spread={spread_expr})
out = pyo.PVSynth(pvm).out()
""",
        dur=0.05,
        timeout=5,
    )


# --- PVFreqMod ---

@pytest.mark.parametrize(
    "basefreq_expr,spread_expr,depth_expr",
    [
        ("10.0", "200.0", "0.5"),
        ("pyo.Sig(10.0)", "200.0", "0.5"),
        ("10.0", "pyo.Sig(200.0)", "0.5"),
        ("pyo.Sig(10.0)", "pyo.Sig(200.0)", "pyo.Sig(0.5)"),
        ("float('nan')", "0.0", "0.5"),
        ("pyo.Sig(float('nan'))", "0.0", "0.5"),
        ("10.0", "pyo.Sig(float('nan'))", "0.5"),
        ("10.0", "0.0", "pyo.Sig(float('nan'))"),
        ("pyo.Sig(float('inf'))", "pyo.Sig(float('inf'))", "0.5"),
        ("0.0", "200.0", "0.5"),
    ],
)
def test_pvfreqmod_wrap_and_nonfinite(basefreq_expr, spread_expr, depth_expr):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
pvm = pyo.PVFreqMod(pva, basefreq={basefreq_expr}, spread={spread_expr}, depth={depth_expr})
out = pyo.PVSynth(pvm).out()
""",
        dur=0.05,
        timeout=5,
    )


# --- PVAddSynth ---

@pytest.mark.parametrize(
    "pitch_expr,first",
    [
        ("float('inf')", 0),
        ("float('-inf')", 0),
        ("float('nan')", 0),
        ("1e20", 0),
        ("pyo.Sig(float('inf'))", 0),
        ("pyo.Sig(float('-inf'))", 0),
        ("pyo.Sig(float('nan'))", 0),
        ("pyo.Sig(1e20)", 0),
        ("1.0", -5),
    ],
)
def test_pvaddsynth_wrap_and_nonfinite(pitch_expr, first):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
out = pyo.PVAddSynth(pva, pitch={pitch_expr}, num=16, first={first}).out()
""",
        dur=0.05,
        timeout=5,
    )


# --- PVDelay ---

@pytest.mark.parametrize(
    "mode,maxdelay,del_init,feed_init",
    [
        (0, 0.0001, "[0.0]*128", "[0.0]*128"),
        (1, 0.0001, "[0.0]*16", "[0.0]*16"),
        (0, 0.2, "[float('nan')]*128", "[float('nan')]*128"),
        (0, 0.2, "[float('inf'), float('-inf'), -5.0, 1e20]*32", "[float('inf'), -5.0, 5.0, float('nan')]*32"),
        (1, 0.2, "[float('nan')]*16", "[float('nan')]*16"),
        (1, 0.2, "[1e20, -1e20, float('inf'), float('-inf')]*4", "[2.0, -2.0, float('nan'), 0.5]*4"),
    ],
)
def test_pvdelay_bounds_and_nonfinite(mode, maxdelay, del_init, feed_init):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
dt = pyo.DataTable(len({del_init}), init={del_init})
ft = pyo.DataTable(len({feed_init}), init={feed_init})
pvd = pyo.PVDelay(pva, dt, ft, maxdelay={maxdelay}, mode={mode})
out = pyo.PVSynth(pvd).out()
""",
        dur=0.1,
    )


# --- PVFilter ---

@pytest.mark.parametrize(
    "mode,tsize,gain_expr",
    [
        (0, 16, "float('nan')"),
        (0, 16, "pyo.Sig(float('nan'))"),
        (1, 1, "1.0"),
        (1, 16, "pyo.Sig(float('nan'))"),
        (1, 129, "1.0"),
    ],
)
def test_pvfilter_bounds_and_nonfinite(mode, tsize, gain_expr):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
dt = pyo.DataTable({tsize}, init=[0.5]*{tsize})
pvf = pyo.PVFilter(pva, dt, gain={gain_expr}, mode={mode})
out = pyo.PVSynth(pvf).out()
""",
        dur=0.05,
    )


# --- PVShift ---

@pytest.mark.parametrize(
    "shift_expr",
    [
        "1e30",
        "-1e30",
        "float('nan')",
        "float('inf')",
        "pyo.Sig(1e30)",
        "pyo.Sig(-1e30)",
        "pyo.Sig(float('nan'))",
        "pyo.Sig(float('inf'))",
    ],
)
def test_pvshift_nonfinite_and_huge(shift_expr):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
pvs = pyo.PVShift(pva, shift={shift_expr})
out = pyo.PVSynth(pvs).out()
""",
        dur=0.05,
    )


# --- PVBufLoops & PVBufTabLoops ---

@pytest.mark.parametrize(
    "low_expr,high_expr,length",
    [
        ("pyo.Sig(float('nan'))", "1.0", 0.05),
        ("1.0", "pyo.Sig(float('inf'))", 0.05),
        ("1.0", "1.0", 0.0001),
    ],
)
def test_pvbufloops_bounds_and_nonfinite(low_expr, high_expr, length):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
pvb = pyo.PVBufLoops(pva, low={low_expr}, high={high_expr}, length={length})
out = pyo.PVSynth(pvb).out()
""",
        dur=0.1,
    )


@pytest.mark.parametrize(
    "init_expr,length",
    [
        ("[float('nan')]*128", 0.05),
        ("[float('inf'), float('-inf')]*64", 0.05),
        ("[1.0]*128", 0.0001),
    ],
)
def test_pvbuftabloops_bounds_and_nonfinite(init_expr, length):
    _render_and_check(
        f"""
pva = pyo.PVAnal(pyo.Sine(440), size=256, overlaps=2)
dt = pyo.DataTable(128, init={init_expr})
pvb = pyo.PVBufTabLoops(pva, dt, length={length})
out = pyo.PVSynth(pvb).out()
""",
        dur=0.1,
    )
