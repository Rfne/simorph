"""Тесты темы оформления: контраст подписей и правила QSS (T2-01).

Жалоба на тёмную тему касалась кнопок: подпись выключенной кнопки сливалась
с фоном. Поэтому проверяется контраст ``ButtonText`` из группы ``Disabled``
относительно фона кнопки (не ниже 4.5:1, уровень AA) и наличие правил QSS
для обычной, наведённой и выключенной кнопки.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QPalette

from simorph.ui import theme


def _luminance(color: QColor) -> float:
    """Относительная яркость цвета по WCAG 2.1."""
    channels = []
    for value in (color.redF(), color.greenF(), color.blueF()):
        channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(first: QColor, second: QColor) -> float:
    """Отношение контраста двух цветов (1:1 … 21:1)."""
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.unit
@pytest.mark.parametrize("name", [theme.DARK, theme.LIGHT])
def test_disabled_button_text_is_readable(name: str) -> None:
    palette = theme.build_palette(name)
    disabled = QPalette.ColorGroup.Disabled

    text = palette.color(disabled, QPalette.ColorRole.ButtonText)
    background = palette.color(QPalette.ColorRole.Button)

    assert _contrast(text, background) >= 4.5


@pytest.mark.unit
@pytest.mark.parametrize("name", [theme.DARK, theme.LIGHT])
def test_disabled_text_is_not_muted(name: str) -> None:
    palette = theme.build_palette(name)
    disabled = QPalette.ColorGroup.Disabled

    muted = palette.color(QPalette.ColorRole.PlaceholderText)
    disabled_text = palette.color(disabled, QPalette.ColorRole.Text)

    assert disabled_text != muted


@pytest.mark.unit
@pytest.mark.parametrize("name", [theme.DARK, theme.LIGHT])
def test_stylesheet_describes_button_states(name: str) -> None:
    qss = theme.stylesheet(name)

    assert "QPushButton {" in qss
    assert "QPushButton:hover" in qss
    assert "QPushButton:pressed" in qss
    assert "QPushButton:disabled" in qss


@pytest.mark.unit
def test_dark_stylesheet_uses_dark_button_colors() -> None:
    qss = theme.stylesheet(theme.DARK)

    assert "#33363b" in qss  # фон кнопки
    assert "#b3b9c2" in qss  # подпись выключенной кнопки
    assert "#1e1f22" not in qss  # фон окна не подменяет фон кнопки


@pytest.mark.unit
def test_resolve_theme_falls_back_to_dark() -> None:
    assert theme.resolve_theme("neon") == theme.DARK
    assert theme.resolve_theme(theme.SYSTEM, system_dark=False) == theme.LIGHT
