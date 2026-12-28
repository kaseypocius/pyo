"""Ordinary PCM playback through the manual server, without a sound device."""
import gc
import wave

import numpy as np
import pytest
import pyo


def write_pcm(path, samples, rate=48000):
    with wave.open(str(path), "wb") as f:
        f.setparams((samples.shape[1], 2, rate, len(samples), "NONE", ""))
        f.writeframes(samples.astype("<i2").tobytes())
    return str(path)


def capture(server, player, blocks, change=None):
    """Record native-precision samples and first trigger stream, before DAC gain."""
    size = server.getBufferSize()
    audio = pyo.NewTable(length=size * blocks / server.getSamplingRate(), chnls=len(player))
    trig = pyo.NewTable(length=size * blocks / server.getSamplingRate())
    recorders = [pyo.TableRec(player, audio).play(), pyo.TableRec(player["trig"][0], trig).play()]
    for i in range(blocks):
        if change:
            change(player, i)
        server.process()
    dtype = np.float32 if pyo.getPrecision() == 32 else np.float64
    data = np.array(audio.getTable(all=True) + [trig.getTable()], dtype=dtype)
    assert data.shape == (len(player) + 1, blocks * size)
    assert np.isfinite(data).all()
    return data


@pytest.mark.parametrize("channels", [50, 64])
@pytest.mark.parametrize("block", [32, 64, 128, 256, 512, 1024])
def test_loop_and_eof(tmp_path, channels, block):
    source = np.zeros((2 * block, channels), dtype=int)
    source[np.arange(channels), np.arange(channels)] = np.arange(channels) + 100
    path = write_pcm(tmp_path / "impulses.wav", source)
    server = pyo.Server(sr=48000, buffersize=block, nchnls=channels, audio="manual").boot()
    server.start()
    try:
        for loop in (True, False):
            player = pyo.SfPlayer(path, loop=loop, mul=0.5)
            data = capture(server, player, 4)
            expected = source.T / 65536
            np.testing.assert_array_equal(data[:-1, :2 * block], expected)
            np.testing.assert_array_equal(data[:-1, 2 * block:], expected if loop else 0)
            np.testing.assert_array_equal(np.flatnonzero(data[-1]), [block, 3 * block] if loop else [block])
            del player
            gc.collect()
    finally:
        server.stop()
        server.shutdown()


def test_replace_restart_and_short_file(tmp_path):
    for channels in (2, 64, 50, 2):
        server = pyo.Server(sr=48000, buffersize=128, nchnls=channels, audio="manual").boot()
        server.start()
        try:
            ramp = np.arange(1024)[:, None] + np.arange(channels)
            path = write_pcm(tmp_path / "ramp.wav", ramp)
            short = write_pcm(tmp_path / "short.wav", -ramp[:37])
            player = pyo.SfPlayer(path, loop=True)
            for _ in range(2):
                player.setPath(path)
                player.speed = 0.5
                player.play()
                forward = capture(server, player, 2)
                np.testing.assert_array_equal(forward[:-1] * 32768,
                                              np.arange(channels)[:, None] + np.arange(256) / 2)
                player.speed = -1
                player.play()
                reverse = capture(server, player, 1)
                np.testing.assert_array_equal(reverse[:-1] * 32768, ramp[-2:-130:-1].T)
                player.stop()
                server.process()
                player.setPath(short)
                player.speed = 1
                player.loop = False
                player.play()
                data = capture(server, player, 3)
                np.testing.assert_array_equal(data[:-1, :37] * 32768, -ramp[:37].T)
                np.testing.assert_array_equal(data[:-1, 37:], 0)
                player.loop = True
            del player
            gc.collect()
        finally:
            server.stop()
            server.shutdown()


def test_signal_speed_and_short_loop_padding(tmp_path):
    channels = 8
    source = np.arange(2048)[:, None] + np.arange(channels)
    normal = write_pcm(tmp_path / "normal.wav", source)
    short = write_pcm(tmp_path / "loop.wav", source[:37])
    server = pyo.Server(sr=48000, buffersize=128, nchnls=channels, audio="manual").boot()
    server.start()
    try:
        speed = pyo.Sig(2)
        player = pyo.SfPlayer(normal, speed=speed, loop=True)
        fast = capture(server, player, 1)
        np.testing.assert_array_equal(fast[:-1] * 32768, source[:256:2].T)
        speed.value = 0
        np.testing.assert_array_equal(capture(server, player, 1)[:-1], 0)
        speed.value = 1
        player.setPath(short)
        loop = capture(server, player, 1)
        # SfPlayer makes one wrap read, then pads a short read with silence.
        np.testing.assert_array_equal(loop[:-1, :74] * 32768, np.tile(source[:37].T, 2))
        np.testing.assert_array_equal(loop[:-1, 74:], 0)
        np.testing.assert_array_equal(np.flatnonzero(loop[-1]), [0])
    finally:
        server.stop()
        server.shutdown()
