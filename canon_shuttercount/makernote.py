"""Read the exact shutter counter that Canon hides inside R100 photos.

The EOS R100 writes a private "CameraInfo" block into every photo's Canon
maker note (tag 0x000d). ExifTool does not decode it for this body, but the
block contains a little-endian u32 exposure counter at a fixed offset.

Format credit: 4eloveek/canon-r-shutter-checker (MIT), docs/FORMAT.md.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

CAMERA_INFO_TAG = 0x000D
MAKERNOTE_TAG = 0x927C
EXIF_IFD_TAG = 0x8769

# Known per-model layouts of the CameraInfo block.
#   prefix: first bytes of the block, used to recognise the layout
#   size:   expected block length
#   offset: offset of the u32 little-endian counter inside the block
LAYOUTS = {
    "EOS R100": dict(prefix=b"\xbb\xbb", size=4608, offset=0x0ACF),
    "EOS R10": dict(prefix=b"\xbb\xcc", size=4608, offset=0x0C93),
    "EOS R7": dict(prefix=b"\xbb\xcc", size=4608, offset=0x0C93),
}
INVALID_VALUES = {0, 0xFFFF, 0xFFFFFFFF}


class NotFound(Exception):
    """The photo has no recognisable shutter counter."""


@dataclass
class PhotoCounter:
    count: int
    layout: str


# --- tiny TIFF/IFD reader ---------------------------------------------------

_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}


def _ifd_entries(tiff: bytes, ifd_offset: int, bo: str):
    """Yield (tag, type, count, value_bytes) for one IFD. Offsets are relative to `tiff`."""
    if ifd_offset + 2 > len(tiff):
        return
    (n,) = struct.unpack_from(bo + "H", tiff, ifd_offset)
    if n > 1000:  # not a sane IFD
        return
    for i in range(n):
        pos = ifd_offset + 2 + 12 * i
        if pos + 12 > len(tiff):
            return
        tag, typ, count = struct.unpack_from(bo + "HHI", tiff, pos)
        size = _TYPE_SIZES.get(typ, 1) * count
        if size <= 4:
            data = tiff[pos + 8 : pos + 8 + size]
        else:
            (off,) = struct.unpack_from(bo + "I", tiff, pos + 8)
            if off + size > len(tiff):
                continue
            data = tiff[off : off + size]
        yield tag, typ, count, data, (struct.unpack_from(bo + "I", tiff, pos + 8)[0])


def _find_tag(tiff: bytes, ifd_offset: int, bo: str, wanted: int):
    for tag, typ, count, data, raw in _ifd_entries(tiff, ifd_offset, bo):
        if tag == wanted:
            return typ, count, data, raw
    return None


def _decode_block(block: bytes) -> PhotoCounter:
    for name, lay in LAYOUTS.items():
        if len(block) == lay["size"] and block.startswith(lay["prefix"]):
            (value,) = struct.unpack_from("<I", block, lay["offset"])
            if value in INVALID_VALUES:
                raise NotFound(f"counter field holds a placeholder value ({value:#x})")
            return PhotoCounter(value, name)
    raise NotFound(
        f"CameraInfo block not recognised (size {len(block)}, starts {block[:2].hex(' ')})"
    )


def camera_info_from_makernote_ifd(tiff: bytes, ifd_offset: int, bo: str) -> bytes:
    hit = _find_tag(tiff, ifd_offset, bo, CAMERA_INFO_TAG)
    if not hit:
        raise NotFound("Canon maker note has no CameraInfo (0x000d) entry")
    return hit[2]


# --- JPEG -------------------------------------------------------------------


def _jpeg_exif_tiff(data: bytes) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise NotFound("not a JPEG file")
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            raise NotFound("malformed JPEG")
        marker = data[pos + 1]
        (seglen,) = struct.unpack_from(">H", data, pos + 2)
        if marker == 0xE1 and data[pos + 4 : pos + 10] == b"Exif\0\0":
            return data[pos + 10 : pos + 2 + seglen]
        if marker == 0xDA:  # start of scan: no more metadata
            break
        pos += 2 + seglen
    raise NotFound("no EXIF data in JPEG")


def counter_from_tiff(tiff: bytes) -> PhotoCounter:
    """Follow IFD0 -> Exif IFD -> MakerNote -> CameraInfo in an EXIF TIFF blob."""
    bo = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if not bo:
        raise NotFound("bad TIFF header")
    (ifd0,) = struct.unpack_from(bo + "I", tiff, 4)
    exif = _find_tag(tiff, ifd0, bo, EXIF_IFD_TAG)
    if not exif:
        raise NotFound("no Exif IFD")
    exif_off = exif[3]
    mn = _find_tag(tiff, exif_off, bo, MAKERNOTE_TAG)
    if not mn:
        raise NotFound("no maker note")
    mn_off = mn[3]  # Canon maker note is a bare IFD; offsets are TIFF-relative
    return _decode_block(camera_info_from_makernote_ifd(tiff, mn_off, bo))


def counter_from_jpeg(data: bytes) -> PhotoCounter:
    return counter_from_tiff(_jpeg_exif_tiff(data))


# --- CR3 --------------------------------------------------------------------


def counter_from_cr3(data: bytes) -> PhotoCounter:
    """CR3 files carry the same maker note IFD inside a TIFF in the CTMD metadata.

    Rather than walk the whole ISO-BMFF structure, look at every little-endian
    TIFF header in the file and check its first IFD for a CameraInfo entry.
    """
    start = 0
    errors = []
    while True:
        i = data.find(b"II*\x00", start)
        if i < 0:
            break
        start = i + 1
        tiff = data[i:]
        (ifd0,) = struct.unpack_from("<I", tiff, 4)
        if ifd0 > 0x10000:
            continue
        hit = _find_tag(tiff[: 1 << 20], ifd0, "<", CAMERA_INFO_TAG)
        if not hit or len(hit[2]) < 1024:
            continue
        try:
            return _decode_block(hit[2])
        except NotFound as e:
            errors.append(str(e))
    raise NotFound(errors[0] if errors else "no CameraInfo block found in CR3")


def counter_from_bytes(data: bytes) -> PhotoCounter:
    if data[:2] == b"\xff\xd8":
        return counter_from_jpeg(data)
    if data[4:8] == b"ftyp":
        return counter_from_cr3(data)
    raise NotFound("unsupported file type (need a JPEG or CR3 from the camera)")
