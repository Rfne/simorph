"""Одноколоночное дерево проекта: направляющие, шеврон и значение в строке.

``QTreeView`` настраивается без собственных маркеров ветвления
(``setIndentation(0)``, ``setRootIsDecorated(False)``), а всю строку рисует
один делегат. Иначе стандартные индикаторы Qt ложились бы поверх
направляющих.

Уровень показывают вертикальные линии, а не фон строки: фон остаётся фоном
окна, поэтому светлая и тёмная темы работают без переопределения цветов,
а цвет остаётся за смыслом — ошибка, предупреждение, исключение, статус
сцены. Значение стоит в той же строке, что и ключ, и обрезается многоточием;
полный текст — в подсказке.

Плотность меняет набор ролей, которые читает делегат, и не перестраивает
модель: «Компактный» — ключ и значение, «Обычный» — плюс значок типа,
«Подробный» — плюс метаданные.
"""

from __future__ import annotations

from enum import StrEnum

from PySide6.QtCore import (
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QRect,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QMouseEvent,
    QPainter,
    QPalette,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QWidget,
)

from simorph.ui.tree_model import (
    BADGE_ROLE,
    DEPTH_ROLE,
    DETAIL_ROLE,
    EXCLUDED_ROLE,
    LABEL_ROLE,
    TYPE_ROLE,
    VALUE_ROLE,
)

__all__ = [
    "CHEVRON_WIDTH",
    "DENSITY_TITLES",
    "INDENT_WIDTH",
    "ROW_MARGIN",
    "JsonTreeDelegate",
    "JsonTreeView",
    "TreeDensity",
    "chevron_rect",
]

#: Ширина одного уровня отступа.
INDENT_WIDTH = 14

#: Ширина зоны шеврона.
CHEVRON_WIDTH = 14

#: Поле слева и между элементами строки.
ROW_MARGIN = 6

#: Размер значка группы.
ICON_SIZE = 16

#: Индекс, каким его может передать Qt.
IndexLike = QModelIndex | QPersistentModelIndex


class TreeDensity(StrEnum):
    """Плотность строки: что читает делегат, кроме ключа и значения."""

    COMPACT = "compact"
    NORMAL = "normal"
    DETAILED = "detailed"


#: Подписи режимов плотности для тулбара.
DENSITY_TITLES: dict[TreeDensity, str] = {
    TreeDensity.COMPACT: "Компактный",
    TreeDensity.NORMAL: "Обычный",
    TreeDensity.DETAILED: "Подробный",
}

#: Высота строки по режиму плотности.
DENSITY_HEIGHT: dict[TreeDensity, int] = {
    TreeDensity.COMPACT: 20,
    TreeDensity.NORMAL: 24,
    TreeDensity.DETAILED: 24,
}


def chevron_rect(rect: QRect, depth: int) -> QRect:
    """Зона шеврона в строке: по ней щелчок раскрывает ветку."""
    left = rect.left() + ROW_MARGIN + depth * INDENT_WIDTH
    return QRect(left, rect.top(), CHEVRON_WIDTH, rect.height())


def _muted(palette: QPalette) -> QColor:
    """Цвет направляющих и служебных значков: производный от темы."""
    color = QColor(palette.color(QPalette.ColorRole.Mid))
    color.setAlpha(150)
    return color


class JsonTreeDelegate(QStyledItemDelegate):
    """Рисует всю строку дерева: направляющие, шеврон, ключ, значение, значки."""

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        density: TreeDensity = TreeDensity.NORMAL,
    ) -> None:
        super().__init__(parent)
        self._density = TreeDensity(density)

    # --- состояние ------------------------------------------------------

    @property
    def density(self) -> TreeDensity:
        return self._density

    def set_density(self, density: TreeDensity | str) -> None:
        self._density = TreeDensity(density)

    # --- геометрия ------------------------------------------------------

    def sizeHint(self, option: QStyleOptionViewItem, index: IndexLike) -> QSize:
        base = super().sizeHint(option, index)
        depth = int(index.data(DEPTH_ROLE) or 0)
        height = max(base.height(), DENSITY_HEIGHT[self._density])
        return QSize(base.width() + 260 + depth * INDENT_WIDTH, height)

    # --- отрисовка ------------------------------------------------------

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: IndexLike) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.icon = QIcon()
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._paint_row(painter, opt, index)
        finally:
            painter.restore()

    def _paint_row(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: IndexLike,
    ) -> None:
        palette = option.palette
        rect = option.rect
        depth = int(index.data(DEPTH_ROLE) or 0)
        label = str(index.data(LABEL_ROLE) or "")
        value = str(index.data(VALUE_ROLE) or "")
        badge = str(index.data(BADGE_ROLE) or "")
        type_letter = str(index.data(TYPE_ROLE) or "")
        details = str(index.data(DETAIL_ROLE) or "")
        excluded = bool(index.data(EXCLUDED_ROLE))
        expanded = bool(option.state & QStyle.StateFlag.State_Open)
        has_children = index.model().rowCount(index) > 0

        muted = _muted(palette)
        text_color = palette.color(QPalette.ColorRole.Text)

        self._paint_guides(painter, rect, depth, muted)

        x = rect.left() + ROW_MARGIN + depth * INDENT_WIDTH
        if has_children:
            self._paint_chevron(painter, chevron_rect(rect, depth), expanded, muted)
        x += CHEVRON_WIDTH

        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon) and not icon.isNull():
            icon_rect = QRect(
                x, rect.top() + (rect.height() - ICON_SIZE) // 2, ICON_SIZE, ICON_SIZE
            )
            icon.paint(painter, icon_rect)
            x += ICON_SIZE + 4

        if type_letter:
            box = QRect(x, rect.top() + (rect.height() - 16) // 2, 18, 16)
            self._paint_type(painter, box, type_letter, muted, text_color)
            x += 22

        font = self._label_font(option, excluded)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        label_width = metrics.horizontalAdvance(label)
        painter.setPen(muted if excluded else text_color)
        painter.drawText(
            QRect(x, rect.top(), label_width, rect.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            label,
        )
        x += label_width + 10

        right = rect.right() - 4
        if badge:
            badge_width = metrics.horizontalAdvance(badge)
            painter.setPen(QColor("#e5534b"))
            painter.drawText(
                QRect(right - badge_width, rect.top(), badge_width, rect.height()),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                badge,
            )
            right -= badge_width + 8

        if self._density is TreeDensity.DETAILED and details:
            details_text = metrics.elidedText(
                details, Qt.TextElideMode.ElideRight, max(0, right - x)
            )
            details_width = metrics.horizontalAdvance(details_text)
            painter.setPen(muted)
            painter.drawText(
                QRect(right - details_width, rect.top(), details_width, rect.height()),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                details_text,
            )
            right -= details_width + 10

        if not value or self._density is TreeDensity.DETAILED:
            return
        available = right - x
        if available <= 0:
            return
        shown = metrics.elidedText(value, Qt.TextElideMode.ElideRight, available)
        painter.setPen(muted)
        painter.drawText(
            QRect(x, rect.top(), available, rect.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            shown,
        )

    def _paint_guides(
        self,
        painter: QPainter,
        rect: QRect,
        depth: int,
        color: QColor,
    ) -> None:
        """Вертикальная линия на каждый уровень предка."""
        if depth <= 0:
            return
        painter.setPen(color)
        for level in range(depth):
            x = rect.left() + ROW_MARGIN + level * INDENT_WIDTH + INDENT_WIDTH // 2
            painter.drawLine(x, rect.top(), x, rect.bottom())

    def _paint_chevron(
        self,
        painter: QPainter,
        rect: QRect,
        expanded: bool,
        color: QColor,
    ) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        cx = rect.center().x() + 0.5
        cy = rect.center().y() + 0.5
        if expanded:
            points = [QPointF(cx - 3, cy - 1.5), QPointF(cx + 3, cy - 1.5), QPointF(cx, cy + 2.5)]
        else:
            points = [QPointF(cx - 1.5, cy - 3), QPointF(cx + 2.5, cy), QPointF(cx - 1.5, cy + 3)]
        painter.drawPolygon(QPolygonF(points))

    def _paint_type(
        self,
        painter: QPainter,
        rect: QRect,
        letter: str,
        border: QColor,
        text: QColor,
    ) -> None:
        """Буква типа в тонкой рамке без заливки."""
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(border)
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 3.0, 3.0)
        painter.setPen(text)
        font = QFont(painter.font())
        font.setPixelSize(10)
        painter.setFont(font)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), letter)

    def _label_font(self, option: QStyleOptionViewItem, excluded: bool) -> QFont:
        font = QFont(option.font)
        if excluded:
            font.setStrikeOut(True)
        return font


class JsonTreeView(QTreeView):
    """Дерево с одной колонкой и делегатом направляющих."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setIndentation(0)
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(False)
        self.setAllColumnsShowFocus(True)
        self.setExpandsOnDoubleClick(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._delegate = JsonTreeDelegate(self)
        self.setItemDelegate(self._delegate)
        self.header().setStretchLastSection(True)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

    @property
    def delegate(self) -> JsonTreeDelegate:
        return self._delegate

    @property
    def density(self) -> TreeDensity:
        return self._delegate.density

    def set_density(self, density: TreeDensity | str) -> None:
        """Меняет плотность без перестройки модели."""
        self._delegate.set_density(density)
        self.doItemsLayout()
        self.viewport().update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Щелчок по шеврону раскрывает ветку, остальное — как обычно."""
        position = event.position().toPoint()
        index = self.indexAt(position)
        model = self.model()
        if index.isValid() and model is not None and model.rowCount(index) > 0:
            depth = int(index.data(DEPTH_ROLE) or 0)
            if chevron_rect(self.visualRect(index), depth).contains(position):
                self.setExpanded(index, not self.isExpanded(index))
                return
        super().mousePressEvent(event)
