"""
Historique d'annulation de la timeline (Ctrl+Z / Ctrl+Maj+Z).

Chaque état est un instantané complet (pistes, clips avec leurs effets,
transitions) : simple et robuste, et léger car il ne contient que des
données JSON. Les modifications rapprochées (glisser un curseur) sont
regroupées en une seule étape.
"""

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

MAX_STEPS = 100
GROUP_DELAY_MS = 400


class TimelineHistory(QObject):
    changed = pyqtSignal()  # disponibilité d'annuler / rétablir modifiée
    restored = pyqtSignal()  # un état a été restauré

    def __init__(self, scene, parent=None):
        super().__init__(parent)
        self.scene = scene
        self._states: list[dict] = [scene.snapshot()]
        self._index = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(GROUP_DELAY_MS)
        self._timer.timeout.connect(self.commit)

    def schedule(self, *_):
        """Réglage continu (curseur) : les modifications rapprochées forment une seule étape."""
        self._timer.start(GROUP_DELAY_MS)

    def schedule_now(self, *_):
        """Action ponctuelle : une étape, enregistrée dès la fin du traitement en cours
        (une action qui touche plusieurs choses à la fois reste une seule étape)."""
        self._timer.start(0)

    def commit(self):
        self._timer.stop()
        state = self.scene.snapshot()
        if state == self._states[self._index]:
            return
        del self._states[self._index + 1:]
        self._states.append(state)
        if len(self._states) > MAX_STEPS:
            self._states.pop(0)
        self._index = len(self._states) - 1
        self.changed.emit()

    def reset(self):
        self._timer.stop()
        self._states = [self.scene.snapshot()]
        self._index = 0
        self.changed.emit()

    def can_undo(self) -> bool:
        return self._index > 0 or self._timer.isActive()

    def can_redo(self) -> bool:
        return self._index < len(self._states) - 1

    def undo(self) -> bool:
        self.commit()
        if self._index == 0:
            return False
        self._index -= 1
        self._restore()
        return True

    def redo(self) -> bool:
        self.commit()
        if not self.can_redo():
            return False
        self._index += 1
        self._restore()
        return True

    def _restore(self):
        self.scene.restore(self._states[self._index])
        self.changed.emit()
        self.restored.emit()
