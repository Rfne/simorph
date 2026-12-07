"""Вкладка «3D-сцена»: обзор мира, переключатели и снимок (T4-06…T4-08).

Вид рисует кадры, которые снимает ``Scene``: PyBullet в режиме ``DIRECT``
и программный рендерер. Qt-виджет показывает кадр, а не открывает второе
окно PyBullet, поэтому сцена работает и на машине без дисплея, и в CI.

Управление обзором: левая кнопка — орбита, средняя или правая — сдвиг цели,
колесо — зум. Пока пользователь двигает камеру, кадр считается в меньшем
разрешении: так обзор остаётся отзывчивым на большой сцене, а в покое
картинка рисуется в полном размере.

Камера вписывается в габариты раскладки (T17-03…T17-05): при открытии,
смене территории, сбросе и изменении габаритов участка обзор охватывает
сцену целиком. Правка, не затрагивающая габариты, камеру не сдвигает.
Соотношение сторон и вертикальный угол обзора пересчитываются при resize.

Фотореализм меняет только цвет материалов, колебания — только позу
предпросмотра. Ground truth снимается с сенсорной позы и от этих
переключателей не зависит (G4-04).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from simorph.core.errors import ProjectFormatError, ProjectNotFoundError
from simorph.core.iml import ImlDefinition, ImlDocument, iml_path, load_definition
from simorph.core.models.project import ProjectDocument
from simorph.core.world import OrbitCamera, Scene, SceneBounds, fit_camera
from simorph.core.world.lighting import phase_title
from simorph.settings import ApplicationSettings

__all__ = ["SceneView"]

#: Интервал обновления вида, мс.
FRAME_INTERVAL_MS = 33

#: Разрешение кадра в покое и во время движения камеры.
#: Во время движения кадр меньше: программный TinyRenderer упирается
#: в заполнение пикселей, и 240×180 даёт 30 FPS при 1000 объектах (G4-05).
IDLE_SIZE = (640, 480)
INTERACTIVE_SIZE = (240, 180)

#: Задержка пересборки сцены после правки документа, мс.
REBUILD_DELAY_MS = 400

#: Сколько миллисекунд после движения камеры считать вид «в движении».
INTERACTION_HOLD_MS = 250

_ERROR_STYLE = "color: #e5534b;"


class SceneView(QWidget):
    """3D-вид сцены мира."""

    def __init__(
        self,
        document: ProjectDocument,
        settings: ApplicationSettings,
        parent: QWidget | None = None,
        *,
        territory_id: str | None = None,
        project_path: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._document = document
        self._territory_id = territory_id
        self._project_path = project_path
        self._iml_cache: tuple[int, ImlDocument] | None = None
        self._scene = Scene(
            document.world,
            document.profile,
            territory_id=territory_id,
            definition=self._definition_for(territory_id),
        )
        self._camera = OrbitCamera()
        self._interacting = False
        self._frame_ms = 0.0
        self._fps = 0.0
        self._last_mouse: QPoint | None = None
        self._mode = "orbit"
        self._disposed = False
        self.setObjectName("editor_scene")

        self._canvas = _Canvas(self)
        self._fps_label = QLabel("—")
        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(self._build_toolbar())
        layout.addWidget(self._canvas, 1)
        layout.addWidget(self._status_label)
        layout.addWidget(self._fps_label)

        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_INTERVAL_MS)
        self._timer.timeout.connect(self.tick)

        self._rebuild_timer = QTimer(self)
        self._rebuild_timer.setSingleShot(True)
        self._rebuild_timer.setInterval(REBUILD_DELAY_MS)
        self._rebuild_timer.timeout.connect(self._rebuild_now)

        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.setInterval(INTERACTION_HOLD_MS)
        self._hold_timer.timeout.connect(self._stop_interaction)

        stats = self._scene.build()
        self._camera = fit_camera(self._scene.bounds)
        self._update_status(stats)
        self._timer.start()

    # --- построение -----------------------------------------------------

    def _build_toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        reset_button = QPushButton("Сброс к seed")
        reset_button.setToolTip("Пересобрать сцену из того же seed")
        reset_button.clicked.connect(self.reset_scene)

        camera_button = QPushButton("Сброс камеры")
        camera_button.setToolTip("Вписать обзор в габариты всей сцены")
        camera_button.clicked.connect(self.reset_camera)

        snapshot_button = QPushButton("Снимок…")
        snapshot_button.clicked.connect(lambda: self.save_snapshot())

        self._realism_box = QCheckBox("Фотореализм")
        self._realism_box.setChecked(True)
        self._realism_box.toggled.connect(self.set_realism)

        self._vibration_box = QCheckBox("Колебания")
        self._vibration_box.setChecked(True)
        self._vibration_box.toggled.connect(self.set_vibrations)

        self._precipitation_box = QComboBox()
        for code, title in (("none", "без осадков"), ("rain", "дождь"), ("snow", "снег")):
            self._precipitation_box.addItem(title, code)
        self._precipitation_box.currentIndexChanged.connect(self._on_precipitation)

        self._hour_box = QComboBox()
        for hour in (6, 9, 12, 15, 18, 21, 0):
            self._hour_box.addItem(f"{hour:02d}:00", hour)
        self._hour_box.setCurrentIndex(2)
        self._hour_box.currentIndexChanged.connect(self._on_hour)

        for widget in (
            reset_button,
            camera_button,
            snapshot_button,
            self._realism_box,
            self._vibration_box,
            self._precipitation_box,
            self._hour_box,
        ):
            row.addWidget(widget)
        row.addStretch(1)
        return row

    # --- состояние ------------------------------------------------------

    @property
    def scene(self) -> Scene:
        return self._scene

    @property
    def territory_id(self) -> str | None:
        """Территория открытой сцены; ``None`` — первая сцена мира."""
        return self._territory_id

    @property
    def camera(self) -> OrbitCamera:
        return self._camera

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def frame_ms(self) -> float:
        return self._frame_ms

    @property
    def status_text(self) -> str:
        return self._status_label.text()

    @property
    def fps_text(self) -> str:
        return self._fps_label.text()

    def tick(self) -> None:
        """Один шаг вида: время, кадр, статистика."""
        if self._disposed or not self.isVisible():
            return
        self._scene.advance(FRAME_INTERVAL_MS / 1000.0)
        started = time.perf_counter()
        self._render()
        elapsed = (time.perf_counter() - started) * 1000.0
        self._frame_ms = elapsed if self._frame_ms <= 0.0 else 0.8 * self._frame_ms + 0.2 * elapsed
        self._fps = 1000.0 / self._frame_ms if self._frame_ms > 0.0 else 0.0
        self._fps_label.setText(
            f"FPS {self._fps:.0f} · кадр {self._frame_ms:.0f} мс"
            f" · объектов {self._scene.stats.objects}"
            f" · {phase_title(self._scene.sun)}"
        )

    def render_once(self, width: int | None = None, height: int | None = None) -> QImage:
        """Снимает и возвращает кадр (для тестов и снимка)."""
        target = (width, height) if width and height else IDLE_SIZE
        spec = self._camera.spec(target[0], target[1])
        frame = self._scene.render(self._camera, spec)
        return _to_image(frame.rgb, spec.width, spec.height)

    def _render_size(self, interactive: bool) -> tuple[int, int]:
        """Разрешение кадра с соотношением сторон холста (T17-04)."""
        base_width, base_height = INTERACTIVE_SIZE if interactive else IDLE_SIZE
        width, height = self._canvas.width(), self._canvas.height()
        if width <= 0 or height <= 0:
            return base_width, base_height
        aspect = width / height
        if aspect >= 1.0:
            return base_width, max(16, round(base_width / aspect))
        return max(16, round(base_height * aspect)), base_height

    def _render(self) -> None:
        if self._scene.interrupted:
            self._canvas.set_message(f"сцена прервана: {self._scene.error or 'неизвестная ошибка'}")
            return
        image = self.render_once(*self._render_size(self._interacting))
        image = self._with_precipitation(image)
        self._canvas.set_image(image)

    def _with_precipitation(self, image: QImage) -> QImage:
        """Рисует осадки поверх кадра: это слой вида, а не геометрия."""
        weather = self._scene.weather
        count = weather.particles_per_frame
        if count <= 0:
            return image
        painted = image.copy()
        painter = QPainter(painted)
        try:
            color = (
                QColor(180, 200, 235) if weather.precipitation == "rain" else QColor(240, 245, 255)
            )
            painter.setPen(QPen(color, 1))
            width, height = painted.width(), painted.height()
            time_s = self._scene.time
            for index in range(count):
                x = int(
                    (index * 97 + time_s * (220 if weather.precipitation == "rain" else 60)) % width
                )
                y = int(
                    (index * 53 + time_s * (620 if weather.precipitation == "rain" else 140))
                    % height
                )
                length = 10 if weather.precipitation == "rain" else 3
                painter.drawLine(x, y, x, min(height - 1, y + length))
        finally:
            painter.end()
        return painted

    def _update_status(self, stats: Any) -> None:
        parts = [
            f"мир {self._document.world.world_id}",
            f"территория {self._scene.territory_id}",
            f"seed {self._document.world.seed}",
            f"объектов {stats.objects}",
            f"сборка {stats.build_seconds * 1000:.0f} мс",
        ]
        if stats.truncated:
            parts.append(f"лимит {stats.limit}: пропущено {stats.truncated}")
        if stats.status != "ready":
            parts.append(f"сцена прервана: {stats.error}")
            self._status_label.setStyleSheet(_ERROR_STYLE)
        else:
            self._status_label.setStyleSheet("")
        self._status_label.setText(" · ".join(parts))

    # --- документ -------------------------------------------------------

    def _definition_for(self, territory_id: str | None) -> ImlDefinition | None:
        """Словарь территории из sidecar-файла; читается один раз на версию.

        Сцена строится через словарь, если файл определения уже сохранён:
        иначе «Перестроить мир» из окна ИМ менял бы хэш, а 3D-вид показывал
        прежнюю раскладку (T19-05).
        """
        if self._project_path is None or not territory_id:
            return None
        path = iml_path(self._project_path.parent, self._project_path.stem)
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            self._iml_cache = None
            return None
        if self._iml_cache is None or self._iml_cache[0] != mtime:
            try:
                loaded = load_definition(path)
            except (ProjectFormatError, ProjectNotFoundError):
                return None
            self._iml_cache = (mtime, loaded.document)
        return self._iml_cache[1].definition(territory_id)

    def set_project_path(self, path: Path | None) -> None:
        """Связывает вид с файлом проекта: от него зависит путь определения."""
        self._project_path = path
        self._iml_cache = None
        self._scene.set_definition(self._definition_for(self._territory_id))

    def rebuild(self, document: ProjectDocument) -> None:
        """Откладывает пересборку: правка в инспекторе не должна тормозить."""
        self._document = document
        self._rebuild_timer.start()

    def select_territory(self, territory_id: str) -> None:
        """Переключает окно на сцену другой территории (TRD 16.6)."""
        if territory_id == self._territory_id:
            return
        self._territory_id = territory_id
        stats = self._scene.rebuild(
            self._document.world,
            self._document.profile,
            territory_id=territory_id,
            definition=self._definition_for(territory_id),
        )
        self._camera.fit(self._scene.bounds)
        self._update_status(stats)
        self._render()

    def _apply_bounds(self, previous: SceneBounds | None) -> None:
        """Вписывает камеру в габариты; при неизменных габаритах не сдвигает."""
        bounds = self._scene.bounds
        if previous is not None and self._camera.radius > 0.0 and previous.same_shape(bounds):
            self._camera.update_bounds(bounds)
        else:
            self._camera.fit(bounds)

    def _rebuild_now(self) -> None:
        if self._disposed:
            return
        previous = self._scene.bounds
        stats = self._scene.rebuild(
            self._document.world,
            self._document.profile,
            definition=self._definition_for(self._territory_id),
        )
        self._apply_bounds(previous)
        self._update_status(stats)
        self._render()

    def reset_scene(self) -> None:
        """Сброс к seed без перезапуска приложения."""
        previous = self._scene.bounds
        stats = self._scene.reset()
        self._apply_bounds(previous)
        self._update_status(stats)
        self._render()

    def reset_camera(self) -> None:
        """Сброс камеры: обзор снова охватывает всю сцену (T17-05)."""
        self._camera = fit_camera(self._scene.bounds)
        self._render()

    # --- переключатели --------------------------------------------------

    def set_realism(self, enabled: bool) -> None:
        self._realism_box.setChecked(bool(enabled))
        self._scene.set_realism(bool(enabled))

    def set_vibrations(self, enabled: bool) -> None:
        self._vibration_box.setChecked(bool(enabled))
        self._scene.set_vibrations(bool(enabled))

    def set_precipitation(self, kind: str) -> None:
        index = self._precipitation_box.findData(kind)
        if index >= 0:
            self._precipitation_box.setCurrentIndex(index)
        self._scene.set_precipitation(kind)  # type: ignore[arg-type]

    def set_hour(self, hour: int) -> None:
        index = self._hour_box.findData(hour)
        if index >= 0:
            self._hour_box.setCurrentIndex(index)
        self._scene.set_hour(float(hour))

    def _on_precipitation(self, _index: int) -> None:
        kind = self._precipitation_box.currentData()
        if isinstance(kind, str):
            self._scene.set_precipitation(kind)  # type: ignore[arg-type]

    def _on_hour(self, _index: int) -> None:
        hour = self._hour_box.currentData()
        if isinstance(hour, int):
            self._scene.set_hour(float(hour))

    # --- снимок ---------------------------------------------------------

    def save_snapshot(self, path: Path | None = None) -> bool:
        """Сохраняет кадр и JSON с камерой."""
        target = path
        if target is None:
            suggested = (self._settings.last_dir or Path.cwd()) / "scene.png"
            chosen = QFileDialog.getSaveFileName(
                self,
                "Снимок сцены",
                str(suggested),
                "Изображение (PNG);;PNG (*.png)",
            )
            if not chosen or not chosen[0]:
                return False
            target = Path(chosen[0])
        try:
            image, meta = self._scene.snapshot(target, self._camera)
        except Exception as exc:  # снимок не должен ронять окно
            QMessageBox.warning(self, "Снимок не сохранён", str(exc))
            self._status_label.setStyleSheet(_ERROR_STYLE)
            self._status_label.setText(f"снимок не сохранён: {exc}")
            return False
        self._settings.last_dir = target.parent
        self._status_label.setStyleSheet("")
        self._status_label.setText(f"снимок: {image.name} · описание: {meta.name}")
        return True

    # --- мышь -----------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - переопределение Qt
        self._last_mouse = event.position().toPoint()
        self._mode = "orbit" if event.button() == Qt.MouseButton.LeftButton else "pan"
        self._interacting = True
        self._hold_timer.start()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - переопределение Qt
        if self._last_mouse is None:
            return
        point = event.position().toPoint()
        delta = point - self._last_mouse
        self._last_mouse = point
        if self._mode == "orbit":
            self._camera.orbit(delta.x() * 0.4, delta.y() * 0.4)
        else:
            self._camera.pan(delta.x(), delta.y())
        self._interacting = True
        self._hold_timer.start()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - переопределение Qt
        self._last_mouse = None
        self._hold_timer.start()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 - переопределение Qt
        steps = event.angleDelta().y() / 120.0
        self._camera.zoom(0.85**steps)
        self._interacting = True
        self._hold_timer.start()

    def _stop_interaction(self) -> None:
        self._interacting = False

    # --- жизненный цикл -------------------------------------------------

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - переопределение Qt
        """Resize пересчитывает соотношение сторон и вертикальный угол (T17-04)."""
        super().resizeEvent(event)
        if self._disposed or not hasattr(self, "_canvas") or not self.isVisible():
            return
        self._render()

    def dispose(self) -> None:
        """Останавливает таймеры и освобождает соединение PyBullet."""
        self._disposed = True
        self._timer.stop()
        self._rebuild_timer.stop()
        self._hold_timer.stop()
        self._scene.close()

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - переопределение Qt
        self.dispose()
        super().closeEvent(event)


class _Canvas(QWidget):
    """Область кадра: масштабирует изображение и показывает сообщения."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image: QImage | None = None
        self._message = ""
        self.setMinimumSize(320, 240)
        self.setAutoFillBackground(True)

    def set_image(self, image: QImage) -> None:
        self._image = image
        self._message = ""
        self.update()

    def set_message(self, message: str) -> None:
        self._image = None
        self._message = message
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - переопределение Qt
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), self.palette().window())
            if self._image is not None:
                scaled = self._image.scaled(
                    self.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                left = (self.width() - scaled.width()) // 2
                top = (self.height() - scaled.height()) // 2
                painter.drawImage(left, top, scaled)
            elif self._message:
                painter.setPen(QColor("#e5534b"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
        finally:
            painter.end()


def _to_image(rgb: Any, width: int, height: int) -> QImage:
    """QImage из RGB-буфера кадра."""
    data = rgb.tobytes() if hasattr(rgb, "tobytes") else bytes(rgb)
    image = QImage(data, width, height, width * 3, QImage.Format.Format_RGB888)
    return image.copy()
