"""Vumètre stéréo et réglage du volume d'écoute du lecteur."""

import math
import time

from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QSlider, QToolButton, QWidget

METER_FLOOR_DB = -60.0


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


class MonitorVolume(QWidget):
    """Volume d'écoute du lecteur et bouton muet (sans effet sur l'export)."""

    volume_changed = pyqtSignal(float)
    mute_toggled = pyqtSignal(bool)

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
