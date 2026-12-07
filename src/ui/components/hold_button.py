from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QPushButton


class HoldButton(QPushButton):
    """Bouton émettant `held(True)` en continu tant qu'il est maintenu appuyé."""

    held = pyqtSignal(bool)

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.timer = QTimer()
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._on_timeout)
        self.is_holding = False

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_holding = True
            self.held.emit(True)
            self.timer.start()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.is_holding:
            self.is_holding = False
            self.timer.stop()
            self.held.emit(False)

    def _on_timeout(self):
        if self.is_holding:
            self.held.emit(True)