"""Cut an installed PySide6-Essentials down to what the window uses.

usage: python3 trim_qt.py SITE_PACKAGES

Keeps QtCore, QtGui and QtWidgets, the X11 and Wayland platform plugins (plus
offscreen), input methods, and every Qt library those load. Everything else goes:
QML, Designer, translations, tools, headers, and stub files.
"""

import os
import shutil
import subprocess
import sys

KEEP_MODULES = {"QtCore", "QtGui", "QtWidgets"}
KEEP_PLUGINS = {
    "platforms": {"libqxcb.so", "libqwayland.so", "libqoffscreen.so"},
    "platforminputcontexts": {"libcomposeplatforminputcontextplugin.so", "libibusplatforminputcontextplugin.so"},
    "xcbglintegrations": None,  # all
    "wayland-shell-integration": {"libxdg-shell.so"},
    "wayland-decoration-client": None,
    "wayland-graphics-integration-client": {"libqt-plugin-wayland-egl.so"},
}


def needed(path):
    out = subprocess.run(["readelf", "-d", path], capture_output=True, text=True).stdout
    return [line.split("[", 1)[1].rstrip("]") for line in out.splitlines() if "(NEEDED)" in line]


def rm(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.remove(path)


def main(sp):
    ps = os.path.join(sp, "PySide6")
    qt = os.path.join(ps, "Qt")
    for name in os.listdir(ps):
        full = os.path.join(ps, name)
        mod = name.split(".")[0]
        keep = (
            name in ("__init__.py", "_config.py", "_git_pyside_version.py", "Qt", "support")
            or name.startswith("libpyside6.abi3")
            or (name.endswith(".abi3.so") and mod in KEEP_MODULES)
        )
        if not keep:
            rm(full)
    for name in ("libexec", "metatypes", "qml", "translations"):
        rm(os.path.join(qt, name))

    plugdir = os.path.join(qt, "plugins")
    for group in os.listdir(plugdir):
        if group not in KEEP_PLUGINS:
            rm(os.path.join(plugdir, group))
            continue
        want = KEEP_PLUGINS[group]
        for f in os.listdir(os.path.join(plugdir, group)):
            if want is not None and f not in want:
                rm(os.path.join(plugdir, group, f))

    sh = os.path.join(sp, "shiboken6")
    for name in os.listdir(sh):
        if name not in ("__init__.py", "_config.py", "_git_shiboken_module_version.py") and not (
            name.startswith("Shiboken.abi3") or name.startswith("libshiboken6")
        ):
            rm(os.path.join(sh, name))

    # Keep only the Qt libraries something we kept actually loads.
    libdir = os.path.join(qt, "lib")
    have = set(os.listdir(libdir))
    roots = [os.path.join(ps, f) for f in os.listdir(ps) if f.endswith(".so") or ".so." in f]
    for dp, _, fs in os.walk(plugdir):
        roots += [os.path.join(dp, f) for f in fs if f.endswith(".so")]
    keep, todo = set(), list(roots)
    while todo:
        for lib in needed(todo.pop()):
            if lib in have and lib not in keep:
                keep.add(lib)
                todo.append(os.path.join(libdir, lib))
    for f in have - keep:
        rm(os.path.join(libdir, f))
    for dp, dns, fs in os.walk(sp):
        for d in list(dns):
            if d == "__pycache__":
                rm(os.path.join(dp, d))
                dns.remove(d)
    print(f"kept {len(keep)} Qt libraries: {' '.join(sorted(keep))}")


if __name__ == "__main__":
    main(sys.argv[1])
