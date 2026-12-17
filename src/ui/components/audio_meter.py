"""Vumètre stéréo, volume d'écoute et compensation de latence du lecteur."""

import math
import time

from PyQt6.QtCore import QRectF, QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

METER_FLOOR_DB = -60.0
DEFAULT_LATENCY_MS = 30
LATENCY_RANGE_MS = (-200, 600)
_SETTINGS_KEY = "audio/latence_ms"


def _to_pos(level: float) -> float:
    """Niveau linéaire -> position 0..1 sur une échelle en décibels."""
    if level <= 1e-6:
        return 0.0
    db = 20.0 * math.log10(level)
    return max(0.0, min(1.0, (db - METER_FLOOR_DB) / -METER_FLOOR_DB))


class AudioLevelMeter(QWidget):
    """Deux barres (gauche, droite) en dB, avec maintien de la crête et témoin de saturation."""

    def __init__(self, source=None, parent=None):
        super().__init__(parent)
        self._source = source  # appelable qui renvoie (gauche, droite) en 0..1
        self._levels = [0.0, 0.0]
        self._holds = [0.0, 0.0]
        self._hold_time = [0.0, 0.0]
        self._clip_time = 0.0
        self.setFixedSize(90, 22)
        self.setToolTip("Niveau de sortie (gauche / droite). Le témoin rouge signale une saturation.")
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def set_source(self, source):
        self._source = source

    def _poll(self):
        if self._source is None:
            return
        try:
            levels = self._source()
        except Exception:
            levels = (0.0, 0.0)
        now = time.monotonic()
        changed = False
        for i, value in enumerate(levels[:2]):
            pos = _to_pos(value)
            # Montée immédiate, descente progressive (lisible à l'oeil)
            new = pos if pos > self._levels[i] else max(pos, self._levels[i] - 0.06)
            if new != self._levels[i]:
                self._levels[i] = new
                changed = True
            if pos >= self._holds[i] or now - self._hold_time[i] > 1.2:
                if self._holds[i] != pos:
                    changed = True
                self._holds[i] = pos
                self._hold_time[i] = now
            if value >= 0.999:
                self._clip_time = now
        if changed or now - self._clip_time < 1.6:
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        painter.fillRect(self.rect(), QColor("#1A0C2E"))
        bar_w = w - 8
        bar_h = (h - 6) / 2
        grad = QLinearGradient(2, 0, 2 + bar_w, 0)
        grad.setColorAt(0.0, QColor("#2ECC71"))
        grad.setColorAt(0.75, QColor("#2ECC71"))
        grad.setColorAt(0.9, QColor("#F1C40F"))
        grad.setColorAt(1.0, QColor("#E74C3C"))
        for i in range(2):
            y = 2 + i * (bar_h + 2)
            painter.fillRect(QRectF(2, y, bar_w, bar_h), QColor("#2D1B4E"))
            painter.fillRect(QRectF(2, y, bar_w * self._levels[i], bar_h), grad)
            if self._holds[i] > 0.01:
                x = 2 + bar_w * self._holds[i]
                painter.fillRect(QRectF(x - 1, y, 2, bar_h), QColor("#E0B0FF"))
        clipping = time.monotonic() - self._clip_time < 1.5
        painter.fillRect(QRectF(w - 5, 2, 3, h - 4), QColor("#E74C3C") if clipping else QColor("#3A1F5D"))
        painter.end()


class LatencyPanel(QWidget):
    """Réglage de la compensation de latence (contenu du menu du bouton « Latence »)."""

    latency_changed = pyqtSignal(int)  # millisecondes

    def __init__(self, value_ms: int, parent=None):
        super().__init__(parent)
        self.setStyleSheet("QWidget { background-color: #2D1B4E; color: #E0D0F0; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        title = QLabel("Compensation de latence")
        title.setStyleSheet("color: #E0B0FF; font-weight: bold;")
        layout.addWidget(title)

        hint = QLabel(
            "Temps entre l'envoi du son et le moment où on l'entend.\n"
            "Si l'image est en avance sur le son, augmentez la valeur\n"
            "(casque Bluetooth : souvent 150 à 250 ms).\n"
            "Si le son arrive avant l'image, diminuez-la.\n"
            "N'agit que sur l'aperçu, pas sur l'export."
        )
        hint.setStyleSheet("color: #B892D6; font-size: 11px;")
        layout.addWidget(hint)

        row = QHBoxLayout()
        self.spin = QSpinBox()
        self.spin.setRange(*LATENCY_RANGE_MS)
        self.spin.setSingleStep(10)
        self.spin.setSuffix(" ms")
        self.spin.setValue(value_ms)
        self.spin.setStyleSheet(
            "background-color: #1A0C2E; color: white; border: 1px solid #3A1F5D;"
            " border-radius: 3px; padding: 2px 4px;"
        )
        self.spin.valueChanged.connect(self.latency_changed.emit)
        row.addWidget(self.spin, stretch=1)
        btn_reset = QPushButton(f"Par défaut ({DEFAULT_LATENCY_MS} ms)")
        btn_reset.setStyleSheet(
            "background-color: #3A1F5D; color: white; border-radius: 4px; padding: 3px 8px;"
        )
        btn_reset.clicked.connect(lambda: self.spin.setValue(DEFAULT_LATENCY_MS))
        row.addWidget(btn_reset)
        layout.addLayout(row)


class MonitorVolume(QWidget):
    """Volume d'écoute, bouton muet et compensation de latence (sans effet sur l'export)."""

    volume_changed = pyqtSignal(float)
    mute_toggled = pyqtSignal(bool)
    latency_changed = pyqtSignal(float)  # secondes

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.btn_mute = QToolButton()
        self.btn_mute.setText("♪")
        self.btn_mute.setCheckable(True)
        self.btn_mute.setFixedSize(26, 26)
        self.btn_mute.setToolTip("Couper le son de l'aperçu (l'export n'est pas concerné)")
        self.btn_mute.setStyleSheet(
            "QToolButton { background-color: #3A1F5D; color: #E0B0FF; border-radius: 4px; font-weight: bold; }"
            " QToolButton:checked { background-color: #7B241C; color: #F5B7B1; text-decoration: line-through; }"
        )
        self.btn_mute.toggled.connect(self.mute_toggled.emit)
        layout.addWidget(self.btn_mute)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(100)
        self.slider.setFixedWidth(70)
        self.slider.setToolTip("Volume d'écoute")
        self.slider.setStyleSheet(
            "QSlider::groove:horizontal { height: 4px; background: #3A1F5D; border-radius: 2px; }"
            " QSlider::sub-page:horizontal { background: #9B59B6; border-radius: 2px; }"
            " QSlider::handle:horizontal { background: #E0B0FF; width: 10px; margin: -4px 0; border-radius: 5px; }"
        )
        self.slider.valueChanged.connect(lambda v: self.volume_changed.emit((v / 100.0) ** 2))
        layout.addWidget(self.slider)

        # Compensation de latence, mémorisée d'une session à l'autre
        self._settings = QSettings("PyCut", "PyCut")
        try:
            value = int(self._settings.value(_SETTINGS_KEY, DEFAULT_LATENCY_MS))
        except (TypeError, ValueError):
            value = DEFAULT_LATENCY_MS
        value = max(LATENCY_RANGE_MS[0], min(LATENCY_RANGE_MS[1], value))

        self.btn_latency = QToolButton()
        self.btn_latency.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_latency.setStyleSheet(
            "QToolButton { background-color: #3A1F5D; color: #E0B0FF; border-radius: 4px;"
            " padding: 3px 6px; font-size: 11px; }"
            " QToolButton::menu-indicator { image: none; }"
        )
        menu = QMenu(self.btn_latency)
        self.latency_panel = LatencyPanel(value)
        action = QWidgetAction(menu)
        action.setDefaultWidget(self.latency_panel)
        menu.addAction(action)
        self.btn_latency.setMenu(menu)
        self.latency_panel.latency_changed.connect(self._on_latency_changed)
        layout.addWidget(self.btn_latency)
        self._show_latency(value)

    def latency_ms(self) -> int:
        return self.latency_panel.spin.value()

    def _show_latency(self, value_ms: int):
        self.btn_latency.setText(f"Latence {value_ms} ms")
        self.btn_latency.setToolTip(
            "Compensation de latence de la sortie son (calage de l'image sur le son). Cliquer pour régler."
        )

    def _on_latency_changed(self, value_ms: int):
        self._show_latency(value_ms)
        self._settings.setValue(_SETTINGS_KEY, int(value_ms))
        self.latency_changed.emit(value_ms / 1000.0)
