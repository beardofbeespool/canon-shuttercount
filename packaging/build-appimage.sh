#!/bin/sh
# Build canon-shuttercount-<version>-x86_64.AppImage (window + command line).
#
# usage: packaging/build-appimage.sh PYTHON_TARBALL APPIMAGETOOL [OUTDIR]
#
#   PYTHON_TARBALL  a python-build-standalone "install_only" (or "_stripped")
#                   x86_64-unknown-linux-gnu tarball, checked against its SHA256SUMS
#   APPIMAGETOOL    appimagetool-x86_64.AppImage from github.com/AppImage/appimagetool
#
# Needs network access for pip (pyusb, PySide6-Essentials) and binutils' readelf.
# Fallback libraries (libusb, X11 helpers for Qt) are copied from this machine, or
# from EXTRA_LIB_DIR if set; AppRun uses them only when the host lacks its own.
set -eu

[ $# -ge 2 ] || { sed -n '4,13p' "$0"; exit 2; }
PYTAR=$(readlink -f "$1"); TOOL=$(readlink -f "$2")
SRC=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(readlink -f "${3:-$SRC/dist}")
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/canon_shuttercount/__init__.py")
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
A=$WORK/AppDir; mkdir -p "$A/usr/lib/fallback" "$OUT"

tar -xzf "$PYTAR" -C "$A/usr"                       # unpacks to usr/python
PY=$A/usr/python/bin/python3
PYLIB=$(echo "$A"/usr/python/lib/python3.*)
SP=$PYLIB/site-packages

cp -r "$SRC" "$WORK/src" && rm -rf "$WORK/src/build" "$WORK/src"/*.egg-info "$WORK/src/dist" "$WORK/src/.git"
"$PY" -I -m pip install -q --no-cache-dir --no-compile --disable-pip-version-check "$WORK/src[gui]"
"$PY" -I -m pip uninstall -y -q pip

# Trim what this app never uses: Tk, tests, IDLE, and most of Qt.
rm -rf "$PYLIB"/test "$PYLIB"/idlelib "$PYLIB"/tkinter "$PYLIB"/turtledemo "$PYLIB"/ensurepip \
       "$PYLIB"/lib-dynload/_tkinter* "$A"/usr/python/lib/libtcl* "$A"/usr/python/lib/libtk* \
       "$A"/usr/python/lib/tcl* "$A"/usr/python/lib/tk* "$A"/usr/python/share
"$PY" -I "$SRC/packaging/trim_qt.py" "$SP"
find "$A" -name __pycache__ -type d -prune -exec rm -rf {} +

# Fallback libraries.
for lib in libusb-1.0.so.0 libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 libxcb-keysyms.so.1 \
           libxcb-render-util.so.0 libxcb-util.so.1 libxkbcommon-x11.so.0 libxcb-shape.so.0 libxcb-xkb.so.1; do
    path=$(/sbin/ldconfig -p | sed -n "s/^[[:space:]]*$lib (libc6,x86-64) => //p" | head -n1)
    [ -z "$path" ] && [ -n "${EXTRA_LIB_DIR:-}" ] && [ -e "$EXTRA_LIB_DIR/$lib" ] && path=$EXTRA_LIB_DIR/$lib
    if [ -n "$path" ]; then
        mkdir -p "$A/usr/lib/fallback/$lib" && cp -L "$path" "$A/usr/lib/fallback/$lib/$lib"
    else
        echo "note: no $lib to bundle" >&2
    fi
done

DOC=$A/usr/share/doc/canon-shuttercount; mkdir -p "$DOC"
cp "$SRC/LICENSE" "$SRC/README.md" "$DOC/"
find "$SP"/pyusb-*.dist-info -iname 'LICENSE*' -type f -exec cp {} "$DOC/LICENSE.pyusb" \;
find "$SP"/pyside6_essentials-*.dist-info "$SP"/shiboken6-*.dist-info -iname 'LICENSE*' -type f \
     -exec sh -c 'cp "$1" "$2/LICENSE.$(basename "$(dirname "$(dirname "$1")")" | cut -d- -f1).$(basename "$1")"' _ {} "$DOC" \; 2>/dev/null || true
find "$PYLIB" -maxdepth 1 -name LICENSE.txt -exec cp {} "$DOC/LICENSE.python" \;
cp "$SRC/canon_shuttercount/fonts"/LICENSE-* "$DOC/"

cp "$SRC/packaging/AppRun" "$A/AppRun"; chmod +x "$A/AppRun"
cp "$SRC/packaging/canon-shuttercount.desktop" "$SRC/packaging/canon-shuttercount.png" "$A/"

ARCH=x86_64 "$TOOL" --appimage-extract-and-run --no-appstream "$A" \
  "$OUT/canon-shuttercount-$VERSION-x86_64.AppImage" >"$WORK/tool.log" 2>&1 \
  || { cat "$WORK/tool.log"; exit 1; }
echo "$OUT/canon-shuttercount-$VERSION-x86_64.AppImage"
