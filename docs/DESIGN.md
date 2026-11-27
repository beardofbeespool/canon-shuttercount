# shuttercount — design language

How the window (`canon-shuttercount gui`) and the terminal output look, feel and read.

This is the **house design language** first written for Laundromat (v0.4.6 brief), applied to this app. The shared
rules (tokens, panels, controls, voice) are the same; the screens and panel mapping below are this app's own. If the
two ever disagree on a shared rule, decide which one is right and update both.

![The main window in the kvm theme, no camera plugged in](screenshots/main.png)

Code map: colors live in `canon_shuttercount/theme.py`, the window in `gui.py`, terminal output in `term.py`.

---

## 0. What the app is

A local, read-only Linux tool that reads the shutter count of a Canon EOS camera over USB, or from photos already on
the computer. Nothing is written to the camera, nothing leaves the machine. The user plugs in a camera, presses `r`,
and wants one big honest number, plus enough detail to trust it.

Surfaces:
- **Main window**: banner, the big **count**, a **console** under it, and a side column with **stats**, **cameras**
  and **actions**. A **heads up** panel appears only when something needs the user (USB permission).
- **Photo picker**: the app's own file chooser (never the OS one) for opening JPEG / CR3 photos.
- **Terminal output**: the same panels drawn with box characters when printing to a real terminal.

## 1. The look in one paragraph

A **btop-style terminal UI**. One monospace font at one size. Everything sits inside thin 1px rounded (or square)
borders with the panel's title written *into* the top border, like `╭─┤ count · eos r100 ├────╮`. Each kind of panel
has its own border color, so color tells you what a box holds. Keyboard shortcuts are shown as a red letter in front of
the label. Selection and hover are a solid colored bar across the row. Activity is a braille spinner and a `▁▂▃▅▇`
sparkline. No web-form look, no desktop-dialog look, no icons, no emoji.

## 2. Principles (load-bearing)

1. **Everything is a titled panel.** Main window, picker, terminal output. Title lives in the border.
2. **Color means something.** A border color says what is inside (section 4). Never decorative.
3. **Themeable by tokens only.** Every color is a named token in `theme.py`, so all four themes work.
4. **Keyboard first.** Every action has a visible hot letter. Nothing requires the mouse.
5. **Nothing OS-default.** Checkboxes are `[ ]` / `[x]`, the file picker is drawn in style, the Qt style is Fusion
   repainted from the tokens. A stock control is a bug.
6. **Fills the window, no dead space.** Layouts flex; the side column scrolls on short windows; under 900px wide it
   becomes one column.
7. **Lowercase, terse, a little cheeky** (section 9).
8. **Honest.** Read-only and offline, and it says so. When the two counters disagree, show it in red and ask for a
   report; never hide or "pick" a number. Say when a count is only rounded to 1,000.

## 3. Themes and color tokens

Four themes, cycled with `h` and remembered in `~/.config/canon-shuttercount/theme` (or forced with
`SHUTTERCOUNT_THEME`). Token names are the Laundromat spec's with `-` written as `_` (`b-dirty` → `b_dirty`).

| token | meaning |
|---|---|
| `bg` | window and panel background (also fills behind a border title so it "cuts" the line) |
| `fg` | normal text |
| `dim` | secondary text: hints, labels, notes, empty values (`–`) |
| `b0` | neutral border: banner, picker frame, inputs |
| `b_dirty` | border of **source / input** panels |
| `b_clean` | border of **result** panels |
| `b_stats` | border of **numbers** panels |
| `b_win` | border of **selections / warnings** panels |
| `b_act` | border of **actions** panels |
| `b_con` | border of **console / log** panels |
| `acc` | accent: panel title text, values, focus, primary action |
| `hot` | the hot-key letter, key names in hints |
| `sel_bg` / `sel_fg` | the solid selection/hover bar and the text on it (always a pair) |
| `g1`…`g5` | good → bad. g1 = ok / checked / ✓, g4 = caution / ⚠, g5 = error / ✗ |
| `r` | corner radius (px) |
| `scan` | CRT scanline strength (0 = off) |
| `glow` | outline-lettering glow strength (0 = none) |

Laundromat's `ph-bg`, `ph-fg` and `blk-bg` (redaction chips) are not used here.

### Current values

| token | kvm (default) | navy | phosphor | amber |
|---|---|---|---|---|
| bg | `#000000` | `#1a1d2d` | `#030905` | `#0a0600` |
| fg | `#d9d9d9` | `#c9cee6` | `#b6f5c8` | `#ffcf7a` |
| dim | `#767676` | `#656b91` | `#3d7a54` | `#8a6a2c` |
| b0 | `#9a9a9a` | `#cfd3e8` | `#2c8a55` | `#8a6420` |
| b_dirty | `#9a9a9a` | `#cfd3e8` | `#2c8a55` | `#8a6420` |
| b_clean | `#8aa561` | `#cfd3e8` | `#3fdc7a` | `#ffb000` |
| b_stats | `#9170d6` | `#cfd3e8` | `#2c8a55` | `#8a6420` |
| b_win | `#d0806f` | `#cfd3e8` | `#2c8a55` | `#8a6420` |
| b_act | `#5fa8b8` | `#cfd3e8` | `#2c8a55` | `#8a6420` |
| b_con | `#767676` | `#656b91` | `#256b44` | `#6b4d18` |
| acc | `#f2f2f2` | `#dfe3f7` | `#5dff9a` | `#ffb000` |
| hot | `#ff6b6b` | `#7d8fe0` | `#e6ff6b` | `#ffe08a` |
| sel_bg | `#d0806f` | `#ff5fa2` | `#5dff9a` | `#ffb000` |
| sel_fg | `#000000` | `#1a1d2d` | `#04140a` | `#120a00` |
| g1 | `#35c07a` | `#6ee7a8` | `#1fb6a8` | `#ffd36b` |
| g2 | `#8bd04a` | `#8fe3c4` | `#3fdc6e` | `#ffc247` |
| g3 | `#e2d24a` | `#a9a4f2` | `#d7e04a` | `#ffb000` |
| g4 | `#f0a03a` | `#d98bd8` | `#f0a53a` | `#ff8a1f` |
| g5 | `#ef5350` | `#ff6fa8` | `#f0535a` | `#ff4d2e` |
| r | 9 | 11 | 0 (square) | 0 (square) |
| scan | 0 | 0 | 0.16 | 0.18 |
| glow | 0 | 0 | 0.55 | 0.50 |

Theme character: **kvm** = black terminal, six distinct border hues. **navy** = soft dark blue, one border color for
everything but the console, pink selection. **phosphor** = green CRT, square, scanlines, glow. **amber** = amber CRT,
square, scanlines, glow. The *mapping* of meaning → token is identical in all four.

## 4. Panels and what their color means

| panel | kind | number | holds |
|---|---|---|---|
| `shuttercount v…` (banner) | b0 | ⁰ | wordmark, tagline, status dots, sparkline, clock |
| `count` | clean | ¹ | the result: the big number, model, source, the camera's rounded range |
| `stats` | stats | ² | camera, firmware, usb, exact count, camera says, agrees, source, read at |
| `cameras` | win | ³ | the cameras found on USB; the selected one is the solid bar |
| `actions` | act | ⁴ | every command, as action rows |
| `console` | con | ⁵ | timestamped log of what happened |
| `heads up` | win | – | warnings that need the user (USB permission rule) |
| picker frame `open photos` | b0 | – | the picker itself |
| picker `places` | win | – | home, pictures, downloads, desktop, mounted drives (camera cards marked `(card)`), `/` |
| picker `files` | dirty | – | the source: photos you can pick |

Panel anatomy:
- 1px border in the kind's color, corner radius `r`.
- Title on the top border, background `bg` so it breaks the line, wrapped in `┤ ├`. Title text in `acc`.
- Title is a **lowercase noun**. Extra info after ` · ` in `dim` (`count · eos r100`). Main-window panels carry a
  superscript number (`¹count`).
- Optional right-side title on the same border (the banner's `usb ● · no camera ● · read-only ●`).

## 5. Type, spacing, shape

- Font: bundled JetBrains Mono NL (`canon_shuttercount/fonts`), then JetBrains Mono, Fira Code, Cascadia Code,
  DejaVu Sans Mono, monospace. **13px, line-height 1.45**. Small print (footer hints) 12px.
- The wordmark and the big count are **outline stroke lettering** drawn by the app (gradient `g1` → `g3`), not a font.
- Bold only for hot letters and the primary action.
- Gap between panels **14px**. Side column **300px**. Console **138px** tall. One column under **900px**.
- Inputs and inline boxes use `min(r, 6px)` corners, so square themes stay square and round themes never get pills.
- Dividers are 1px dashed `dim`.

## 6. Controls

| control | looks like | behaviour |
|---|---|---|
| **action row** | `r read shutter count` — hot letter, label | hover = solid `sel_bg` bar, text `sel_fg`; disabled = `dim`, no bar |
| primary action | same, label bold | one per view; Enter runs it (`r` in the main window, `o` in the picker) |
| list row | plain row | hover = 35% tint of `sel_bg`; selected = solid bar |
| checkbox | `[ ]` / `[x]`, checked in `g1` | picker files; space toggles |
| numbers | dim label left, `acc` value right, `–` when empty | the stats panel |
| status dot | `●` in g1 / g4 / g5 | banner: usb, camera, read-only |
| results | `✓` (g1), `⚠` (g4), `✗` (g5) | the agreement check, notes, errors |
| sparkline | `▁▂▃▄▅▆▇█` in `g1` | banner activity |
| spinner | braille `⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏`, drawn as dots so it never needs a fallback font | busy state |
| command box | bordered `b0` box with a shell command | heads up; `k` copies it |

### Keys

Main window: `r` read (also Enter) · `↑ ↓` or `k j` pick a camera · `o` open photos · `y` copy result ·
`u` usb permissions · `c` clear console · `h` theme · `q` quit · `k` copy the command (only while heads up shows).
Alt+letter works too. Picker: `o` open (Enter) · `a` all photos here · `c` cancel · space toggles · backspace goes up.

## 7. Layout

- **Main window** (1280×760 by default): banner across the top; left column = `count` (grows) over `console`; right
  column = `stats`, `cameras`, `actions`. `heads up` slots in under `count` only when needed. The footer line shows
  the key hints and `nothing leaves this machine`, and never scrolls.
- **Picker** (up to 1000×620, inside the main window): `places` and `files`, then the dialog footer — dashed rule,
  action rows on the left (primary first, `cancel` last), key hint on the right. The footer never scrolls.
- **Terminal**: the same panel drawing, at most 64 columns wide. Plain text when piped (for scripts), and no color
  with `NO_COLOR` or `TERM=dumb`. Uses the theme picked in the window.

## 8. Motion and effects

Only: the blinking banner cursor, the braille spinner, the sparkline, and on CRT themes the scanlines and glow. No
transitions, no other animation.

## 9. Voice and wording

Lowercase, terse, a little cheeky, never at the user's expense. Hints explain *why* in one clause.

- Voice: `count your clicks` · `read-only` · `no shutters were harmed` · `nothing leaves this machine`.
- Say what happens to the camera: `reading… this takes a few seconds. the camera stays as it is.`
- Honest about precision: `canon only reports this in steps of 1,000`.
- Problems say what to do next: `for the exact count, take one jpeg photo and press r again.`
- Numbers with separators and units: `21,384`, `21,001–22,000`, `in steps of 1,000`.
- Chrome text is lowercase; product and format names keep their case only in data (`JPEG`, `CR3`, filenames).

## 10. Anti-patterns

- Headings plus plain boxed groups instead of titled panels.
- OS file dialogs, stock checkboxes, blue focus rings, system fonts.
- Commands drawn as bordered pill buttons. Title Case or Sentence case in chrome.
- Colors that are not tokens. Red used as decoration.
- Hover bars that black out the text or make the hot letter unreadable.
- Showing only one of the two counters when they disagree.
- Anything that implies the app writes to the camera or sends data anywhere.
