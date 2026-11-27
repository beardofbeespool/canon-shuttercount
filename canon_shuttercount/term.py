"""Terminal output in the same design language as the window: titled panels, theme tokens.

Used only when writing to a real terminal; piped output stays plain text for scripts.
Respects NO_COLOR and TERM=dumb. The theme is the one picked in the window (or SHUTTERCOUNT_THEME).
"""

from __future__ import annotations

import os
import shutil
import sys
import textwrap
import threading
import unicodedata

from . import theme

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MAX_W = 64


def _w(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


class Term:
    def __init__(self, stream=None):
        self.stream = stream or sys.stdout
        self.tty = self.stream.isatty()
        self.color = self.tty and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
        self.t = theme.THEMES[theme.load_name()]
        cols = shutil.get_terminal_size((80, 24)).columns
        self.width = max(36, min(MAX_W, cols - 1))

    # one colored run: (text, token, bold)
    def c(self, text, tok="fg", bold=False):
        if not self.color or not text:
            return text
        h = self.t[tok].lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f"\x1b[{'1;' if bold else ''}38;2;{r};{g};{b}m{text}\x1b[0m"

    def _runs(self, runs):
        return "".join(self.c(*r) for r in runs), sum(_w(r[0]) for r in runs)

    def panel(self, kind, title, rows, info=""):
        """rows: ("kv", label, [runs]) · ("text", [runs]) · ("wrap", text, tok) · ("rule",) · ("blank",)"""
        W = self.width
        inner = W - 4
        bc = "b0" if kind == "b0" else "b_" + kind
        b = lambda s: self.c(s, bc)  # noqa: E731
        head, hw = self._runs([(" " + title, "acc")] + ([(" · " + info, "dim")] if info else []) + [(" ", "fg")])
        out = [b("╭─┤") + head + b("├" + "─" * max(1, W - 5 - hw) + "╮")]

        def line(text, width):
            out.append(b("│") + " " + text + " " * max(0, inner - width) + " " + b("│"))

        for row in rows:
            kind_ = row[0]
            if kind_ == "kv":
                label, runs = row[1], row[2]
                val, vw = self._runs(runs)
                gap = max(1, inner - _w(label) - vw)
                line(self.c(label, "dim") + " " * gap + val, _w(label) + gap + vw)
            elif kind_ == "text":
                txt, tw = self._runs(row[1])
                line(txt, tw)
            elif kind_ == "wrap":
                for part in textwrap.wrap(row[1], inner) or [""]:
                    line(self.c(part, row[2]), _w(part))
            elif kind_ == "rule":
                dash = ("- " * inner)[:inner]
                line(self.c(dash, "dim"), inner)
            else:
                line("", 0)
        out.append(b("╰" + "─" * (W - 2) + "╯"))
        return "\n".join(out)

    def hint(self, text):
        return " " + self.c(text, "dim")

    def write(self, text):
        print(text, file=self.stream)


class Spinner:
    """Braille spinner on stderr while something slow runs. Does nothing off a terminal."""

    def __init__(self, label):
        self.label = label
        self.err = Term(sys.stderr)
        self.on = self.err.color
        self.stop = threading.Event()
        self.thread = None

    def __enter__(self):
        if self.on:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        return self

    def _run(self):
        i = 0
        while not self.stop.wait(0.08):
            sys.stderr.write("\r " + self.err.c(SPIN[i % len(SPIN)], "acc") + " " + self.err.c(self.label, "dim"))
            sys.stderr.flush()
            i += 1

    def __exit__(self, *exc):
        if self.thread:
            self.stop.set()
            self.thread.join()
            sys.stderr.write("\r\x1b[2K")
            sys.stderr.flush()
