from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsItem, QGraphicsRectItem

from src.processing import transitions as trx

EDGE_GRAB_PX = 7


class TransitionItem(QGraphicsRectItem):
    """Bloc de transition posé sur un point de montage.

    Il se sélectionne (réglages dans « Options d'effet ») et s'étire par ses
    bords pour changer la durée, comme dans DaVinci Resolve.
    """

    def __init__(self, transition: dict, header_width: int, ruler_height: int, track_height: int):
        super().__init__()
        self.transition = transition
        self.header_width = header_width
        self.ruler_height = ruler_height
        self.track_height = track_height
        self._resize_edge: str | None = None
        self._cut_x = 0.0
        self._pps = 30.0

        self.setZValue(20)
        self.setAcceptHoverEvents(True)
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setToolTip("Transition : étirez les bords pour changer la durée")

    def update_geometry(self, start: float, end: float, track_index: int, cut: float, pps: float):
        self._pps = pps
        self._cut_x = self.header_width + cut * pps
        x = self.header_width + start * pps
        y = self.ruler_height + track_index * self.track_height + 4
        w = max(10.0, (end - start) * pps)
        self.setRect(x, y, w, self.track_height - 8)
        self.update()

    def _edge_at(self, x: float) -> str | None:
        r = self.rect()
        grab = min(EDGE_GRAB_PX, r.width() / 3)
        if abs(x - r.left()) <= grab:
            return "left"
        if abs(x - r.right()) <= grab:
            return "right"
        return None

    def hoverMoveEvent(self, event):
        self.setCursor(
            Qt.CursorShape.SizeHorCursor if self._edge_at(event.pos().x()) else Qt.CursorShape.PointingHandCursor
        )
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            scene = self.scene()
            if scene and not self.isSelected():
                scene.clearSelection()
                self.setSelected(True)
            self._resize_edge = self._edge_at(event.pos().x())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._resize_edge:
            event.accept()
            return
        scene = self.scene()
        clips = scene.clips_by_id() if scene else {}
        x = event.scenePos().x()
        tr = self.transition
        a, b = clips.get(tr.get("clip_a")), clips.get(tr.get("clip_b"))
        if a and b:  # centrée sur la coupe : la durée vaut deux fois l'écart au point de coupe
            duration = 2.0 * abs(x - self._cut_x) / self._pps
        elif a:  # contre la fin de A
            duration = (self._cut_x - x) / self._pps
        else:  # contre le début de B
            duration = (x - self._cut_x) / self._pps
        limit = trx.max_duration(tr, clips)
        tr["duration"] = round(max(trx.MIN_TRANSITION_S, min(limit, duration)), 2)
        if scene:
            scene.sync_transition_items()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._resize_edge:
            self._resize_edge = None
            scene = self.scene()
            if scene:
                scene.notify_transition_edited(self.transition)
        event.accept()

    def paint(self, painter: QPainter, option, widget=None):
        rect = self.rect()
        selected = self.isSelected()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        grad = QLinearGradient(rect.topLeft(), rect.topRight())
        grad.setColorAt(0.0, QColor(30, 30, 40, 215))
        grad.setColorAt(0.5, QColor(90, 90, 110, 225))
        grad.setColorAt(1.0, QColor(220, 220, 235, 215))
        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(QColor("#F1C40F") if selected else QColor("#ECF0F1"), 2 if selected else 1))
        painter.drawRoundedRect(rect, 4, 4)

        # Diagonale caractéristique des blocs de transition
        painter.setPen(QPen(QColor(255, 255, 255, 120), 1))
        painter.drawLine(QPointF(rect.left() + 2, rect.bottom() - 2), QPointF(rect.right() - 2, rect.top() + 2))

        info = trx.get_transition_info(self.transition.get("type", ""))
        if rect.width() > 28:
            painter.setPen(QColor("white"))
            painter.setFont(QFont("Sans", 8, QFont.Weight.Bold))
            label = info.icon if info else "?"
            if rect.width() > 90 and info:
                label = f"{info.icon} {info.name}"
            painter.drawText(
                QRectF(rect).adjusted(3, 2, -3, -2),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine,
                label,
            )
