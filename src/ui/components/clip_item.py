from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsItem, QGraphicsRectItem

from src.playback.image_decoder import is_image

EDGE_GRAB_PX = 8  # largeur de la zone de saisie sur les bords d'une image
MIN_IMAGE_DURATION_S = 0.2
RESIZE_STEP_S = 0.1  # pas d'arrondi pendant l'étirement


class ClipItem(QGraphicsRectItem):
    """Représentation graphique déplaçable d'un clip sur la timeline."""

    def __init__(
        self,
        clip_data: dict,
        pixels_per_second: float,
        tracks: list[dict],
        header_width: int,
        ruler_height: int,
        track_height: int,
    ):
        super().__init__()
        self.clip_data = clip_data
        self.pps = pixels_per_second
        self.tracks = tracks
        self.header_width = header_width
        self.ruler_height = ruler_height
        self.track_height = track_height

        # Étirement : uniquement pour les images (une vidéo est limitée par sa durée source)
        self._resizable = is_image(clip_data.get("file_path", ""))
        self._resize_edge: str | None = None
        self._resize_origin_x = 0.0
        self._orig_start = 0.0
        self._orig_duration = 0.0

        self.setAcceptHoverEvents(True)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update_geometry()

    def update_geometry(
        self, pixels_per_second: float | None = None, tracks: list[dict] | None = None
    ):
        if pixels_per_second is not None:
            self.pps = pixels_per_second
        if tracks is not None:
            self.tracks = tracks

        x = self.header_width + self.clip_data["start_time"] * self.pps
        y = self.ruler_height + self.clip_data["track_index"] * self.track_height + 4
        w = max(20.0, self.clip_data["duration"] * self.pps)
        h = self.track_height - 8

        self.setPos(0, 0)
        self.setRect(x, y, w, h)

    # ------------------------------------------------------------------ étirement
    def _edge_at(self, item_x: float) -> str | None:
        """Renvoie 'left' / 'right' si le point est sur un bord étirable, sinon None."""
        if not self._resizable:
            return None
        rect = self.rect()
        grab = min(EDGE_GRAB_PX, rect.width() / 3)
        if abs(item_x - rect.right()) <= grab:
            return "right"
        if abs(item_x - rect.left()) <= grab:
            return "left"
        return None

    def _update_hover_cursor(self, item_x: float):
        if self._edge_at(item_x):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def hoverEnterEvent(self, event):
        self._update_hover_cursor(event.pos().x())
        super().hoverEnterEvent(event)

    def hoverMoveEvent(self, event):
        self._update_hover_cursor(event.pos().x())
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hoverLeaveEvent(event)

    def _apply_resize(self, scene_x: float):
        delta = (scene_x - self._resize_origin_x) / self.pps
        delta = round(delta / RESIZE_STEP_S) * RESIZE_STEP_S

        orig_end = self._orig_start + self._orig_duration
        if self._resize_edge == "right":
            new_start = self._orig_start
            new_duration = max(MIN_IMAGE_DURATION_S, self._orig_duration + delta)
        else:  # bord gauche : le début bouge, la fin reste fixe
            new_start = self._orig_start + delta
            new_start = max(0.0, min(new_start, orig_end - MIN_IMAGE_DURATION_S))
            new_duration = orig_end - new_start

        self.clip_data["start_time"] = round(new_start, 3)
        self.clip_data["duration"] = round(new_duration, 3)
        in_point = float(self.clip_data.get("in_point", 0.0))
        self.clip_data["out_point"] = round(in_point + new_duration, 3)
        self.update_geometry()

        scene = self.scene()
        if scene and hasattr(scene, "ensure_time_capacity"):
            scene.ensure_time_capacity(new_start + new_duration + 60.0, margin=120.0)

    # ------------------------------------------------------------------ souris
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            edge = self._edge_at(event.pos().x())
            if edge:
                scene = self.scene()
                if scene and not self.isSelected():
                    scene.clearSelection()
                    self.setSelected(True)
                self._resize_edge = edge
                self._resize_origin_x = event.scenePos().x()
                self._orig_start = float(self.clip_data["start_time"])
                self._orig_duration = float(self.clip_data["duration"])
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                event.accept()
                return
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resize_edge:
            self._apply_resize(event.scenePos().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._resize_edge:
            self._resize_edge = None
            self._update_hover_cursor(event.pos().x())
            event.accept()
            if self.scene() and hasattr(self.scene(), "notify_timeline_changed"):
                self.scene().notify_timeline_changed()
            return
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

        if not self.tracks:
            return

        current_x = self.rect().x() + self.pos().x()
        current_y = self.rect().y() + self.pos().y()

        new_start = max(0.0, (current_x - self.header_width) / self.pps)
        raw_track = int(
            (current_y - self.ruler_height + self.track_height / 2) // self.track_height
        )
        new_track = max(0, min(len(self.tracks) - 1, raw_track))

        self.clip_data["start_time"] = round(new_start, 3)
        self.clip_data["track_index"] = new_track
        self.update_geometry(self.pps, self.tracks)

        if self.scene() and hasattr(self.scene(), "notify_timeline_changed"):
            self.scene().notify_timeline_changed()

    def paint(self, painter: QPainter, option, widget=None):
        rect = self.rect()
        is_selected = self.isSelected()

        track_idx = self.clip_data.get("track_index", 0)
        track_type = "video"
        if 0 <= track_idx < len(self.tracks):
            track_type = self.tracks[track_idx].get("type", "video")

        base_color = QColor("#1F6E8C") if track_type == "audio" else QColor("#6C3483")
        if is_selected:
            base_color = base_color.lighter(130)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(base_color))
        border_pen = QPen(
            QColor("#F1C40F") if is_selected else QColor("#BB8FCE"),
            2 if is_selected else 1,
        )
        painter.setPen(border_pen)
        painter.drawRoundedRect(rect, 5, 5)

        text_margin = 6
        if self._resizable:
            # petites poignées visuelles sur les deux bords
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 170 if is_selected else 80))
            grip_y = rect.center().y() - 8
            painter.drawRoundedRect(QRectF(rect.left() + 3, grip_y, 3, 16), 1.5, 1.5)
            painter.drawRoundedRect(QRectF(rect.right() - 6, grip_y, 3, 16), 1.5, 1.5)
            text_margin = 12

        painter.setPen(QColor("white"))
        painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
        label = f"{self.clip_data['name']} ({self.clip_data['duration']:.1f}s)"
        text_rect = rect.adjusted(text_margin, 4, -text_margin, -4)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
            label,
        )

        effects = self.clip_data.get("effects") or []
        if effects:
            painter.setPen(QColor("#F1C40F"))
            painter.drawText(
                rect.adjusted(6, 4, -6, -4),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                "fx ×" + str(len(effects)),
            )

class EffectItem(ClipItem):
    """Effet posé sur la timeline (orange)."""

    def paint(self, painter: QPainter, option, widget=None):
        rect = self.rect()
        selected = self.isSelected()
        color = QColor("#D35400")
        if selected:
            color = color.lighter(130)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(QColor("#F1C40F") if selected else QColor("#F5B041"), 2 if selected else 1))
        painter.drawRoundedRect(rect, 5, 5)

        painter.setPen(QColor("white"))
        painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
        label = f"{self.clip_data['name']} ({self.clip_data['duration']:.1f}s)"
        painter.drawText(
            rect.adjusted(6, 4, -6, -4),
            Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
            label,
        )