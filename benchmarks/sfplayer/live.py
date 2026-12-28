"""Opt-in audible PortAudio test. Check device routing and downstream gain first."""
import argparse
import tempfile
import time
from pathlib import Path

from bench import fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", type=int)
    parser.add_argument("channels", type=int, choices=[50, 64])
    parser.add_argument("block", type=int, choices=[64, 128, 256])
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--split", action="store_true")
    parser.add_argument("--double", action="store_true")
    args = parser.parse_args()
    if args.double:
        import pyo64 as pyo
    else:
        import pyo
    n = args.channels
    if pyo.pa_get_output_max_channels(args.device) < n:
        parser.error("device has too few output channels")
    width = 2 if args.split else n
    with tempfile.TemporaryDirectory() as tmp:
        files = [fixture(Path(tmp) / f"{i}.wav", width, 48000, 48000, i)
                 for i in range(0, n, width)]
        server = pyo.Server(sr=48000, buffersize=args.block, nchnls=n,
                            audio="portaudio", duplex=0)
        server.setOutputDevice(args.device)
        server.boot()
        try:
            if not server.getIsBooted():
                raise RuntimeError("boot failed")
            players = [pyo.SfPlayer(f, loop=True, mul=0.01).out(i * width)
                       for i, f in enumerate(files)]
            server.start()
            if not server.getIsStarted():
                raise RuntimeError("start failed")
            print("bits, rate, block, outputs, players", pyo.getPrecision(),
                  server.getSamplingRate(), server.getBufferSize(), server.getNchnls(),
                  len(players), flush=True)
            start = time.monotonic()
            while time.monotonic() - start < args.minutes * 60:
                time.sleep(1)
                if not server.getIsStarted():
                    raise RuntimeError("server stopped unexpectedly")
        finally:
            server.stop()
            time.sleep(0.25)
            server.shutdown()


if __name__ == "__main__":
    main()
