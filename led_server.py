#!/usr/bin/env python3
"""
led_server.py
=============

LED output process for vision_voice_tree.py.

tree.py sends each LED frame to the tree one bit at a time from Python
(GPIO12/25 aren't hardware SPI pins). Doing that inside the main tree
process kept Python's global interpreter lock (GIL) busy most of the time,
so the microphone callback couldn't run in time and PortAudio reported
"input overflow", losing audio. Here the bit-banging has its own process
and its own GIL.

Protocol: frames arrive on stdin, `pixels * 3` bytes each (R, G, B, 0-255,
in LED order). If several frames are waiting, only the newest is shown.
End of input (the tree closed the pipe or died) turns the LEDs off and exits.

It uses gpiozero's native lgpio pin backend, which is much cheaper per
GPIO write than the RPi.GPIO compatibility layer tree.py selects, and falls
back to that layer if lgpio isn't available.

Run by vision_voice_tree.py; not meant to be started by hand.
"""

import argparse
import os
import select
import sys


def read_exact(fd: int, n: int):
    """n bytes from fd, or None at end of input."""
    buf = b""
    while len(buf) < n:
        chunk = os.read(fd, n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def use_lgpio() -> None:
    """Swap tree.py's RPi.GPIO pin factory for the native lgpio one."""
    from gpiozero import Device
    try:
        from gpiozero.pins.lgpio import LGPIOFactory
        old = Device.pin_factory
        Device.pin_factory = LGPIOFactory()
        try:
            old.close()
        except Exception:
            pass
    except Exception as e:
        print(f"led_server: lgpio pin factory unavailable ({e}); using RPi.GPIO",
              file=sys.stderr, flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    p.add_argument("--brightness", type=float, default=0.1)
    p.add_argument("--pixels", type=int, default=25)
    p.add_argument("--factory", choices=["lgpio", "rpigpio"], default="lgpio")
    args = p.parse_args()

    import tree                      # selects the RPi.GPIO pin factory on import
    if args.factory == "lgpio":
        use_lgpio()
    leds = tree.RGBXmasTree(pixels=args.pixels, brightness=args.brightness)

    size = args.pixels * 3
    fd = sys.stdin.buffer.fileno()
    try:
        while True:
            frame = read_exact(fd, size)
            # Skip to the newest frame if the tree got ahead of us.
            while frame is not None and select.select([fd], [], [], 0)[0]:
                frame = read_exact(fd, size)
            if frame is None:
                break
            leds.value = tuple((frame[i] / 255, frame[i + 1] / 255, frame[i + 2] / 255)
                               for i in range(0, size, 3))
    except KeyboardInterrupt:
        pass
    finally:
        try:
            leds.off()
            leds.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
