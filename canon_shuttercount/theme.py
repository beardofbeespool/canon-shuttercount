"""Color tokens shared by the window and the terminal output.

Values follow the house design language (kvm / navy / phosphor / amber). Token names
match the spec with '-' written as '_' (b-dirty -> b_dirty, sel-bg -> sel_bg).
Panel kinds: dirty = source, clean = result, stats = numbers, win = selections and
warnings, act = actions, con = console, b0 = neutral frame.
"""

from __future__ import annotations

import os

THEMES = {
    "kvm": dict(
        bg="#000000", fg="#d9d9d9", dim="#767676", b0="#9a9a9a", b_dirty="#9a9a9a",
        b_clean="#8aa561", b_stats="#9170d6", b_win="#d0806f", b_act="#5fa8b8", b_con="#767676",
        acc="#f2f2f2", hot="#ff6b6b", sel_bg="#d0806f", sel_fg="#000000", g1="#35c07a",
        g2="#8bd04a", g3="#e2d24a", g4="#f0a03a", g5="#ef5350", r=9, scan=0.0, glow=0.0,
    ),
    "navy": dict(
        bg="#1a1d2d", fg="#c9cee6", dim="#656b91", b0="#cfd3e8", b_dirty="#cfd3e8",
        b_clean="#cfd3e8", b_stats="#cfd3e8", b_win="#cfd3e8", b_act="#cfd3e8", b_con="#656b91",
        acc="#dfe3f7", hot="#7d8fe0", sel_bg="#ff5fa2", sel_fg="#1a1d2d", g1="#6ee7a8",
        g2="#8fe3c4", g3="#a9a4f2", g4="#d98bd8", g5="#ff6fa8", r=11, scan=0.0, glow=0.0,
    ),
    "phosphor": dict(
        bg="#030905", fg="#b6f5c8", dim="#3d7a54", b0="#2c8a55", b_dirty="#2c8a55",
        b_clean="#3fdc7a", b_stats="#2c8a55", b_win="#2c8a55", b_act="#2c8a55", b_con="#256b44",
        acc="#5dff9a", hot="#e6ff6b", sel_bg="#5dff9a", sel_fg="#04140a", g1="#1fb6a8",
        g2="#3fdc6e", g3="#d7e04a", g4="#f0a53a", g5="#f0535a", r=0, scan=0.16, glow=0.55,
    ),
    "amber": dict(
        bg="#0a0600", fg="#ffcf7a", dim="#8a6a2c", b0="#8a6420", b_dirty="#8a6420",
        b_clean="#ffb000", b_stats="#8a6420", b_win="#8a6420", b_act="#8a6420", b_con="#6b4d18",
        acc="#ffb000", hot="#ffe08a", sel_bg="#ffb000", sel_fg="#120a00", g1="#ffd36b",
        g2="#ffc247", g3="#ffb000", g4="#ff8a1f", g5="#ff4d2e", r=0, scan=0.18, glow=0.50,
    ),
}
ORDER = ["kvm", "navy", "phosphor", "amber"]
DEFAULT = "kvm"


def _config_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "canon-shuttercount", "theme")


def load_name() -> str:
    """SHUTTERCOUNT_THEME wins, then the theme last picked in the window, then kvm."""
    name = os.environ.get("SHUTTERCOUNT_THEME", "").strip().lower()
    if name in THEMES:
        return name
    try:
        with open(_config_file(), encoding="utf-8") as f:
            name = f.read().strip().lower()
    except OSError:
        name = ""
    return name if name in THEMES else DEFAULT


def save_name(name: str) -> None:
    path = _config_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(name + "\n")
    except OSError:
        pass  # a theme that doesn't stick is not worth an error


def next_name(name: str) -> str:
    return ORDER[(ORDER.index(name) + 1) % len(ORDER)] if name in ORDER else DEFAULT
