"""Minimal read-only PTP-over-USB client for Canon EOS cameras (pyusb).

Only standard PTP read operations plus Canon's event-polling handshake are
used. The tool never sends commands that change settings, take pictures,
or write to the card.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field

import usb.core
import usb.util

TRACE = os.environ.get("SHUTTERCOUNT_TRACE")  # set to log every PTP command, with timestamps, to stderr


def _trace(msg):
    if TRACE:
        import sys
        import time
        t = time.time()
        print(f"{time.strftime('%H:%M:%S', time.localtime(t))}.{int(t % 1 * 1000):03d} ptp {msg}", file=sys.stderr)


CANON_VENDOR_ID = 0x04A9
R100_PRODUCT_ID = 0x3312

# container types
CMD, DATA, RESP, EVENT = 1, 2, 3, 4

# standard operations
OP_GET_DEVICE_INFO = 0x1001
OP_OPEN_SESSION = 0x1002
OP_CLOSE_SESSION = 0x1003
OP_GET_STORAGE_IDS = 0x1004
OP_GET_OBJECT_HANDLES = 0x1007
OP_GET_OBJECT_INFO = 0x1008
OP_GET_OBJECT = 0x1009
OP_GET_PARTIAL_OBJECT = 0x101B

# Canon EOS operations (the same handshake libgphoto2 performs on connect)
OP_EOS_SET_REMOTE_MODE = 0x9114
OP_EOS_SET_EVENT_MODE = 0x9115
OP_EOS_GET_EVENT = 0x9116

RC_OK = 0x2001
RC_SESSION_ALREADY_OPEN = 0x201E

EOS_EVENT_PROP_VALUE_CHANGED = 0xC189
PROP_SHUTTER_RELEASE_COUNTER = 0xD167
PROP_SHUTTER_COUNTER = 0xD1AC  # older EOS DSLRs, e.g. 2000D: one exact u32

FORMAT_JPEG = 0x3801


class PTPError(Exception):
    pass


@dataclass
class DeviceInfo:
    manufacturer: str
    model: str
    version: str
    serial: str
    operations: set = field(default_factory=set)


def _ptp_string(buf: bytes, pos: int):
    n = buf[pos]
    pos += 1
    if n == 0:
        return "", pos
    s = buf[pos : pos + 2 * n].decode("utf-16-le", errors="replace").rstrip("\0")
    return s, pos + 2 * n


def _u16_array(buf: bytes, pos: int):
    (n,) = struct.unpack_from("<I", buf, pos)
    pos += 4
    vals = struct.unpack_from(f"<{n}H", buf, pos)
    return set(vals), pos + 2 * n


def parse_device_info(buf: bytes) -> DeviceInfo:
    pos = 2 + 4 + 2  # standard version, vendor ext id, vendor ext version
    _, pos = _ptp_string(buf, pos)  # vendor extension description
    pos += 2  # functional mode
    ops, pos = _u16_array(buf, pos)
    for _ in range(4):  # events, device props, capture formats, image formats
        _, pos = _u16_array(buf, pos)
    manu, pos = _ptp_string(buf, pos)
    model, pos = _ptp_string(buf, pos)
    ver, pos = _ptp_string(buf, pos)
    serial, pos = _ptp_string(buf, pos)
    return DeviceInfo(manu, model, ver, serial, ops)


def parse_object_info(buf: bytes) -> dict:
    storage, fmt, _prot, size = struct.unpack_from("<IHHI", buf, 0)
    pos = 52  # fixed-size part of ObjectInfo
    name, pos = _ptp_string(buf, pos)
    return {"storage": storage, "format": fmt, "size": size, "filename": name}


def parse_eos_events(buf: bytes):
    """Yield (event_type, payload) records from a Canon GetEvent data block."""
    pos = 0
    while pos + 8 <= len(buf):
        size, etype = struct.unpack_from("<II", buf, pos)
        if size < 8 or etype == 0:
            break
        yield etype, buf[pos + 8 : pos + size]
        pos += size


def scan_counter_events(data: bytes):
    """Find the 0xD167 and 0xD1AC counters in one GetEvent data block."""
    rounded = exact = None
    for etype, payload in parse_eos_events(data):
        if etype != EOS_EVENT_PROP_VALUE_CHANGED or len(payload) < 4:
            continue
        (prop,) = struct.unpack_from("<I", payload, 0)
        if prop == PROP_SHUTTER_RELEASE_COUNTER:
            rounded = parse_release_counter(payload[4:]) or rounded
        elif prop == PROP_SHUTTER_COUNTER and len(payload) == 8:
            (value,) = struct.unpack_from("<I", payload, 4)
            if value not in (0, 0xFFFFFFFF):
                exact = value
    return rounded, exact


@dataclass
class ReleaseCounter:
    """Canon's own counter (property 0xD167): four LE u32 words.

    Observed layout: [16, 1, <counter A>, <counter B>]; both counters are
    reported in whole thousands. Meaning per DigitalN/Open-Shutter-Count:
    A = mechanical shutter, B = all exposures, rounded up.
    """

    words: tuple

    @property
    def total_rounded(self) -> int:
        return self.words[3]

    @property
    def mechanical_rounded(self) -> int:
        return self.words[2]


def parse_release_counter(payload: bytes) -> ReleaseCounter | None:
    if len(payload) < 16:
        return None
    words = struct.unpack_from("<4I", payload, 0)
    if words[0] != 16 or words[2] % 1000 or words[3] % 1000:
        return None  # unknown layout: refuse to guess
    return ReleaseCounter(words)


class Camera:
    def __init__(self, dev):
        self.dev = dev
        self.tid = 0
        self.session_open = False
        intf = self._find_ptp_interface()
        self.intf = intf
        if dev.is_kernel_driver_active(intf.bInterfaceNumber):
            dev.detach_kernel_driver(intf.bInterfaceNumber)
        usb.util.claim_interface(dev, intf)

        def ep(direction, kind):
            return usb.util.find_descriptor(
                intf,
                custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == direction
                and usb.util.endpoint_type(e.bmAttributes) == kind,
            )

        self.ep_out = ep(usb.util.ENDPOINT_OUT, usb.util.ENDPOINT_TYPE_BULK)
        self.ep_in = ep(usb.util.ENDPOINT_IN, usb.util.ENDPOINT_TYPE_BULK)
        if not (self.ep_in and self.ep_out):
            raise PTPError("camera has no bulk endpoints")

    def _find_ptp_interface(self):
        for cfg in self.dev:
            for intf in cfg:
                if intf.bInterfaceClass == 6:  # Still Image
                    return intf
        raise PTPError("no PTP (still image) interface on this device")

    # --- transport ---

    def _send(self, ctype, code, params=(), payload=b""):
        body = struct.pack(f"<{len(params)}I", *params) if ctype == CMD else payload
        hdr = struct.pack("<IHHI", 12 + len(body), ctype, code, self.tid)
        self.ep_out.write(hdr + body, timeout=10000)

    def _read_container(self, timeout=10000):
        buf = bytearray()
        while len(buf) < 12:
            chunk = self.ep_in.read(1 << 20, timeout=timeout)
            buf += chunk
        length, ctype, code, tid = struct.unpack_from("<IHHI", buf, 0)
        while len(buf) < length:
            buf += self.ep_in.read(1 << 20, timeout=timeout)
        return ctype, code, bytes(buf[12:length])

    def transaction(self, code, params=(), timeout=10000):
        self.tid += 1
        _trace(f"-> {code:#06x} {' '.join(f'{p:#x}' for p in params)}")
        try:
            self._send(CMD, code, params)
            data = b""
            while True:
                ctype, rcode, body = self._read_container(timeout)
                if ctype == DATA:
                    data = body
                elif ctype == RESP:
                    _trace(f"<- {code:#06x} rc={rcode:#06x} {len(data)} bytes")
                    return rcode, data
        except usb.core.USBError as e:
            _trace(f"!! {code:#06x} {e}")
            raise

    def call(self, code, params=(), timeout=10000) -> bytes:
        rc, data = self.transaction(code, params, timeout)
        if rc != RC_OK:
            raise PTPError(f"operation {code:#06x} failed with response {rc:#06x}")
        return data

    # --- session ---

    def open(self):
        self.tid = -1  # OpenSession uses transaction id 0
        rc, _ = self.transaction(OP_OPEN_SESSION, (1,))
        if rc not in (RC_OK, RC_SESSION_ALREADY_OPEN):
            raise PTPError(f"OpenSession failed ({rc:#06x})")
        self.session_open = True

    def close(self):
        try:
            if self.session_open:
                self.transaction(OP_CLOSE_SESSION)
        except Exception:
            pass
        finally:
            self.session_open = False
            usb.util.release_interface(self.dev, self.intf)
            usb.util.dispose_resources(self.dev)

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    # --- queries ---

    def device_info(self) -> DeviceInfo:
        return parse_device_info(self.call(OP_GET_DEVICE_INFO))

    def counters(self) -> tuple[ReleaseCounter | None, int | None]:
        """Read Canon's own counters through the EOS event channel.

        Returns (0xD167 rounded counter, 0xD1AC exact counter); either may be None.
        Newer bodies (R100) send 0xD167; older DSLRs (2000D) send 0xD1AC.
        This is the same remote/event-mode handshake libgphoto2 does whenever it
        connects to an EOS body; both modes are switched back off afterwards.
        """
        self.call(OP_EOS_SET_REMOTE_MODE, (1,))
        self.call(OP_EOS_SET_EVENT_MODE, (1,))
        try:
            rounded = exact = None
            for _ in range(5):  # the first GetEvent dumps every property
                data = self.call(OP_EOS_GET_EVENT)
                r, e = scan_counter_events(data)
                rounded, exact = r or rounded, e if e is not None else exact
                if rounded or exact is not None or not data:
                    break
            return rounded, exact
        finally:
            for op in (OP_EOS_SET_EVENT_MODE, OP_EOS_SET_REMOTE_MODE):
                try:
                    self.transaction(op, (0,))
                except Exception:
                    pass

    def release_counter(self) -> ReleaseCounter | None:
        return self.counters()[0]

    def storage_ids(self):
        data = self.call(OP_GET_STORAGE_IDS)
        (n,) = struct.unpack_from("<I", data, 0)
        return list(struct.unpack_from(f"<{n}I", data, 4))

    def object_handles(self, storage=0xFFFFFFFF, fmt=0):
        data = self.call(OP_GET_OBJECT_HANDLES, (storage, fmt, 0), timeout=60000)
        (n,) = struct.unpack_from("<I", data, 0)
        return list(struct.unpack_from(f"<{n}I", data, 4))

    def object_info(self, handle) -> dict:
        return parse_object_info(self.call(OP_GET_OBJECT_INFO, (handle,)))

    def read_object_head(self, handle, length) -> bytes:
        """Read the first `length` bytes of a file, kept in memory only."""
        return self.call(OP_GET_PARTIAL_OBJECT, (handle, 0, length), timeout=60000)

    def read_object(self, handle) -> bytes:
        return self.call(OP_GET_OBJECT, (handle,), timeout=120000)


def _backend():
    """Use the libusb named in SHUTTERCOUNT_LIBUSB (set by the AppImage), else pyusb's default."""
    path = os.environ.get("SHUTTERCOUNT_LIBUSB")
    if path and os.path.exists(path):
        import usb.backend.libusb1
        return usb.backend.libusb1.get_backend(find_library=lambda _name: path)
    return None


def find_cameras():
    """Return USB devices that look like Canon cameras with a PTP interface."""
    out = []
    for dev in usb.core.find(find_all=True, idVendor=CANON_VENDOR_ID, backend=_backend()):
        try:
            if any(i.bInterfaceClass == 6 for cfg in dev for i in cfg):
                out.append(dev)
        except usb.core.USBError:
            continue
    return out


def parse_device_spec(spec: str) -> tuple[int, int]:
    """Parse "2:5", "002:005" or gphoto2's "usb:002,005" into (bus, address)."""
    s = spec.strip().lower().removeprefix("usb:").replace(",", ":")
    try:
        bus, addr = (int(x, 10) for x in s.split(":"))
    except ValueError:
        raise ValueError(f"bad device {spec!r}; use BUS:ADDRESS, e.g. 2:5 or usb:002,005") from None
    return bus, addr


KNOWN_MODELS = {R100_PRODUCT_ID: "EOS R100", 0x32E1: "EOS 2000D"}


def model_guess(dev) -> str:
    """Model name from the USB product id, before the camera is opened."""
    return KNOWN_MODELS.get(dev.idProduct, "other Canon camera")


def describe(dev) -> str:
    return f"{dev.bus}:{dev.address}  (USB id 04a9:{dev.idProduct:04x}, {model_guess(dev)})"


def choose_camera(devs, spec: str | None = None):
    """Pick one camera: the one named by `spec`, else the only one, else the only R100."""
    if spec:
        want = parse_device_spec(spec)
        for d in devs:
            if (d.bus, d.address) == want:
                return d
        raise LookupError(f"no Canon camera at {want[0]}:{want[1]}")
    if len(devs) == 1:
        return devs[0]
    r100s = [d for d in devs if d.idProduct == R100_PRODUCT_ID]
    if len(r100s) == 1:
        return r100s[0]
    raise LookupError("more than one camera connected; choose one with --device")
