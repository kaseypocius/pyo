import math
import os
import struct
import subprocess
import sys
import tempfile
import wave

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


def _write_pcm16_wav(path, frames=4096, sr=44100, nch=1):
    with wave.open(path, "wb") as w:
        w.setnchannels(nch)
        w.setsampwidth(2)
        w.setframerate(sr)
        samples = [
            int(12000.0 * math.sin(2.0 * math.pi * 440.0 * i / sr))
            for i in range(frames)
            for _ in range(nch)
        ]
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def _render_and_check(code_body, nchnls=1, dur=0.08, sr=44100, buffersize=256, timeout=8):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = tf.name
    try:
        import pyo

        mod = "pyo64" if pyo.getPrecision() == 64 else "pyo"
        script = f"""
import {mod} as pyo
s = pyo.Server(audio='offline', nchnls={nchnls}, sr={sr}, buffersize={buffersize}).boot()
s.recordOptions(dur={dur}, filename={wav_path!r}, fileformat=0, sampletype=3)
{code_body}
s.start()
"""
        r = subprocess.run(
            [sys.executable, "-c", script],
            cwd="/tmp",
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        assert r.returncode == 0, f"Render failed (rc={r.returncode}):\n{r.stderr}"
        nch, out_sr, samples = _read_wav_f32(wav_path)
        assert nch == nchnls and out_sr == sr
        assert len(samples) > 0
        assert all(math.isfinite(x) for x in samples), "Non-finite output sample detected"
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


# --- SfPlayer ---

@pytest.mark.parametrize(
    "speed_expr,loop,frames",
    [
        ("pyo.Sig(float('nan'))", True, 4096),
        ("pyo.Sig(float('inf'))", True, 4096),
        ("pyo.Sig(float('-inf'))", True, 4096),
        ("pyo.Sig(1e12)", True, 4096),
        ("pyo.Sig(-1e12)", True, 4096),
        ("pyo.Sig(1e12)", False, 4096),
        ("pyo.Sig(500.0)", True, 128),
        ("pyo.Sig(-500.0)", True, 128),
        ("pyo.Sig(500.0)", False, 128),
    ],
)
def test_sfplayer_speed_and_vla_bounds(speed_expr, loop, frames):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        src = tf.name
    try:
        _write_pcm16_wav(src, frames=frames, sr=44100, nch=1)
        _render_and_check(
            f"out = pyo.SfPlayer({src!r}, speed={speed_expr}, loop={loop}).out()",
            nchnls=1,
            dur=0.05,
        )
    finally:
        if os.path.exists(src):
            os.remove(src)


# --- Switch ---

@pytest.mark.parametrize(
    "voice_expr,outs",
    [
        ("pyo.Sig(float('nan'))", 2),
        ("pyo.Sig(float('nan'))", 4),
        ("float('nan')", 2),
        ("pyo.Sig(float('inf'))", 2),
        ("pyo.Sig(float('-inf'))", 2),
    ],
)
def test_switch_nonfinite_voice(voice_expr, outs):
    _render_and_check(
        f"out = pyo.Switch(pyo.Sine(440), outs={outs}, voice={voice_expr}).out()",
        nchnls=outs,
        dur=0.05,
    )


# --- Selector ---

@pytest.mark.parametrize(
    "voice_expr,mode",
    [
        ("pyo.Sig(float('nan'))", 0),
        ("pyo.Sig(float('nan'))", 1),
        ("float('nan')", 0),
        ("float('nan')", 1),
        ("pyo.Sig(float('inf'))", 0),
        ("pyo.Sig(float('-inf'))", 1),
    ],
)
def test_selector_nonfinite_voice(voice_expr, mode):
    _render_and_check(
        f"""
sel = pyo.Selector([pyo.Sine(220), pyo.Sine(440)], voice={voice_expr})
sel.setMode({mode})
out = sel.out()
""",
        nchnls=1,
        dur=0.05,
    )


# --- TableMorph ---

@pytest.mark.parametrize(
    "input_expr",
    [
        "pyo.Sig(float('nan'))",
        "pyo.Sig(float('inf'))",
        "pyo.Sig(float('-inf'))",
        "pyo.Sig(1.0)",
        "pyo.Sig(0.9999999)",
    ],
)
def test_tablemorph_nonfinite_and_endpoint(input_expr):
    _render_and_check(
        f"""
t1, t2 = pyo.HarmTable([1]), pyo.HarmTable([0, 1])
out_t = pyo.NewTable(length=8192/44100)
m = pyo.TableMorph({input_expr}, out_t, [t1, t2])
out = pyo.Osc(out_t, freq=440).out()
""",
        nchnls=1,
        dur=0.05,
    )


# --- Waveguide ---

@pytest.mark.parametrize(
    "freq_expr,dur_expr",
    [
        ("pyo.Sig(float('nan'))", "1.0"),
        ("pyo.Sig(float('nan'))", "pyo.Sig(1.0)"),
        ("pyo.Sig(float('inf'))", "1.0"),
        ("pyo.Sig(-100.0)", "1.0"),
        ("220.0", "pyo.Sig(float('nan'))"),
        ("pyo.Sig(220.0)", "pyo.Sig(float('nan'))"),
        ("220.0", "float('nan')"),
        ("pyo.Sig(220.0)", "float('nan')"),
    ],
)
def test_waveguide_nonfinite_freq_and_dur(freq_expr, dur_expr):
    _render_and_check(
        f"out = pyo.Waveguide(pyo.Sine(440), freq={freq_expr}, dur={dur_expr}).out()",
        nchnls=1,
        dur=0.05,
    )
