# Keyboard and screen readers

Everything in the MeegXer window can be done without a mouse, and every
control the keyboard reaches has a name a screen reader says (WCAG 2.2:
2.1.1 *Keyboard*, 2.4.7 *Focus visible*, 4.1.2 *Name, role, value*). This
page lists the keys, how the window marks where the keyboard is, and what a
screen reader hears.

On macOS, read Ctrl as ⌘.

## Moving around

- **Tab** and **Shift+Tab** go from control to control: the toolbar, each
  strip and probe tap in the chain, the strip settings, the plots' toolbars.
- **Space** or **Enter** presses the button the keyboard is on; on a drop-down
  list, Space opens it.
- Where the keyboard is, is marked: a ring inside a strip, a button drawn
  inverted (its text colour as its background), a field with an accent
  border. A click is not marked, so the window does not light up whatever was
  last clicked.

## The main window

| Keys | What they do |
|---|---|
| Space | Start, or run offline, when nothing runs; stop when it runs. On a focused button or drop-down list, Space presses or opens it instead, and a text field keeps its spaces. |
| Ctrl+N | A new pipeline from a template |
| Ctrl+O | Open a pipeline |
| Ctrl+S | Save the pipeline |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z, Ctrl+Y | Redo |
| Ctrl+, | Settings |

## The chain

Tab reaches every strip and every probe tap between two strips. On one:

| Keys | What they do |
|---|---|
| ← → | The previous or next strip or tap |
| Home, End | The first or last one in the chain |
| Enter, Space (on a strip) | Select the strip: its settings open on the right |
| Delete, Backspace (on a strip) | Remove the strip (Ctrl+Z brings it back). The input strip stays. |
| Enter (on a tap) | Show or hide that point of the chain in the signal view |
| Shift+Enter, Shift+F10, Menu key (on a tap) | Make that tap *Main* |

The **+** after each strip inserts a strip there, and *Add strip* adds one at
the end; both open the strip menu, which the arrow keys and Enter work.

## Reviewing a recording

In the review window (marking bad spans, or checking a detector's
suggestions):

| Keys | What they do |
|---|---|
| ← → | The previous or next review point, else the previous or next page |
| PgUp, PgDown | The previous or next page |
| A | Mark the selected span with the label chosen |
| R | Mark the selected span as rejected |
| 1 … 9 | Mark the selected span with that label of the palette |
| Y | Yes to the suggestion shown, then the next |
| N | No to the suggestion shown (when checking suggestions), else the next part not yet reviewed |
| E | Keep the suggestion shown, with its span selected to retime it and its label to change |
| Delete | Remove the mark the span is on, else the rows chosen in the table |
| Escape | Clear the selection |
| Ctrl+Z | Undo |

## Reviewing epochs

| Keys | What they do |
|---|---|
| ← → | The previous or next epoch |
| PgUp, PgDown | The previous or next page of epochs |
| A | Accept the selected epoch |
| R | Reject the selected epoch |
| Space | Accept or reject: the other of the two |
| L | Give the selected epoch the label typed in the label field |
| 1 … 9 | Give it that label of the palette |
| Ctrl+Z | Undo |

## What a screen reader says

MeegXer's controls are Qt widgets, which speak to NVDA and Narrator on
Windows, VoiceOver on macOS and Orca on Linux.

- **A strip** says its name, its group and its place in the chain
  ("High-pass, preprocessing strip, 2 of 5"), then its status (the colour of
  its light, in words), whether it is selected, any problem, and its
  settings.
- **A probe tap** says the strip it follows and whether it is shown in the
  signal view, and its keys.
- **The symbol buttons** say what they do: ↶ *Undo*, ↷ *Redo*, ☀ *Switch to a
  light (or dark) theme*, ⚙ *Settings*, ? *About MeegXer*, ◀ ▶ *Previous* and
  *Next*, ✕ *Remove* and the strip's name, + *Insert a strip after* the
  strip's name.
- **A field** says its label, in the strip settings and in *Settings*; every
  drop-down list has a name of its own (on Linux, Orca says its value too).
- The plots are named (*Signal plot*), but what they draw is not read out:
  the signal, spectrum and head plots are pictures. Their numbers are in the
  files a run writes (`docs/COMMAND_LINE.md`, `docs/PYTHON_API.md`).

## Seeing the window

- **High-contrast themes:** *High contrast dark* and *High contrast light*
  (*Settings → Appearance → Theme*, or `meegxer-gui --theme
  high-contrast-dark`) keep text at 7:1 or more against its background and
  borders, status and strip colours at 3:1 or more. *Follow the system* picks
  one of them when the operating system asks for more contrast (Windows
  contrast themes, macOS *Increase contrast*), and follows the system's
  changes while the window is open.
- **Text size:** *Settings → Appearance → Text size* (`appearance.scale`).

Both are in `docs/SETTINGS.md`.
