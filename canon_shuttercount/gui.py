"""Desktop window for canon-shuttercount (Qt / PySide6). Nothing here writes to the camera.

Built to the house design language: a btop-style terminal UI with one monospace font.
Every surface is a titled panel whose border color says what it holds. Commands are
action rows with a red hot letter. Colors come only from theme tokens (theme.py).
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import threading
import time
from html import escape

from . import __version__, theme

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
FONT_STACK = ["JetBrains Mono NL", "JetBrains Mono", "Fira Code", "Cascadia Code",
              "DejaVu Sans Mono", "monospace"]
PX, SMALL_PX, LINE = 13, 12, 1.45
GAP, SIDE_W, CONSOLE_H, COLLAPSE_W = 14, 300, 138, 900

T = dict(theme.THEMES[theme.DEFAULT])  # live tokens; replaced in place on theme change
THEME = [theme.DEFAULT]

UDEV_RULE = 'SUBSYSTEM=="usb", ATTR{idVendor}=="04a9", MODE="0660", TAG+="uaccess"'
UDEV_FILE = "/etc/udev/rules.d/70-canon-camera.rules"
UDEV_SCRIPT = (
    f"printf '%s\\n' '{UDEV_RULE}' > {UDEV_FILE} && udevadm control --reload && "
    "udevadm trigger --subsystem-match=usb --attr-match=idVendor=04a9"
)
UDEV_COMMAND = (
    f"echo '{UDEV_RULE}' | sudo tee {UDEV_FILE} && sudo udevadm control --reload && "
    "sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=04a9"
)
PHOTO_EXT = (".jpg", ".jpeg", ".cr3")
POLL_MS = 2000
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPARKS = "▁▂▃▄▅▆▇█"

# ---- outline stroke lettering (wordmark and the big count) ------------------------
# Glyphs on a grid 6 units tall: (advance, [polylines]).
_BOX = [(0, 0), (4, 0), (4, 6), (0, 6), (0, 0)]
GLYPHS = {
    " ": (2.5, []),
    "S": (4, [[(4, 0), (0, 0), (0, 3), (4, 3), (4, 6), (0, 6)]]),
    "H": (4, [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]]),
    "U": (4, [[(0, 0), (0, 6), (4, 6), (4, 0)]]),
    "T": (4, [[(0, 0), (4, 0)], [(2, 0), (2, 6)]]),
    "E": (4, [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]]),
    "R": (4, [[(0, 6), (0, 0), (4, 0), (4, 3), (0, 3)], [(1.5, 3), (2.4, 3), (4, 4.6), (4, 6)]]),
    "C": (4, [[(4, 0), (0, 0), (0, 6), (4, 6)]]),
    "O": (4, [_BOX]),
    "N": (4, [[(0, 6), (0, 0)], [(4, 0), (4, 6)], [(0.3, 0.45), (3.7, 5.55)]]),
    "0": (4, [_BOX, [(1.3, 4.3), (2.7, 1.7)]]),
    "1": (2.5, [[(0, 1), (1.5, 0), (1.5, 6)]]),
    "2": (4, [[(0, 0), (4, 0), (4, 3), (0, 3), (0, 6), (4, 6)]]),
    "3": (4, [[(0, 0), (4, 0), (4, 6), (0, 6)], [(1, 3), (4, 3)]]),
    "4": (4, [[(0, 0), (0, 3), (4, 3)], [(4, 0), (4, 6)]]),
    "5": (4, [[(4, 0), (0, 0), (0, 3), (4, 3), (4, 6), (0, 6)]]),
    "6": (4, [[(4, 0), (0, 0), (0, 6), (4, 6), (4, 3), (0, 3)]]),
    "7": (4, [[(0, 0), (4, 0), (4, 6)]]),
    "8": (4, [_BOX, [(0, 3), (4, 3)]]),
    "9": (4, [[(4, 3), (0, 3), (0, 0), (4, 0), (4, 6), (0, 6)]]),
    ",": (1, [[(0.5, 5.2), (0.5, 7)]]),
    "–": (3, [[(0, 3), (3, 3)]]),
    "-": (3, [[(0, 3), (3, 3)]]),
}
GLYPH_GAP = 1.6


def text_units(text):
    return sum(GLYPHS.get(c.upper(), GLYPHS[" "])[0] + GLYPH_GAP for c in text) - GLYPH_GAP if text else 0


def span(text, token=None, bold=False, color=None):
    col = color or T[token]
    b = ";font-weight:bold" if bold else ""
    return f'<span style="color:{col}{b}">{escape(text)}</span>'


def keyhint(pairs):
    """`r = read · o = open` with key names in the hot color."""
    return span(" · ", "dim").join(span(k, "hot", bold=True) + span(f" = {v}", "dim") for k, v in pairs)


def _qt():
    global QtCore, QtGui, QtWidgets, Qt, Signal
    from PySide6 import QtCore, QtGui, QtWidgets  # noqa: F811
    from PySide6.QtCore import Qt, Signal  # noqa: F811


def font(px=PX, bold=False):
    f = QtGui.QFont()
    f.setFamilies(FONT_STACK)
    f.setPixelSize(px)
    f.setBold(bold)
    f.setStyleHint(QtGui.QFont.Monospace)
    return f


def color(token, alpha=1.0):
    c = QtGui.QColor(T[token])
    c.setAlphaF(alpha)
    return c


def line_h():
    return math.ceil(QtGui.QFontMetricsF(font()).height() * LINE)


def outline_path(text, unit, stroke):
    """Union of every stroke, so drawing it with a pen alone gives hollow letters."""
    st = QtGui.QPainterPathStroker()
    st.setWidth(stroke)
    st.setCapStyle(Qt.SquareCap)
    st.setJoinStyle(Qt.MiterJoin)
    pad = stroke / 2 + 2
    total = QtGui.QPainterPath()
    x = 0.0
    for ch in text:
        adv, lines = GLYPHS.get(ch.upper(), GLYPHS[" "])
        for line in lines:
            p = QtGui.QPainterPath(QtCore.QPointF(pad + (x + line[0][0]) * unit, pad + line[0][1] * unit))
            for px, py in line[1:]:
                p.lineTo(pad + (x + px) * unit, pad + py * unit)
            total = total.united(st.createStroke(p).simplified())
        x += adv + GLYPH_GAP
    return total


def paint_braille(p, ch, x, y_mid, h, tok):
    """Draw a braille character as dots, so the spinner never depends on a fallback font."""
    bits = ord(ch) - 0x2800
    dots = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3)]
    step = h * 0.2
    r = max(1.0, h * 0.065)
    p.setPen(Qt.NoPen)
    p.setBrush(color(tok))
    for i, (cx, cy) in enumerate(dots):
        if bits & (1 << i):
            p.drawEllipse(QtCore.QPointF(x + step * 0.6 + cx * step, y_mid - 1.5 * step + cy * step), r, r)
    p.setBrush(Qt.NoBrush)


# ---- widgets ---------------------------------------------------------------------


def _define_widgets():
    global Bridge, Panel, OutlineText, ActionRow, ListRow, Dashes, Scanlines, Label, Footer

    class Bridge(QtCore.QObject):
        done = Signal(str, object, object)

    class Label(QtWidgets.QLabel):
        """A label whose rich text is rebuilt from tokens, so theme changes recolor it."""

        def __init__(self, render=None, px=PX, wrap=False, parent=None):
            super().__init__(parent)
            self.render = render or (lambda: "")
            self.setFont(font(px))
            self.setTextFormat(Qt.RichText)
            self.setWordWrap(wrap)
            self.refresh()

        def set(self, render):
            self.render = render
            self.refresh()

        def refresh(self):
            html = self.render()
            self.setText(html)
            self.setVisible(bool(html))

    class Panel(QtWidgets.QFrame):
        """1px rounded box in its kind's color with `┤ⁿtitle · info├` cut into the top border."""

        def __init__(self, kind, title, num=None, parent=None):
            super().__init__(parent)
            self.kind, self.title, self.num = kind, title, num
            self.info = ""
            self.right = []  # [(text, token)]; text "●" draws a dot, "spin" a spinner frame
            self.setFont(font())
            fm = QtGui.QFontMetricsF(self.font())
            self.setContentsMargins(12, int(fm.height() / 2 + 12), 12, 8)

        def set_info(self, info):
            self.info = info
            self.update()

        def set_right(self, items):
            self.right = items
            self.update()

        def _left(self):
            segs = []
            if self.num is not None:
                segs.append((str(self.num), "dim", "sup"))
            segs.append((self.title, "acc", ""))
            if self.info:
                segs.append((" · " + self.info, "dim", ""))
            return segs

        def _measure(self, segs, fm, sfm):
            w = 0.0
            for t, _, k in segs:
                if k == "sup":
                    w += sfm.horizontalAdvance(t) + 1
                elif t in ("●", "spin"):
                    w += fm.horizontalAdvance("●")
                else:
                    w += fm.horizontalAdvance(t)
            return w

        def _draw(self, p, x, base, mid, segs, fm, sfm, small):
            for t, tok, kind in segs:
                if kind == "sup":
                    p.setFont(small)
                    p.setPen(color(tok))
                    p.drawText(QtCore.QPointF(x, base - fm.ascent() * 0.4), t)
                    x += sfm.horizontalAdvance(t) + 1
                    p.setFont(self.font())
                elif t == "●":
                    w = fm.horizontalAdvance("●")
                    p.setPen(Qt.NoPen)
                    p.setBrush(color(tok))
                    p.drawEllipse(QtCore.QPointF(x + w / 2, mid), fm.height() * 0.17, fm.height() * 0.17)
                    p.setBrush(Qt.NoBrush)
                    x += w
                elif t == "spin":
                    frame = SPIN[int(time.monotonic() * 12) % len(SPIN)]
                    paint_braille(p, frame, x, mid, fm.height(), tok)
                    x += fm.horizontalAdvance("●")
                else:
                    p.setPen(color(tok))
                    p.drawText(QtCore.QPointF(x, base), t)
                    x += fm.horizontalAdvance(t)
            return x

        def paintEvent(self, e):
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            fm = QtGui.QFontMetricsF(self.font())
            small = font(int(PX * 0.72))
            sfm = QtGui.QFontMetricsF(small)
            mid = round(fm.height() / 2) + 0.5
            base = mid + (fm.ascent() - fm.descent()) / 2
            border = color("b_" + self.kind if self.kind != "b0" else "b0")
            r = T["r"]
            p.setPen(QtGui.QPen(border, 1))
            rect = QtCore.QRectF(0.5, mid, self.width() - 1, self.height() - mid - 0.5)
            p.drawRoundedRect(rect, r, r) if r else p.drawRect(rect)
            tick = fm.height() * 0.32

            def cut(x0, x1):  # "┤ … ├": break the line, then draw the two ticks
                p.fillRect(QtCore.QRectF(x0, mid - 2, x1 - x0, 4), color("bg"))
                p.setPen(QtGui.QPen(border, 1))
                for x in (x0, x1):
                    p.drawLine(QtCore.QPointF(x, mid - tick), QtCore.QPointF(x, mid + tick))

            left = self._left()
            x0 = 14.5
            x1 = x0 + 5 + self._measure(left, fm, sfm) + 5
            cut(x0, x1)
            self._draw(p, x0 + 5, base, mid, left, fm, sfm, small)
            if self.right:
                segs = [(t, tok, "") for t, tok in self.right]
                r1 = self.width() - 14.5
                r0 = r1 - self._measure(segs, fm, sfm) - 10
                if r0 > x1 + 10:
                    cut(r0, r1)
                    self._draw(p, r0 + 5, base, mid, segs, fm, sfm, small)

    class OutlineText(QtWidgets.QWidget):
        """Hollow stroke lettering. Gradient between two tokens; shrinks to fit its width."""

        def __init__(self, text="", max_unit=6.0, stroke=0.8, tokens=("acc", "acc"), parent=None):
            super().__init__(parent)
            self.text, self.max_unit, self.stroke, self.tokens = text, max_unit, stroke, tokens
            self._cache = None
            self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            self.setFixedHeight(int(7.3 * max_unit + max_unit * stroke + 6))

        def set_text(self, text):
            self.text = text
            self._cache = None
            self.setVisible(bool(text))
            self.update()

        def sizeHint(self):
            return QtCore.QSize(int((text_units(self.text) + 1.5) * self.max_unit) + 8, self.height())

        def minimumSizeHint(self):
            return QtCore.QSize(40, self.height())

        def paintEvent(self, e):
            if not self.text:
                return
            unit = max(2.0, min(self.max_unit, (self.width() - 8) / (text_units(self.text) + self.stroke + 1)))
            key = (self.text, unit)
            if not self._cache or self._cache[0] != key:
                self._cache = (key, outline_path(self.text, unit, unit * self.stroke))
            path = self._cache[1]
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            pen_w = max(1.2, unit * 0.2)
            if T["glow"]:
                for extra, a in ((6, 0.12), (3, 0.25)):
                    p.setPen(QtGui.QPen(color("acc", T["glow"] * a * 2), pen_w + extra))
                    p.drawPath(path)
            r = path.boundingRect()
            g = QtGui.QLinearGradient(r.left(), 0, r.right(), 0)
            g.setColorAt(0, color(self.tokens[0]))
            g.setColorAt(1, color(self.tokens[1]))
            p.setPen(QtGui.QPen(QtGui.QBrush(g), pen_w))
            p.drawPath(path)

    class _Row(QtWidgets.QWidget):
        def __init__(self, on_click=None, parent=None):
            super().__init__(parent)
            self.on_click = on_click
            self.hover = False
            self.setFont(font())
            self.setFixedHeight(line_h())
            self.setMouseTracking(True)
            if on_click:
                self.setCursor(Qt.PointingHandCursor)

        def enterEvent(self, e):
            self.hover = True
            self.update()

        def leaveEvent(self, e):
            self.hover = False
            self.update()

        def mousePressEvent(self, e):
            if self.on_click and e.button() == Qt.LeftButton and self.isEnabled():
                self.on_click()

    class ActionRow(_Row):
        """`r read shutter count`: bold hot letter, label; hover = solid selection bar."""

        def __init__(self, key, label, fn, primary=False, parent=None):
            super().__init__(fn, parent)
            self.key, self.label, self.primary = key, label, primary

        def set_label(self, label):
            self.label = label
            self.update()

        def paintEvent(self, e):
            p = QtGui.QPainter(self)
            on = self.isEnabled()
            lit = self.hover and on
            if lit:
                p.fillRect(self.rect(), color("sel_bg"))
            fm = QtGui.QFontMetricsF(self.font())
            y = (self.height() + fm.ascent() - fm.descent()) / 2
            p.setFont(font(bold=True))
            p.setPen(color("sel_fg" if lit else ("hot" if on else "dim")))
            p.drawText(QtCore.QPointF(4, y), self.key)
            p.setFont(font(bold=self.primary))
            tok = "sel_fg" if lit else (("acc" if self.primary else "fg") if on else "dim")
            p.setPen(color(tok))
            p.drawText(QtCore.QPointF(4 + fm.horizontalAdvance("x") * 2, y), self.label)

    class ListRow(_Row):
        """Plain row; hover = 35% tint of the selection color; selected = solid bar."""

        def __init__(self, text, on_click=None, selected=False, right="", parent=None):
            super().__init__(on_click, parent)
            self.text, self.selected, self.right = text, selected, right

        def paintEvent(self, e):
            p = QtGui.QPainter(self)
            if self.selected:
                p.fillRect(self.rect(), color("sel_bg"))
            elif self.hover:
                p.fillRect(self.rect(), color("sel_bg", 0.35))
            fm = QtGui.QFontMetricsF(self.font())
            y = (self.height() + fm.ascent() - fm.descent()) / 2
            p.setPen(color("sel_fg" if self.selected else "fg"))
            p.drawText(QtCore.QPointF(6, y), self.text)
            if self.right:
                p.setPen(color("sel_fg" if self.selected else "dim"))
                w = fm.horizontalAdvance(self.right)
                p.drawText(QtCore.QPointF(self.width() - w - 6, y), self.right)

    class Dashes(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setFixedHeight(13)

        def paintEvent(self, e):
            p = QtGui.QPainter(self)
            pen = QtGui.QPen(color("dim", 0.6), 1, Qt.CustomDashLine)
            pen.setDashPattern([3, 3])
            p.setPen(pen)
            p.drawLine(0, 6, self.width(), 6)

    class Scanlines(QtWidgets.QWidget):
        """CRT scanlines over the whole window for themes that ask for them."""

        def __init__(self, parent):
            super().__init__(parent)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.setAttribute(Qt.WA_NoSystemBackground)

        def paintEvent(self, e):
            if not T["scan"]:
                return
            p = QtGui.QPainter(self)
            c = QtGui.QColor(0, 0, 0)
            c.setAlphaF(T["scan"] * 2)
            for y in range(0, self.height(), 3):
                p.fillRect(0, y, self.width(), 1, c)

    class Footer(QtWidgets.QWidget):
        """Dashed rule, then action rows on the left and a key hint on the right. Never scrolls."""

        def __init__(self, rows, hint, parent=None):
            super().__init__(parent)
            v = QtWidgets.QVBoxLayout(self)
            v.setContentsMargins(0, 4, 0, 0)
            v.setSpacing(4)
            v.addWidget(Dashes())
            h = QtWidgets.QHBoxLayout()
            h.setSpacing(18)
            for r in rows:
                r.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
                fm = QtGui.QFontMetricsF(r.font())
                r.setFixedWidth(int(fm.horizontalAdvance("x") * (len(r.label) + 2) + 10))
                h.addWidget(r)
            h.addStretch(1)
            self.hint = Label(hint, SMALL_PX)
            h.addWidget(self.hint)
            v.addLayout(h)
            self.rows = rows


# ---- worker functions (run off the GUI thread) -------------------------------------

_devs = {}
_usb = threading.Lock()  # one USB job at a time: a scan never runs during a read


def _scan():
    from .ptp import find_cameras, model_guess
    with _usb:
        out = []
        _devs.clear()
        for d in find_cameras():
            key = (d.bus, d.address)
            _devs[key] = d
            out.append((key, model_guess(d).lower()))
        return out


def _read(key):
    from .reader import read_camera
    with _usb:
        dev = _devs.get(key)
        if dev is None:
            raise LookupError("the camera was unplugged before it could be read. plug it back in.")
        return read_camera(dev)


def _read_files(paths):
    from .makernote import NotFound, counter_from_bytes
    out = []
    for path in paths:
        try:
            with open(path, "rb") as f:
                out.append((path, counter_from_bytes(f.read()).count, None))
        except (OSError, NotFound) as e:
            out.append((path, None, str(e)))
    return out


def _fix_permissions():
    p = subprocess.run(["pkexec", "sh", "-c", UDEV_SCRIPT], capture_output=True, text=True)
    if p.returncode in (126, 127) and not p.stderr.strip():
        return False  # the password prompt was dismissed
    if p.returncode != 0:
        raise RuntimeError((p.stderr.strip().splitlines() or [f"exit {p.returncode}"])[-1])
    return True


def _expand(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += sorted(os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith(PHOTO_EXT))
        elif os.path.isfile(p):
            out.append(p)
    return out


def _human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".0 ", " ")
        n /= 1024


def _tilde(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


# ---- photo picker (in style; never the OS dialog) ------------------------------------


def _define_picker():
    global PhotoPicker

    class PhotoPicker(QtWidgets.QDialog):
        def __init__(self, parent, start):
            super().__init__(parent)
            self.setWindowTitle("┤ open photos ├")
            self.setModal(True)
            self.resize(min(1000, parent.width() - 48), min(620, parent.height() - 48))
            self.cwd = start if os.path.isdir(start) else os.path.expanduser("~")
            self.checked = set()
            self.chosen = []

            outer = QtWidgets.QVBoxLayout(self)
            outer.setContentsMargins(12, 12, 12, 10)
            self.frame = Panel("b0", "open photos")
            outer.addWidget(self.frame)
            fl = QtWidgets.QVBoxLayout(self.frame)
            fl.setContentsMargins(16, self.frame.contentsMargins().top() + 4, 16, 10)
            fl.setSpacing(GAP)
            body = QtWidgets.QHBoxLayout()
            body.setSpacing(GAP)
            fl.addLayout(body, 1)

            self.places = Panel("win", "places")
            self.places.setFixedWidth(230)
            self.place_box = QtWidgets.QVBoxLayout(self.places)
            self.place_box.setSpacing(0)
            body.addWidget(self.places)

            self.files_p = Panel("dirty", "files")
            fv = QtWidgets.QVBoxLayout(self.files_p)
            self.list = QtWidgets.QListWidget()
            self.list.setFont(font())
            self.list.setFrameShape(QtWidgets.QFrame.NoFrame)
            self.list.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
            self.list.setMouseTracking(True)
            self.list.setItemDelegate(_FileDelegate(self))
            self.list.itemClicked.connect(self._click)
            self.list.installEventFilter(self)
            fv.addWidget(self.list)
            body.addWidget(self.files_p, 1)

            self.open_row = ActionRow("o", "open photos", self._accept, primary=True)
            self.foot = Footer(
                [self.open_row, ActionRow("a", "all photos here", self._all),
                 ActionRow("c", "cancel", self.reject)],
                lambda: keyhint([("enter", "open"), ("space", "pick"), ("⌫", "up"), ("esc", "close")]))
            fl.addWidget(self.foot)
            self._places()
            self._load()

        def _places(self):
            home = os.path.expanduser("~")
            items = [("home", home)]
            for name in ("Pictures", "Downloads", "Desktop"):
                if os.path.isdir(os.path.join(home, name)):
                    items.append((name.lower(), os.path.join(home, name)))
            user = os.environ.get("USER") or os.path.basename(home)
            for base in (f"/media/{user}", f"/run/media/{user}"):
                try:
                    for d in sorted(os.listdir(base)):
                        items.append((d + " (card)" if os.path.isdir(os.path.join(base, d, "DCIM")) else d,
                                      os.path.join(base, d)))
                except OSError:
                    pass
            items.append(("/", "/"))
            while self.place_box.count():
                w = self.place_box.takeAt(0).widget()
                if w:
                    w.deleteLater()
            for label, path in items:
                self.place_box.addWidget(ListRow(label, lambda p=path: self.go(p),
                                                 selected=os.path.realpath(path) == os.path.realpath(self.cwd)))
            self.place_box.addStretch(1)

        def go(self, path):
            if os.path.isdir(path):
                self.cwd = os.path.abspath(path)
                self.checked.clear()
                self._load()
                self._places()

        def _load(self):
            self.list.clear()
            try:
                names = os.listdir(self.cwd)
            except OSError as e:
                names = []
                self.files_p.set_info(f"can't open: {e.strerror.lower()}")
            dirs = sorted((n for n in names if not n.startswith(".") and os.path.isdir(os.path.join(self.cwd, n))),
                          key=str.lower)
            files = sorted((n for n in names if n.lower().endswith(PHOTO_EXT)), key=str.lower)
            if self.cwd != "/":
                self._add("..", os.path.dirname(self.cwd), True, "up")
            for n in dirs:
                self._add(n + "/", os.path.join(self.cwd, n), True, "")
            for n in files:
                full = os.path.join(self.cwd, n)
                try:
                    size = _human(os.path.getsize(full))
                except OSError:
                    size = ""
                self._add(n, full, False, size)
            self.files_p.set_info(f"{_tilde(self.cwd)} · {len(files)} photo{'s' if len(files) != 1 else ''}")
            if self.list.count():
                self.list.setCurrentRow(1 if self.cwd != "/" and self.list.count() > 1 else 0)
            self._update_open()

        def _add(self, label, path, is_dir, right):
            it = QtWidgets.QListWidgetItem(label)
            it.setData(Qt.UserRole, (path, is_dir, right))
            it.setSizeHint(QtCore.QSize(10, line_h()))
            self.list.addItem(it)

        def _click(self, it):
            path, is_dir, _ = it.data(Qt.UserRole)
            if is_dir:
                self.go(path)
            else:
                self.checked.symmetric_difference_update({path})
                self.list.viewport().update()
                self._update_open()

        def _update_open(self):
            n = len(self.checked)
            self.open_row.set_label(f"open {n} photo{'s' if n != 1 else ''}" if n else "open photo")

        def _all(self):
            for i in range(self.list.count()):
                path, is_dir, _ = self.list.item(i).data(Qt.UserRole)
                if not is_dir:
                    self.checked.add(path)
            self.list.viewport().update()
            self._update_open()

        def _accept(self):
            if not self.checked:
                it = self.list.currentItem()
                if it and not it.data(Qt.UserRole)[1]:
                    self.checked.add(it.data(Qt.UserRole)[0])
            if self.checked:
                self.chosen = sorted(self.checked)
                self.accept()

        def eventFilter(self, obj, e):
            if obj is self.list and e.type() == QtCore.QEvent.KeyPress:
                k = e.key()
                it = self.list.currentItem()
                if k == Qt.Key_Space and it:
                    path, is_dir, _ = it.data(Qt.UserRole)
                    if not is_dir:
                        self._click(it)
                    return True
                if k in (Qt.Key_Return, Qt.Key_Enter):
                    if it and it.data(Qt.UserRole)[1]:
                        self.go(it.data(Qt.UserRole)[0])
                    else:
                        self._accept()
                    return True
                if k == Qt.Key_Backspace:
                    self.go(os.path.dirname(self.cwd))
                    return True
                if self._hot(e):
                    return True
            return super().eventFilter(obj, e)

        def _hot(self, e):
            ch = e.text().lower()
            if e.modifiers() & Qt.AltModifier:
                ch = QtGui.QKeySequence(e.key()).toString().lower()
            for r in self.foot.rows:
                if ch == r.key and r.isEnabled():
                    r.on_click()
                    return True
            return False

        def keyPressEvent(self, e):
            if not self._hot(e):
                super().keyPressEvent(e)

    class _FileDelegate(QtWidgets.QStyledItemDelegate):
        def __init__(self, picker):
            super().__init__(picker)
            self.picker = picker

        def paint(self, p, opt, index):
            path, is_dir, right = index.data(Qt.UserRole)
            r = opt.rect
            p.save()
            p.setFont(font())
            fm = QtGui.QFontMetricsF(p.font())
            y = r.top() + (r.height() + fm.ascent() - fm.descent()) / 2
            if opt.state & QtWidgets.QStyle.State_MouseOver:
                p.fillRect(r, color("sel_bg", 0.35))
            x = r.left() + 6
            cw = fm.horizontalAdvance("x")
            if is_dir:
                p.setPen(color("dim"))
                p.drawText(QtCore.QPointF(x, y), "→")
                p.setPen(color("acc"))
                p.drawText(QtCore.QPointF(x + cw * 4, y), index.data())
            else:
                on = path in self.picker.checked
                p.setPen(color("g1" if on else "dim"))
                p.drawText(QtCore.QPointF(x, y), "[x]" if on else "[ ]")
                p.setPen(color("fg"))
                p.drawText(QtCore.QPointF(x + cw * 4, y), index.data())
            if right:
                p.setPen(color("dim"))
                p.drawText(QtCore.QPointF(r.right() - fm.horizontalAdvance(right) - 6, y), right)
            if self.picker.list.currentIndex() == index:
                pen = QtGui.QPen(color("acc"), 1, Qt.CustomDashLine)
                pen.setDashPattern([2, 2])
                p.setPen(pen)
                p.drawRect(QtCore.QRectF(r).adjusted(0.5, 0.5, -1.5, -1.5))
            p.restore()


# ---- main window --------------------------------------------------------------------


def _define_main():
    global Main

    class Main(QtWidgets.QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("shuttercount")
            self.setAcceptDrops(True)
            self.resize(1280, 760)
            self.setMinimumSize(640, 560)
            self.bridge = Bridge()
            self.bridge.done.connect(lambda name, v, err: getattr(self, "done" + name)(v, err))
            self.busy = None  # what we're doing, or None
            self.cams = []  # [(key, name)]
            self.names = {}  # key -> model name learned from a read
            self.sel = None
            self.result_text = ""
            self.usb_ok = True
            self.need_fix = False
            self.count = {"state": "empty"}
            self.spark = [0] * 24
            self.cursor_on = True
            self.collapsed = None
            self.closing = False
            self.workers = []

            root = QtWidgets.QVBoxLayout(self)
            root.setContentsMargins(12, 16, 12, 8)
            root.setSpacing(GAP)

            # top banner (b0)
            self.head = Panel("b0", f"shuttercount v{__version__}", num=0)
            hl = QtWidgets.QHBoxLayout(self.head)
            hl.setContentsMargins(14, self.head.contentsMargins().top(), 14, 8)
            left = QtWidgets.QVBoxLayout()
            left.setSpacing(6)
            self.mark = OutlineText("SHUTTERCOUNT", max_unit=5.4, stroke=0.78, tokens=("g1", "g3"))
            self.mark.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
            left.addWidget(self.mark)
            self.tag = Label(self._tagline)
            left.addWidget(self.tag)
            hl.addLayout(left)
            hl.addStretch(1)
            right = QtWidgets.QVBoxLayout()
            self.sparkline = Label(self._spark)
            right.addWidget(self.sparkline, 0, Qt.AlignRight)
            right.addStretch(1)
            self.clock = Label(lambda: span(time.strftime("%H:%M:%S"), "acc"), px=15)
            right.addWidget(self.clock, 0, Qt.AlignRight)
            hl.addLayout(right)
            root.addWidget(self.head)

            self.body = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.LeftToRight)
            self.body.setSpacing(GAP)
            root.addLayout(self.body, 1)
            main = QtWidgets.QVBoxLayout()
            main.setSpacing(GAP)
            self.body.addLayout(main, 1)

            # count (clean: the result)
            self.countp = Panel("clean", "count", num=1)
            cl = QtWidgets.QVBoxLayout(self.countp)
            cl.setSpacing(6)
            self.c_model = Label()
            self.c_big = OutlineText("", max_unit=16, stroke=0.6, tokens=("acc", "acc"))
            self.c_big.hide()
            self.c_src = Label()
            self.c_range = Label()
            self.c_note = Label(wrap=True)
            for w in (self.c_model, self.c_big, self.c_src, self.c_range):
                cl.addWidget(w)
            cl.addSpacing(6)
            cl.addWidget(self.c_note)
            cl.addStretch(1)
            main.addWidget(self.countp, 1)

            # heads up (win: warnings) — only when something needs the user
            self.headsup = Panel("win", "heads up")
            hv = QtWidgets.QVBoxLayout(self.headsup)
            hv.setSpacing(8)
            self.h_text = Label(wrap=True)
            hv.addWidget(self.h_text)
            self.h_cmd = QtWidgets.QLabel(UDEV_COMMAND)
            self.h_cmd.setObjectName("cmd")
            self.h_cmd.setFont(font(SMALL_PX))
            self.h_cmd.setWordWrap(True)
            self.h_cmd.setTextInteractionFlags(Qt.TextSelectableByMouse)
            hv.addWidget(self.h_cmd)
            self.k_row = ActionRow("k", "copy the command", self.copy_command)
            hv.addWidget(self.k_row)
            self.headsup.hide()
            main.addWidget(self.headsup)

            # console (con)
            self.conp = Panel("con", "console", num=5)
            cv = QtWidgets.QVBoxLayout(self.conp)
            self.console = QtWidgets.QTextEdit(readOnly=True)
            self.console.setFont(font())
            self.console.setFrameShape(QtWidgets.QFrame.NoFrame)
            self.console.setFocusPolicy(Qt.NoFocus)
            self.console.document().setDocumentMargin(0)
            cv.addWidget(self.console)
            self.conp.setFixedHeight(CONSOLE_H)
            main.addWidget(self.conp)
            self.lines = []  # (time, text, token) so a theme change can recolor them

            # side column
            self.side = QtWidgets.QWidget()
            self.side_box = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.TopToBottom, self.side)
            self.side_box.setContentsMargins(0, 0, 0, 0)
            self.side_box.setSpacing(GAP)
            self.body.addWidget(self.side)

            self.statp = Panel("stats", "stats", num=2)
            g = QtWidgets.QGridLayout(self.statp)
            g.setHorizontalSpacing(10)
            g.setVerticalSpacing(2)
            self.stat = {}
            self.stat_vals = {}
            names = ["camera", "firmware", "usb", "-", "exact count", "camera says", "agrees", "-",
                     "source", "read at"]
            for i, name in enumerate(names):
                if name == "-":
                    g.addWidget(Dashes(), i, 0, 1, 2)
                    continue
                k = Label(lambda n=name: span(n, "dim"))
                v = Label(lambda n=name: self.stat_vals.get(n) or span("–", "dim"))
                v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                g.addWidget(k, i, 0)
                g.addWidget(v, i, 1)
                self.stat[name] = v
            g.setColumnStretch(1, 1)
            self.side_box.addWidget(self.statp)

            self.camp = Panel("win", "cameras", num=3)
            self.cam_box = QtWidgets.QVBoxLayout(self.camp)
            self.cam_box.setSpacing(0)
            self.cam_rows = []
            self.cam_empty = Label(lambda: span("none yet · plug one in by usb and switch it on", "dim"),
                                   wrap=True)
            self.cam_box.addWidget(self.cam_empty)
            self.cam_box.addStretch(1)
            self.camp.setMinimumHeight(line_h() * 3 + 34)
            self.side_box.addWidget(self.camp, 1)

            self.actp = Panel("act", "actions", num=4)
            al = QtWidgets.QVBoxLayout(self.actp)
            al.setSpacing(0)
            self.actions = {}
            spec = [
                ("r", "read shutter count", self.read, True),
                ("o", "open photos…", self.pick_files, False),
                ("y", "copy result", self.copy_result, False),
                ("u", "usb permissions…", self.fix_permissions, False),
                None,
                ("c", "clear console", self.clear_console, False),
                ("h", "", self.cycle_theme, False),
                ("q", "quit", self.close, False),
            ]
            for item in spec:
                if item is None:
                    al.addWidget(Dashes())
                    continue
                key, label, fn, primary = item
                row = ActionRow(key, label, fn, primary)
                self.actions[key] = row
                al.addWidget(row)
            self.side_box.addWidget(self.actp)

            self.footer = Label(lambda: keyhint([("r", "read"), ("↑↓", "camera"), ("o", "open photos"),
                                                 ("h", "theme"), ("q", "quit")])
                                + "&nbsp;" * 4 + span("drop photos anywhere to read them", "dim")
                                + "&nbsp;" * 4 + span("nothing leaves this machine", "dim"), px=SMALL_PX,
                                wrap=True)
            root.addWidget(self.footer)

            self.scan_overlay = Scanlines(self)
            self._labels = [self.tag, self.sparkline, self.clock, self.c_model, self.c_src, self.c_range,
                            self.c_note, self.h_text, self.cam_empty, self.footer,
                            *self.stat.values(), *(w for w in self.statp.findChildren(Label))]
            QtCore.QTimer(self, interval=500, timeout=self._tick).start()
            QtCore.QTimer(self, interval=80, timeout=self._spin).start()
            self.poll = QtCore.QTimer(self, interval=POLL_MS, timeout=self.scan)
            self.poll.start()
            self.apply_theme(theme.load_name())
            self._render_count()
            self.log("shuttercount ready. read-only. nothing leaves this machine.")
            self.scan()

        # ---- theme / layout ---------------------------------------------------

        def apply_theme(self, name):
            T.clear()
            T.update(theme.THEMES[name])
            THEME[0] = name
            app = QtWidgets.QApplication.instance()
            app.setStyleSheet(stylesheet())
            app.setPalette(palette())
            self.actions["h"].set_label(f"theme: {name}")
            for lab in self._labels:
                lab.refresh()
            self._render_count()
            self._render_console()
            self._header_status()
            for w in self.findChildren(QtWidgets.QWidget):
                w.update()

        def cycle_theme(self):
            name = theme.next_name(THEME[0])
            theme.save_name(name)
            self.apply_theme(name)
            self.log(f"theme: {name}")

        def resizeEvent(self, e):
            self.scan_overlay.setGeometry(self.rect())
            self.scan_overlay.raise_()
            narrow = self.width() < COLLAPSE_W
            if narrow != self.collapsed:
                self.collapsed = narrow
                if narrow:  # one column: the side panels go in a row under the count
                    self.body.setDirection(QtWidgets.QBoxLayout.TopToBottom)
                    self.side_box.setDirection(QtWidgets.QBoxLayout.LeftToRight)
                    self.side.setMinimumWidth(0)
                    self.side.setMaximumWidth(16777215)
                    for i in range(3):
                        self.side_box.setStretch(i, 1)
                else:
                    self.body.setDirection(QtWidgets.QBoxLayout.LeftToRight)
                    self.side_box.setDirection(QtWidgets.QBoxLayout.TopToBottom)
                    self.side.setFixedWidth(SIDE_W)
                    for i in range(3):
                        self.side_box.setStretch(i, 1 if i == 1 else 0)
            super().resizeEvent(e)

        # ---- banner -----------------------------------------------------------

        def _tagline(self):
            cur = f'<span style="background:{T["acc"] if self.cursor_on else T["bg"]}">&nbsp;</span>'
            return span("count your clicks :: read-only :: no shutters were harmed", "dim") + cur

        def _spark(self):
            return span("".join(SPARKS[v] for v in self.spark), "g1")

        def _tick(self):
            self.cursor_on = not self.cursor_on
            self.spark = self.spark[1:] + [min(7, 3 + int(4 * abs(math.sin(time.time())))) if self.busy else 0]
            for lab in (self.tag, self.sparkline, self.clock):
                lab.refresh()

        def _spin(self):
            if self.busy:
                self.conp.update()

        def _header_status(self):
            items = [("usb ", "fg"), ("●", "g1" if self.usb_ok else "g5")]
            for _, name in self.cams:
                items += [(" · " + name.removeprefix("eos ") + " ", "fg"), ("●", "g1")]
            if not self.cams:
                items += [(" · no camera ", "dim"), ("●", "g4")]
            items += [(" · read-only ", "fg"), ("●", "g1")]
            self.head.set_right(items)

        # ---- console ----------------------------------------------------------

        def log(self, msg, token="g1"):
            self.lines.append((time.strftime("[%H:%M:%S]"), msg, token))
            self.lines = self.lines[-300:]
            self._render_console()

        def _render_console(self):
            html = "".join(
                f'<p style="margin:0; line-height:{int(LINE * 100)}%">{span(t, "dim")} {span(m, tok)}</p>'
                for t, m, tok in self.lines)
            self.console.setHtml(html)
            doc = self.console.document()
            h = doc.documentLayout().blockBoundingRect(doc.firstBlock()).height()
            if h > 0:  # show whole lines only, so the top one is never cut in half
                m = self.conp.contentsMargins()
                rows = max(2, int((CONSOLE_H - m.top() - m.bottom()) // h))
                self.console.setFixedHeight(math.ceil(rows * h))
            sb = self.console.verticalScrollBar()
            sb.setValue(sb.maximum())

        def clear_console(self):
            self.lines = []
            self._render_console()

        def _set_busy(self, what):
            self.busy = what
            self.conp.set_right([("spin", "acc"), (" " + what, "dim")] if what else [])
            self.setCursor(Qt.BusyCursor if what else Qt.ArrowCursor)
            self._refresh_actions()

        def _refresh_actions(self):
            idle = not self.busy
            on = {"r": idle and bool(self.cams), "o": idle, "y": bool(self.result_text), "u": idle,
                  "c": True, "h": True, "q": True}
            for key, row in self.actions.items():
                row.setEnabled(on[key])
                row.update()

        def _run(self, fn, *args):
            if self.closing:
                return

            def work():
                try:
                    value, err = fn(*args), None
                except Exception as e:  # always reported in the console
                    value, err = None, e
                if not self.closing:
                    self.bridge.done.emit(fn.__name__, value, err)
            t = threading.Thread(target=work, daemon=True)
            self.workers = [w for w in self.workers if w.is_alive()] + [t]
            t.start()

        def shutdown(self):
            """Stop polling and let any USB work finish before Python tears libusb down."""
            if self.closing:
                return
            self.closing = True
            self.poll.stop()
            for t in self.workers:
                t.join(timeout=15)

        def closeEvent(self, e):
            self.shutdown()
            super().closeEvent(e)

        # ---- count panel ------------------------------------------------------

        def _render_count(self):
            s = self.count
            st = s["state"]
            self.countp.set_info(s.get("info", ""))
            self.c_big.set_text(s.get("big", ""))
            self.c_model.set(lambda: span(s["model"], "dim") if s.get("model") else "")
            self.c_src.set(lambda: s["src"]() if s.get("src") else "")
            self.c_range.set(lambda: s["range"]() if s.get("range") else "")
            if st == "empty":
                note = lambda: (span("plug in your canon by usb and switch it on. it shows up under "
                                     "cameras by itself, then press ", "dim") + span("r", "hot", True)
                                + span(".", "dim") + "<br><br>"
                                + span("already have photos on this computer? press ", "dim")
                                + span("o", "hot", True) + span(" or drop them here.", "dim"))
            elif st == "reading":
                note = lambda: span("reading… this takes a few seconds. the camera stays as it is.", "dim")
            else:
                note = s.get("note") or (lambda: "")
            self.c_note.set(note)
            self._set_stats(s.get("stats", {}))

        def _set_stats(self, vals):
            self.stat_vals = vals
            for lab in self.stat.values():
                lab.refresh()

        # ---- cameras ----------------------------------------------------------

        def scan(self):
            if not self.busy:
                self._run(_scan)

        def done_scan(self, found, err):
            if err is not None:
                if self.usb_ok:
                    self.log(f"can't use usb: {err}. is libusb installed?", "g5")
                self.usb_ok = False
                found = []
            elif not self.usb_ok:
                self.usb_ok = True
                self.log("usb works again.")
            new = [(k, self.names.get(k) or guess) for k, guess in found]
            if new != self.cams:
                old = dict(self.cams)
                for k, name in new:
                    if k not in old:
                        self.log(f"found {name} on usb {k[0]}:{k[1]}")
                for k, name in self.cams:
                    if k not in dict(new):
                        self.log(f"{name} unplugged", "g4")
                self.cams = new
                keys = [k for k, _ in new]
                if self.sel not in keys:
                    r100 = [k for k, n in new if "r100" in n]
                    self.sel = (r100 or keys or [None])[0]
                self._render_cams()
                self._refresh_actions()
            self._header_status()

        def _render_cams(self):
            for w in self.cam_rows:
                w.deleteLater()
            self.cam_rows = []
            self.cam_empty.setVisible(not self.cams)
            self.camp.set_info(str(len(self.cams)) if self.cams else "")
            for i, (key, name) in enumerate(self.cams):
                row = ListRow(f"{i}:{name}" + ("*" if key == self.sel else ""), lambda k=key: self.select(k),
                              selected=key == self.sel, right=f"usb {key[0]}:{key[1]}")
                self.cam_box.insertWidget(i, row)
                self.cam_rows.append(row)

        def select(self, key):
            if not self.busy:
                self.sel = key
                self._render_cams()

        def move_sel(self, step):
            keys = [k for k, _ in self.cams]
            if keys:
                i = keys.index(self.sel) if self.sel in keys else 0
                self.select(keys[(i + step) % len(keys)])

        # ---- reading ----------------------------------------------------------

        def read(self):
            if self.busy or self.sel is None or not self.cams:
                return
            name = dict(self.cams).get(self.sel, "camera")
            self.log(f"reading {name} on usb {self.sel[0]}:{self.sel[1]}…", "fg")
            self.count = {"state": "reading", "info": name}
            self._render_count()
            self._set_busy(f"reading {name}…")
            self._run(_read, self.sel)

        def done_read(self, result, err):
            from .reader import ReadError, model_name, needs_a_photo, readings_disagree, rounded_range
            self._set_busy(None)
            key = self.sel
            if err is not None:
                perm = isinstance(err, ReadError) and err.kind == "permission"
                msg = ("can't open the camera: permission denied. see heads up" if perm
                       else str(err).rstrip("."))
                msg = msg[0].lower() + msg[1:]
                self.log(msg, "g5")
                self.count = {"state": "error", "note": lambda: span("✗ ", "g5") + span(msg + ".", "fg")}
                self._render_count()
                self.show_headsup("permission" if perm else None)
                return
            self.show_headsup(None)
            full = model_name(result)
            short = full.removeprefix("Canon ").lower()
            self.names[key] = short
            self.cams = [(k, self.names.get(k, n)) for k, n in self.cams]
            self._render_cams()
            self._header_status()
            exact = result.get("shutter_count")
            rounded = result.get("camera_counter_rounded")
            where = result.get("from_file") or "the camera"
            rng = "–".join(f"{x:,}" for x in rounded_range(rounded)) if rounded is not None else ""
            bad = readings_disagree(result)
            c = {"state": "result", "info": short, "model": f"{full.lower()} · firmware {result['firmware']}"}
            if exact is not None:
                c["big"] = f"{exact:,}"
                c["src"] = lambda: span("exact · from ", "dim") + span(where, "fg")
                if rng:
                    c["range"] = lambda: (span("camera says ", "dim") + span(rng, "fg")
                                          + span("  (in steps of 1,000) ", "dim")
                                          + (span("✗", "g5") if bad else span("✓", "g1")))
            elif rng:
                c["big"] = rng
                c["src"] = lambda: span("canon only reports this in steps of 1,000", "dim")
            if bad:
                c["note"] = lambda: span("✗ the two readings disagree. please report this, with the "
                                         "output of canon-shuttercount -v.", "g5")
            elif exact is None and not rng:
                c["note"] = lambda: span("✗ couldn't find a shutter count on this camera.", "g5")
            elif needs_a_photo(result):
                c["note"] = lambda: (span("⚠ ", "g4") + span("for the exact count, take one jpeg photo and "
                                                             "press ", "fg") + span("r", "hot", True)
                                     + span(" again.", "fg"))
            c["stats"] = {
                "camera": span(short, "acc"), "firmware": span(result["firmware"], "acc"),
                "usb": span(f"{key[0]}:{key[1]}", "acc"),
                "exact count": span(f"{exact:,}", "acc") if exact is not None else "",
                "camera says": span(rng, "acc") if rng else "",
                "agrees": (span("no ✗", "g5") if bad else span("yes ✓", "g1")) if exact is not None and rng else "",
                "source": span(where if exact is not None else "camera", "acc") if (exact is not None or rng) else "",
                "read at": span(time.strftime("%H:%M:%S"), "acc"),
            }
            self.count = c
            self._render_count()
            lines = [f"{full} (firmware {result['firmware']})"]
            if exact is not None:
                lines.append(f"Shutter count: {exact:,} (exact, from {where})")
                self.log(f"{short}: {exact:,} exact, from {where}")
            if rng:
                lines.append(f"Camera says: {rng} (in steps of 1,000)")
                self.log(f"{short}: camera says {rng}")
            if bad:
                self.log("the two readings disagree", "g5")
            self.result_text = "\n".join(lines) if (exact is not None or rng) else ""
            self._refresh_actions()

        def show_headsup(self, kind):
            self.need_fix = kind == "permission"
            if not self.need_fix:
                self.headsup.hide()
                return
            self.headsup.set_info("usb permission")
            self.h_text.set(lambda: (
                span("linux won't let you open the camera yet. it needs a one-time rule for canon "
                     "cameras. press ", "fg") + span("u", "hot", True)
                + span(" to add it (asks for your password), or run this in a terminal. then unplug "
                       "and replug the camera.", "fg")))
            self.headsup.show()

        # ---- photo files ------------------------------------------------------

        def pick_files(self):
            if self.busy:
                return
            start = os.path.expanduser("~/Pictures")
            dlg = PhotoPicker(self, start if os.path.isdir(start) else os.path.expanduser("~"))
            if dlg.exec() == QtWidgets.QDialog.Accepted:
                self.read_files(dlg.chosen)

        def read_files(self, paths):
            paths = _expand(paths)
            if not paths:
                self.log("no jpeg or cr3 photos in what you dropped.", "g4")
                return
            if self.busy:
                return
            n = len(paths)
            self.log(f"reading {n} photo{'s' if n != 1 else ''}…", "fg")
            self._set_busy(f"reading {n} photo{'s' if n != 1 else ''}…")
            self._run(_read_files, paths)

        def done_read_files(self, results, err):
            self._set_busy(None)
            if err is not None:
                self.log(str(err), "g5")
                return
            good = [(p, n) for p, n, e in results if e is None]
            for p, n, e in results:
                self.log(f"{os.path.basename(p)}: {n:,}" if e is None else f"{os.path.basename(p)}: {e}",
                         "g1" if e is None else "g5")
            if not good:
                self.count = {"state": "error", "info": "photos", "note": lambda: (
                    span("✗ ", "g5") + span("none of these photos hold a shutter count. only photos "
                                            "straight from a canon r100 do (not edited or exported).", "fg"))}
                self.result_text = ""
                self._render_count()
                self._refresh_actions()
                return
            path, n = max(good, key=lambda x: x[1])
            base = os.path.basename(path)
            many = len(good) > 1
            self.count = {
                "state": "result", "info": f"{len(good)} photo{'s' if many else ''}",
                "model": "from photo files", "big": f"{n:,}",
                "src": lambda: (span("exact · from ", "dim") + span(base, "fg")
                                + (span(f"  (highest of {len(good)})", "dim") if many else "")),
                "stats": {"exact count": span(f"{n:,}", "acc"), "source": span(base, "acc"),
                          "read at": span(time.strftime("%H:%M:%S"), "acc")},
            }
            self._render_count()
            self.result_text = "\n".join(f"{os.path.basename(p)}: {c:,}" for p, c in good)
            self._refresh_actions()

        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()

        def dropEvent(self, e):
            self.read_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

        # ---- other actions ----------------------------------------------------

        def copy_result(self):
            if self.result_text:
                QtWidgets.QApplication.clipboard().setText(self.result_text)
                self.log(f"copied {len(self.result_text)} chars of result")

        def copy_command(self):
            QtWidgets.QApplication.clipboard().setText(UDEV_COMMAND)
            self.log("copied the usb rule command. paste it in a terminal.")

        def fix_permissions(self):
            if self.busy:
                return
            if not shutil.which("pkexec"):
                self.show_headsup("permission")
                self.log("pkexec isn't installed, so i can't ask for your password. "
                         "use the command under heads up.", "g4")
                return
            self.log("adding the usb rule (asks for your password)…", "fg")
            self._set_busy("waiting for your password…")
            self._run(_fix_permissions)

        def done_fix_permissions(self, ok, err):
            self._set_busy(None)
            if err is not None:
                self.log(f"couldn't add the usb rule: {err}", "g5")
            elif not ok:
                self.log("cancelled. nothing changed.", "g4")
            else:
                self.show_headsup(None)
                self.count = {"state": "empty"}
                self._render_count()
                self.log("usb rule added. unplug the camera, plug it back in, then press r.")

        def keyPressEvent(self, e):
            k = e.key()
            if k in (Qt.Key_Return, Qt.Key_Enter):
                return self.read()
            if k in (Qt.Key_Up, Qt.Key_K) and not (self.headsup.isVisible() and k == Qt.Key_K):
                return self.move_sel(-1)
            if k in (Qt.Key_Down, Qt.Key_J):
                return self.move_sel(1)
            if e.modifiers() & Qt.ControlModifier:
                return super().keyPressEvent(e)
            ch = e.text().lower()
            if e.modifiers() & Qt.AltModifier:
                ch = QtGui.QKeySequence(k).toString().lower()
            if ch == "k" and self.headsup.isVisible():
                return self.copy_command()
            row = self.actions.get(ch)
            if row and row.isEnabled():
                return row.on_click()
            super().keyPressEvent(e)


def stylesheet():
    r = min(T["r"], 6)
    return f"""
    * {{ background:{T['bg']}; color:{T['fg']}; }}
    QLabel {{ background:transparent; }}
    QLabel#cmd {{ color:{T['fg']}; border:1px solid {T['b0']}; border-radius:{r}px; padding:8px; }}
    QTextEdit, QListWidget {{ border:0; selection-background-color:{T['sel_bg']}; selection-color:{T['sel_fg']}; }}
    QScrollBar:vertical {{ background:transparent; width:9px; margin:0; }}
    QScrollBar::handle:vertical {{ background:{_rgba('dim', 0.7)}; min-height:24px; border-radius:{min(r, 4)}px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height:0; background:transparent; }}
    QScrollBar:horizontal {{ height:0; }}
    QToolTip {{ color:{T['fg']}; background:{T['bg']}; border:1px solid {T['b0']}; }}
    """


def _rgba(token, a):
    c = QtGui.QColor(T[token])
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def palette():
    pal = QtGui.QPalette()
    for role, tok in ((QtGui.QPalette.Window, "bg"), (QtGui.QPalette.Base, "bg"), (QtGui.QPalette.Text, "fg"),
                      (QtGui.QPalette.WindowText, "fg"), (QtGui.QPalette.Button, "bg"),
                      (QtGui.QPalette.ButtonText, "fg"), (QtGui.QPalette.Highlight, "sel_bg"),
                      (QtGui.QPalette.HighlightedText, "sel_fg"), (QtGui.QPalette.ToolTipBase, "bg"),
                      (QtGui.QPalette.ToolTipText, "fg")):
        pal.setColor(role, color(tok))
    return pal


def make_icon(size=256):
    """App icon: the wordmark's outline "S" on the theme background."""
    pm = QtGui.QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setBrush(QtGui.QColor("#000000"))
    p.setPen(QtGui.QPen(QtGui.QColor(theme.THEMES["kvm"]["b0"]), size / 64))
    p.drawRoundedRect(QtCore.QRectF(size * 0.04, size * 0.04, size * 0.92, size * 0.92), size * 0.14, size * 0.14)
    unit = size / 10.5
    path = outline_path("S", unit, unit * 0.9)
    r = path.boundingRect()
    path.translate(size / 2 - r.center().x(), size / 2 - r.center().y())
    b = path.boundingRect()
    g = QtGui.QLinearGradient(b.topLeft(), b.bottomRight())
    g.setColorAt(0, QtGui.QColor(theme.THEMES["kvm"]["g1"]))
    g.setColorAt(1, QtGui.QColor(theme.THEMES["kvm"]["g3"]))
    p.setPen(QtGui.QPen(QtGui.QBrush(g), size / 40))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.end()
    return pm


def main(argv=None):
    try:
        _qt()
    except ImportError:
        print("error: the window needs PySide6 (pip install PySide6-Essentials). "
              "the command-line tool works without it.", file=sys.stderr)
        return 2
    _define_widgets()
    _define_picker()
    _define_main()
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("shuttercount")
    app.setDesktopFileName("canon-shuttercount")
    app.setStyle("Fusion")
    for f in ("JetBrainsMonoNL-Regular.ttf", "JetBrainsMonoNL-Bold.ttf"):
        QtGui.QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, f))
    app.setFont(font())
    app.setWindowIcon(QtGui.QIcon(make_icon()))
    win = Main()
    app.aboutToQuit.connect(win.shutdown)
    win.show()
    shot = os.environ.get("SHUTTERCOUNT_SCREENSHOT")  # dev aid: save a picture of the window and quit
    if shot:
        def grab():
            win.grab().save(shot)
            app.quit()
        QtCore.QTimer.singleShot(int(os.environ.get("SHUTTERCOUNT_SCREENSHOT_MS", "3000")), grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
