"""The high-contrast themes (docs/SETTINGS.md, M12.8 accessibility): their
contrast against WCAG 2.2, the ``system`` theme choosing them when the
operating system asks for more contrast, and the quick switch keeping them."""

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import Qt

from meegxer.gui import main_window
from meegxer.gui.main_window import MainWindow, resolve_theme
from meegxer.gui.settings_dialog import THEMES
from meegxer.gui.theme import BUILTIN, Theme, load_theme

HIGH = ("high-contrast-dark", "high-contrast-light")


def luminance(colour: str) -> float:
    """Relative luminance (WCAG 2.2, the definition under 1.4.3)."""
    channels = [int(colour.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    """WCAG contrast ratio, (L1 + 0.05) / (L2 + 0.05), lighter over darker."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_the_ratio_matches_wcag_s_own_examples() -> None:
    assert ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize("name", HIGH)
def test_high_contrast_text_reaches_7_to_1(name: str) -> None:
    """Text, muted text included, at 7:1 or more on every surface it sits on
    (1.4.6, level AAA), and text on the accent (checked buttons, menus)."""
    t = load_theme(name)
    grounds = (t.background, t.surface, t.surface_alt, t.incompatible)
    for text in (t.text, t.text_muted):
        for ground in grounds:
            assert ratio(text, ground) >= 7, (text, ground)
    assert ratio(t.surface, t.accent) >= 7


@pytest.mark.parametrize("name", HIGH)
def test_high_contrast_marks_reach_3_to_1(name: str) -> None:
    """Borders, the accent, status lamps, strip groups, the bypass hatch and the
    plot grid at 3:1 or more (1.4.11, non-text contrast)."""
    t = load_theme(name)
    marks = [t.border, t.accent, t.incompatible_border, t.bypass_hatch,
             t.unknown_channel, *t.status.values(), *t.groups.values()]  # fmt: skip
    for mark in marks:
        assert ratio(mark, t.surface) >= 3, mark
        assert ratio(mark, t.background) >= 3, mark
    assert ratio(t.grid, t.plot_background) >= 3


def test_every_built_in_theme_is_offered_in_settings() -> None:
    assert set(BUILTIN) <= set(THEMES)
    for name in THEMES:
        if name != "system":
            assert isinstance(load_theme(name), Theme)


def system(
    monkeypatch: pytest.MonkeyPatch, scheme: Qt.ColorScheme, contrast: Any
) -> None:
    hints = SimpleNamespace(
        colorScheme=lambda: scheme,
        accessibility=lambda: SimpleNamespace(contrastPreference=lambda: contrast),
    )
    monkeypatch.setattr(
        main_window, "QGuiApplication", SimpleNamespace(styleHints=lambda: hints)
    )


@pytest.mark.parametrize(
    ("scheme", "contrast", "expected"),
    [
        (Qt.ColorScheme.Dark, Qt.ContrastPreference.NoPreference, "Dark"),
        (Qt.ColorScheme.Light, Qt.ContrastPreference.NoPreference, "Light"),
        (Qt.ColorScheme.Dark, Qt.ContrastPreference.HighContrast, "High contrast dark"),
        (
            Qt.ColorScheme.Light,
            Qt.ContrastPreference.HighContrast,
            "High contrast light",
        ),
    ],
)
def test_system_picks_high_contrast_when_asked(
    monkeypatch: pytest.MonkeyPatch,
    scheme: Qt.ColorScheme,
    contrast: Any,
    expected: str,
) -> None:
    system(monkeypatch, scheme, contrast)
    assert resolve_theme("system").name == expected


def window(theme: str, setting: str) -> SimpleNamespace:
    """What toggle_theme and _system_look_changed use of the window."""
    shown: list[str] = []
    return SimpleNamespace(
        theme=load_theme(theme),
        settings={"appearance": {"theme": setting}},
        log=lambda _text: None,
        apply_theme=lambda t: shown.append(t.name),
        shown=shown,
    )


@pytest.mark.parametrize(
    ("start", "after"),
    [
        ("dark", "light"),
        ("light", "dark"),
        ("high-contrast-dark", "high-contrast-light"),
        ("high-contrast-light", "high-contrast-dark"),
    ],
)
def test_the_quick_switch_keeps_high_contrast(start: str, after: str) -> None:
    win = window(start, start)
    MainWindow.toggle_theme(win)  # type: ignore[arg-type]
    assert win.settings["appearance"]["theme"] == after
    assert win.shown == [load_theme(after).name]


def test_a_window_on_system_follows_the_system_s_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    system(monkeypatch, Qt.ColorScheme.Light, Qt.ContrastPreference.HighContrast)
    follows = window("light", "system")
    MainWindow._system_look_changed(follows)  # type: ignore[arg-type]
    assert follows.shown == ["High contrast light"]
    chosen = window("dark", "dark")  # a theme chosen by name stays
    MainWindow._system_look_changed(chosen)  # type: ignore[arg-type]
    assert chosen.shown == []
