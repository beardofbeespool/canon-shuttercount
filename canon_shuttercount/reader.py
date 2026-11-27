"""Read a camera's shutter count. Shared by the command line and the GUI."""

from __future__ import annotations

from .makernote import NotFound, counter_from_bytes

HEAD_BYTES = 256 * 1024  # the maker note sits in the JPEG's first EXIF segment
SCAN_OBJECTS = 40  # how many of the newest files to look through
SUPPORTED = "R100"  # models whose photo counter layout is known
JPEG_SAMPLES = 3

PERMISSION_HELP = (
    "Permission denied opening the camera. Your user can't open its USB device: "
    "add a udev rule (see README) and make sure you're in the plugdev group."
)
BUSY_HELP = (
    "The camera is busy: another program (gphoto2, a file manager, gvfs, digiKam, "
    "Shotwell) is using it. Close or unmount it there and try again."
)


class ReadError(Exception):
    """A problem worth showing to the user as-is. `kind` is "permission", "busy" or "other"."""

    def __init__(self, msg, kind="other"):
        super().__init__(msg)
        self.kind = kind


def _is(info, ext):
    return info["filename"].upper().endswith(ext)


def newest_photo_counter(cam, log):
    """Exact counter from the newest photos on the card, read in memory only."""
    from .ptp import FORMAT_JPEG, PTPError

    best = None
    for storage in cam.storage_ids():
        try:
            handles = cam.object_handles(storage, FORMAT_JPEG)
        except PTPError:
            handles = cam.object_handles(storage)
        log(f"storage {storage:#x}: {len(handles)} objects")
        raws, jpegs = [], 0
        for h in reversed(handles[-SCAN_OBJECTS:]):
            info = cam.object_info(h)
            if _is(info, ".JPG") or _is(info, ".JPEG"):
                try:
                    c = counter_from_bytes(cam.read_object_head(h, HEAD_BYTES))
                except NotFound as e:
                    log(f"  {info['filename']}: {e}")
                    continue
                log(f"  {info['filename']}: {c.count}")
                if not best or c.count > best[0].count:
                    best = (c, info["filename"])
                jpegs += 1
                if jpegs >= JPEG_SAMPLES:
                    break
            elif _is(info, ".CR3"):
                raws.append((h, info))
        if not best and raws:  # RAW-only shooting: fetch one raw file into memory
            h, info = raws[0]
            log(f"  no JPEGs; reading {info['filename']} ({info['size'] // 1024} KB)")
            try:
                best = (counter_from_bytes(cam.read_object(h)), info["filename"])
            except NotFound as e:
                log(f"  {info['filename']}: {e}")
    return best


def read_camera(dev, no_photos=False, log=lambda m: None) -> dict:
    """Read one camera. Returns the result dict the CLI prints (and --json emits).

    Keys: model, firmware, and when found: shutter_count, from_file, source,
    camera_counter_rounded, camera_counter_words. Raises ReadError.
    """
    import usb.core

    from .ptp import Camera, PTPError

    try:
        cam = Camera(dev)
    except usb.core.USBError as e:
        if e.errno == 13:
            raise ReadError(PERMISSION_HELP, "permission") from e
        if e.errno == 16:
            raise ReadError(BUSY_HELP, "busy") from e
        raise ReadError(f"Could not open the camera: {e}") from e

    result = {}
    try:
        with cam:
            info = cam.device_info()
            result["model"] = info.model
            result["firmware"] = info.version
            try:
                rc, exact = cam.counters()
            except PTPError as e:
                log(f"camera counters: {e}")
                rc = exact = None
            if rc:
                result["camera_counter_rounded"] = rc.total_rounded
                result["camera_counter_words"] = list(rc.words)
            if exact is not None:  # 0xD1AC: exact, no photo needed
                result["shutter_count"] = exact
                result["from_file"] = None
                result["source"] = "camera (property 0xD1AC)"
            if not (rc or exact is not None or SUPPORTED in info.model):
                log(f"warning: {info.model} is untested; trying anyway.")
            if not no_photos and exact is None:
                try:
                    best = newest_photo_counter(cam, log)
                except PTPError as e:
                    log(f"photo scan: {e}")
                    best = None
                if best:
                    result["shutter_count"] = best[0].count
                    result["from_file"] = best[1]
                    result["source"] = f"photo {best[1]}"
    except usb.core.USBError as e:
        raise ReadError(f"Lost contact with the camera: {e}. Is it still on and connected?") from e
    return result


def model_name(result) -> str:
    return "Canon " + result["model"].removeprefix("Canon ")


def rounded_range(rounded) -> tuple[int, int]:
    return max(rounded - 999, 0), rounded


def readings_disagree(result) -> bool:
    exact, rounded = result.get("shutter_count"), result.get("camera_counter_rounded")
    return exact is not None and rounded is not None and not (rounded - 999 <= exact <= rounded)


def needs_a_photo(result) -> bool:
    """True when only the rounded count was found and one JPEG would give the exact one."""
    return result.get("shutter_count") is None and SUPPORTED in result["model"]
