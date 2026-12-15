# SPDX-License-Identifier: MIT
# guidriver.uinput_input -- a virtual absolute pointer and keyboard through
# /dev/uinput, for Wayland sessions where XTest can't move the real cursor.
# The compositor sees a real input device, so the visible pointer moves and
# every window gets the events. Needs write access to /dev/uinput.
import fcntl
import os
import struct
import time

EV_SYN, EV_KEY, EV_ABS = 0x00, 0x01, 0x03
SYN_REPORT = 0
ABS_X, ABS_Y = 0x00, 0x01
BTN = {1: 0x110, 3: 0x111, 2: 0x112}            # X button number -> BTN_*

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_ABSBIT = 0x40045567
UI_DEV_SETUP = 0x405C5503
UI_ABS_SETUP = 0x401C5504
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
BUS_VIRTUAL = 0x06

# X keysym names (as xmouse uses them) -> Linux KEY_* codes.
_LETTERS = "qwertyuiop", "asdfghjkl", "zxcvbnm"
KEYS = {c: code for row, start in zip(_LETTERS, (16, 30, 44))
        for code, c in enumerate(row, start)}
KEYS.update({str(d): 2 + (d - 1) % 10 for d in range(1, 11)})
KEYS["0"] = 11
KEYS.update({
    "Escape": 1, "minus": 12, "equal": 13, "BackSpace": 14, "Tab": 15,
    "Return": 28, "Control_L": 29, "semicolon": 39, "apostrophe": 40,
    "Shift_L": 42, "comma": 51, "period": 52, "slash": 54, "Alt_L": 56,
    "space": 57, "Home": 102, "Up": 103, "Left": 105, "Right": 106,
    "End": 107, "Down": 108, "Delete": 111,
})
# Shifted characters xmouse types: the key under them on a US layout.
SHIFTED = {"quotedbl": "apostrophe", "underscore": "minus",
           "asterisk": "8", "plus": "equal", "parenleft": "9",
           "parenright": "0"}


class Device:
    """One virtual device: an absolute pointer over `width` x `height`."""

    def __init__(self, width, height, name=b"MCP+ virtual pointer"):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        self.width, self.height = width, height
        for ev in (EV_SYN, EV_KEY, EV_ABS):
            fcntl.ioctl(self.fd, UI_SET_EVBIT, ev)
        for code in set(BTN.values()) | set(KEYS.values()):
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, code)
        for axis, size in ((ABS_X, width), (ABS_Y, height)):
            fcntl.ioctl(self.fd, UI_SET_ABSBIT, axis)
            fcntl.ioctl(self.fd, UI_ABS_SETUP,
                        struct.pack("HxxIiiiii", axis, 0, 0, size - 1,
                                    0, 0, 0))
        setup = struct.pack("HHHH80sI", BUS_VIRTUAL, 0x1209, 0x4D50, 1,
                            name, 0)
        fcntl.ioctl(self.fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)
        # The compositor needs a moment to open the new device.
        time.sleep(0.5)

    def _emit(self, *events):
        data = b"".join(struct.pack("llHHi", 0, 0, t, c, v)
                        for t, c, v in events + ((EV_SYN, SYN_REPORT, 0),))
        os.write(self.fd, data)

    def move(self, x, y):
        self._emit((EV_ABS, ABS_X, int(round(x))),
                   (EV_ABS, ABS_Y, int(round(y))))

    def button(self, number, down):
        self._emit((EV_KEY, BTN[number], int(bool(down))))

    def key(self, keysym, down):
        name = SHIFTED.get(keysym, keysym)
        self._emit((EV_KEY, KEYS[name], int(bool(down))))

    def close(self):
        if self.fd is not None:
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
            os.close(self.fd)
            self.fd = None
