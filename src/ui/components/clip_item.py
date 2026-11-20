from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsItem, QGraphicsRectItem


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

    def mousePressEvent(self, event):
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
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

        painter.setPen(QColor("white"))
        painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
        label = f"{self.clip_data['name']} ({self.clip_data['duration']:.1f}s)"
        text_rect = rect.adjusted(6, 4, -6, -4)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
            label,
        )