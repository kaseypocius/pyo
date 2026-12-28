"""Create native table references or compare an equivalent build with them."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests" / "pytests"))


def render(pyo, root):
    from test_sfplayer_playback import capture, write_pcm

    result = {}
    for ch in (2, 50, 64):
        t = np.arange(739)[:, None]
        c = np.arange(ch)
        impulse = (t == 2 * c) * 16000
        noise = np.random.default_rng(75).integers(-12000, 12001, (len(t), ch))
        tone = 12000 * np.sin(t * (c + 11) * 2 * np.pi / 739)
        cases = [
            ("impulse", impulse, 1, 1, True, 48000),
            ("tone", tone, 1, 2, True, 48000),
            ("reverse", noise, -0.75, 4, True, 48000),
            ("rate", tone, 1.25, 3, True, 44100),
            ("ramp", 10 * t + c, 0.5, 2, False, 48000),
            ("short", noise[:37], 1, 2, True, 48000),
            ("silence", impulse * 0, 1, 4, False, 48000),
            ("change", noise, 1, 2, True, 48000),
        ]
        server = pyo.Server(sr=48000, nchnls=ch, buffersize=128, audio="manual").boot()
        server.start()
        silent = write_pcm(root / "silence.wav", impulse * 0)

        def change(obj, block):
            if block == 3:
                obj.speed = -0.5
            if block == 6:
                obj.speed = 1
                obj.setPath(silent)

        for name, samples, speed, interp, loop, rate in cases:
            path = write_pcm(root / "sound.wav", samples, rate)
            player = pyo.SfPlayer(path, speed=speed, interp=interp, loop=loop, mul=0.625)
            data = capture(server, player, 16, change if name == "change" else None)
            if name == "change":
                assert not data[:-1, 768:].any()
            assert data[:-1].any() == (name != "silence")
            result[f"{ch}_{name}"] = data
            del player
        server.stop()
        server.shutdown()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--double", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.double:
        import pyo64 as pyo
    else:
        import pyo
    with tempfile.TemporaryDirectory() as tmp:
        data = render(pyo, Path(tmp))
    if args.write:
        np.savez(args.reference, **data)
        return
    report = {}
    with np.load(args.reference) as ref:
        assert set(ref) == set(data)
        for key, actual in data.items():
            expected = ref[key]
            assert expected.shape == actual.shape and expected.dtype == actual.dtype
            bits = "u%d" % actual.itemsize
            channels, frames = np.where(actual.view(bits) != expected.view(bits))
            delta = actual.astype(float) - expected
            report[key] = dict(samples=actual.size, bits=actual.itemsize * 8,
                               max_abs=float(abs(delta).max()), rms=float(np.sqrt(np.mean(delta**2))),
                               differing=len(frames), first=int(frames.min()) if len(frames) else None,
                               channels=np.unique(channels).tolist())
    output = json.dumps(report, indent=2)
    if args.report:
        args.report.write_text(output + "\n")
    else:
        print(output)
    if any(r["differing"] for r in report.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
