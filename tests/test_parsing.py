"""Offline tests: synthetic files and PTP payloads, no camera or real photos needed."""

import struct
import unittest

from canon_shuttercount.makernote import NotFound, counter_from_bytes
from canon_shuttercount.ptp import (
    EOS_EVENT_PROP_VALUE_CHANGED,
    PROP_SHUTTER_RELEASE_COUNTER,
    parse_eos_events,
    parse_release_counter,
)


def camera_info_block(count, prefix=b"\xbb\xbb", offset=0x0ACF, size=4608):
    block = bytearray(size)
    block[: len(prefix)] = prefix
    struct.pack_into("<I", block, offset, count)
    return bytes(block)


def tiff_with_makernote(block):
    """Little-endian TIFF: IFD0 -> Exif IFD -> MakerNote IFD -> tag 0x000d."""

    def ifd(entries):
        return struct.pack("<H", len(entries)) + b"".join(entries) + b"\0\0\0\0"

    ifd0_off = 8
    exif_off = ifd0_off + 2 + 12 + 4
    mn_off = exif_off + 2 + 12 + 4
    block_off = mn_off + 2 + 12 + 4
    mn = ifd([struct.pack("<HHII", 0x000D, 7, len(block), block_off)])
    exif = ifd([struct.pack("<HHII", 0x927C, 7, len(mn), mn_off)])
    ifd0 = ifd([struct.pack("<HHII", 0x8769, 4, 1, exif_off)])
    return b"II*\0" + struct.pack("<I", ifd0_off) + ifd0 + exif + mn + block


def jpeg_with(tiff):
    app1 = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xda\0\2" + b"\xff\xd9"


class PhotoCounterTests(unittest.TestCase):
    def test_r100_jpeg(self):
        c = counter_from_bytes(jpeg_with(tiff_with_makernote(camera_info_block(21384))))
        self.assertEqual((c.count, c.layout), (21384, "EOS R100"))

    def test_r10_layout(self):
        block = camera_info_block(19140, prefix=b"\xbb\xcc", offset=0x0C93)
        self.assertEqual(counter_from_bytes(jpeg_with(tiff_with_makernote(block))).count, 19140)

    def test_cr3_scan(self):
        # In CR3 the maker note is stored as its own TIFF whose first IFD holds tag 0x000d.
        block = camera_info_block(5055)
        mn_tiff = b"II*\0" + struct.pack("<IH", 8, 1) + struct.pack("<HHII", 0x000D, 7, len(block), 26)
        mn_tiff += b"\0\0\0\0" + block
        fake_cr3 = b"\0\0\0\x18ftypcrx " + b"\0" * 100 + mn_tiff
        self.assertEqual(counter_from_bytes(fake_cr3).count, 5055)

    def test_unknown_layout_refused(self):
        block = camera_info_block(1234, prefix=b"\xaa\xaa")
        with self.assertRaises(NotFound):
            counter_from_bytes(jpeg_with(tiff_with_makernote(block)))

    def test_placeholder_refused(self):
        with self.assertRaises(NotFound):
            counter_from_bytes(jpeg_with(tiff_with_makernote(camera_info_block(0xFFFFFFFF))))

    def test_not_a_photo(self):
        with self.assertRaises(NotFound):
            counter_from_bytes(b"hello world")


class ReleaseCounterTests(unittest.TestCase):
    R100_BYTES = bytes.fromhex("10000000 01000000 f0550000 f0550000")

    def test_r100_value(self):
        rc = parse_release_counter(self.R100_BYTES)
        self.assertEqual(rc.words, (16, 1, 22000, 22000))
        self.assertEqual(rc.total_rounded, 22000)

    def test_odd_layout_refused(self):
        self.assertIsNone(parse_release_counter(struct.pack("<4I", 16, 1, 22001, 22000)))
        self.assertIsNone(parse_release_counter(b"\x10\0\0\0"))

    def test_event_stream(self):
        rec = struct.pack("<III", 8 + 4 + 16, EOS_EVENT_PROP_VALUE_CHANGED, PROP_SHUTTER_RELEASE_COUNTER)
        stream = rec + self.R100_BYTES + struct.pack("<II", 8, 0)
        events = list(parse_eos_events(stream))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][0], EOS_EVENT_PROP_VALUE_CHANGED)


if __name__ == "__main__":
    unittest.main()


class FakeDev:
    def __init__(self, bus, address, pid):
        self.bus, self.address, self.idProduct = bus, address, pid


class CameraChoice(unittest.TestCase):
    R100 = FakeDev(2, 3, 0x3312)
    OTHER = FakeDev(2, 5, 0x32E1)

    def test_prefers_r100_when_several(self):
        from canon_shuttercount.ptp import choose_camera

        self.assertIs(choose_camera([self.OTHER, self.R100]), self.R100)

    def test_single_camera_any_model(self):
        from canon_shuttercount.ptp import choose_camera

        self.assertIs(choose_camera([self.OTHER]), self.OTHER)

    def test_explicit_device(self):
        from canon_shuttercount.ptp import choose_camera

        for spec in ("2:5", "002:005", "usb:002,005"):
            self.assertIs(choose_camera([self.R100, self.OTHER], spec), self.OTHER)
        with self.assertRaises(LookupError):
            choose_camera([self.R100], "1:9")
        with self.assertRaises(ValueError):
            choose_camera([self.R100], "camera")

    def test_ambiguous_refused(self):
        from canon_shuttercount.ptp import choose_camera

        with self.assertRaises(LookupError):
            choose_camera([self.R100, FakeDev(2, 7, 0x3312)])


class Options(unittest.TestCase):
    def run_main(self, argv):
        from unittest import mock

        from canon_shuttercount import cli

        seen = []
        with mock.patch.object(cli, "cmd_camera", lambda a: seen.append(a) or 0):
            cli.main(argv)
        return seen[0]

    def test_options_before_or_after_subcommand(self):
        for argv in (["-v", "--device", "2:5", "camera"], ["camera", "-v", "--device", "2:5"]):
            a = self.run_main(argv)
            self.assertTrue(a.verbose)
            self.assertEqual(a.device, "2:5")


class OlderBodyCounter(unittest.TestCase):
    def event(self, prop, payload):
        body = struct.pack("<I", prop) + payload
        return struct.pack("<II", 8 + len(body), EOS_EVENT_PROP_VALUE_CHANGED) + body

    def test_d1ac_exact(self):
        from canon_shuttercount.ptp import scan_counter_events

        data = self.event(0xD1AB, b"\0" * 4) + self.event(0xD1AC, bytes.fromhex("067c0000"))
        data += struct.pack("<II", 8, 0)
        self.assertEqual(scan_counter_events(data), (None, 31750))

    def test_d1ac_placeholder_and_odd_size_ignored(self):
        from canon_shuttercount.ptp import scan_counter_events

        self.assertEqual(scan_counter_events(self.event(0xD1AC, b"\0" * 4)), (None, None))
        self.assertEqual(scan_counter_events(self.event(0xD1AC, b"\1" * 8)), (None, None))
