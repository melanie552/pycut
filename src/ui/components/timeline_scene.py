import uuid
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsLineItem, QGraphicsScene

from src.ui.components.clip_item import ClipItem

HEADER_WIDTH = 125
RULER_HEIGHT = 28
TRACK_HEIGHT = 52


class TimelineScene(QGraphicsScene):
    """Scène graphique gérant les pistes vidéo/audio, la règle et la tête de lecture."""

    playhead_moved = pyqtSignal(float)
    clip_selected = pyqtSignal(object)
    timeline_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pps = 30.0
        self.total_seconds = 120
        self.playhead_time = 0.0
        self._scrubbing_ruler = False

        self.tracks: list[dict] = [
            {"id": str(uuid.uuid4()), "name": "Vidéo 2", "type": "video"},
            {"id": str(uuid.uuid4()), "name": "Vidéo 1", "type": "video"},
            {"id": str(uuid.uuid4()), "name": "Audio 1", "type": "audio"},
        ]
        self.clip_items: list[ClipItem] = []

        self.selectionChanged.connect(self._on_selection_changed)
        self._setup_playhead()
        self._update_scene_rect()

    def _setup_playhead(self):
        self.playhead_line = QGraphicsLineItem()
        self.playhead_line.setPen(QPen(QColor("#FF4757"), 2))
        self.playhead_line.setZValue(100)
        self.addItem(self.playhead_line)
        self.set_playhead_time(0.0)

    def _update_scene_rect(self):
        width = HEADER_WIDTH + self.total_seconds * self.pps
        height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        self.setSceneRect(0, 0, width, height)
        self.set_playhead_time(self.playhead_time)
        self.invalidate(self.sceneRect(), QGraphicsScene.SceneLayer.BackgroundLayer)
        self.update()

    def add_track(self, track_type: str):
        """Ajoute autant de pistes vidéo (en haut) ou audio (en bas) que souhaité."""
        if track_type == "video":
            video_count = sum(1 for t in self.tracks if t["type"] == "video")
            new_track = {
                "id": str(uuid.uuid4()),
                "name": f"Vidéo {video_count + 1}",
                "type": "video",
            }
            self.tracks.insert(0, new_track)
            for item in self.clip_items:
                item.clip_data["track_index"] += 1
        else:
            audio_count = sum(1 for t in self.tracks if t["type"] == "audio")
            new_track = {
                "id": str(uuid.uuid4()),
                "name": f"Audio {audio_count + 1}",
                "type": "audio",
            }
            self.tracks.append(new_track)

        for item in self.clip_items:
            item.update_geometry(self.pps, self.tracks)

        self._update_scene_rect()
        self.timeline_changed.emit()

    def set_zoom(self, new_pps: float):
        self.pps = max(5.0, min(150.0, new_pps))
        for item in self.clip_items:
            item.update_geometry(self.pps, self.tracks)
        self._update_scene_rect()

    def set_playhead_time(self, seconds: float):
        self.playhead_time = max(0.0, seconds)
        self.ensure_time_capacity(self.playhead_time + 30.0, margin=120.0)

        x = HEADER_WIDTH + self.playhead_time * self.pps
        height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        self.playhead_line.setLine(x, 0, x, height)

    def notify_timeline_changed(self):
        self.timeline_changed.emit()

    def _on_selection_changed(self):
        selected = self.selectedItems()
        if selected and isinstance(selected[0], ClipItem):
            self.clip_selected.emit(selected[0].clip_data)
        else:
            self.clip_selected.emit(None)

    def drawBackground(self, painter: QPainter, rect: QRectF):
        painter.fillRect(rect, QColor("#1A0C2E"))

        total_height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        total_width = HEADER_WIDTH + self.total_seconds * self.pps

        painter.fillRect(QRectF(0, 0, total_width, RULER_HEIGHT), QColor("#25133E"))

        for idx, track in enumerate(self.tracks):
            y = RULER_HEIGHT + idx * TRACK_HEIGHT
            is_audio = track.get("type") == "audio"
            row_color = (
                QColor("#142230")
                if is_audio
                else (QColor("#201036") if idx % 2 == 0 else QColor("#1A0C2E"))
            )
            painter.fillRect(
                QRectF(HEADER_WIDTH, y, total_width - HEADER_WIDTH, TRACK_HEIGHT),
                row_color,
            )

            header_color = QColor("#1B3649") if is_audio else QColor("#2D1B4E")
            painter.fillRect(QRectF(0, y, HEADER_WIDTH, TRACK_HEIGHT), header_color)
            painter.setPen(QPen(QColor("#3A1F5D"), 1))
            painter.drawRect(QRectF(0, y, HEADER_WIDTH, TRACK_HEIGHT))
            painter.drawLine(
                HEADER_WIDTH,
                int(y + TRACK_HEIGHT),
                int(total_width),
                int(y + TRACK_HEIGHT),
            )

            badge = "🔊" if is_audio else "🎬"
            painter.setPen(QColor("#E0B0FF") if not is_audio else QColor("#7FDBFF"))
            painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
            painter.drawText(
                QRectF(8, y, HEADER_WIDTH - 12, TRACK_HEIGHT),
                Qt.AlignmentFlag.AlignVCenter,
                f"{badge} {track['name']}",
            )

        step = 5 if self.pps >= 20 else 10
        painter.setFont(QFont("Sans", 8))
        for sec in range(0, self.total_seconds + 1, step):
            x = HEADER_WIDTH + sec * self.pps
            painter.setPen(QPen(QColor("#3A1F5D"), 1))
            painter.drawLine(int(x), RULER_HEIGHT, int(x), int(total_height))

            painter.setPen(QColor("#B892D6"))
            painter.drawLine(int(x), RULER_HEIGHT - 8, int(x), RULER_HEIGHT)
            mins, secs = divmod(sec, 60)
            painter.drawText(int(x) + 3, RULER_HEIGHT - 10, f"{mins:02d}:{secs:02d}")

    def mousePressEvent(self, event):
        pos = event.scenePos()
        if pos.y() <= RULER_HEIGHT and pos.x() >= HEADER_WIDTH:
            self._scrubbing_ruler = True
            new_time = max(0.0, (pos.x() - HEADER_WIDTH) / self.pps)
            self.set_playhead_time(new_time)
            self.playhead_moved.emit(self.playhead_time)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._scrubbing_ruler:
            pos = event.scenePos()
            new_time = max(0.0, (pos.x() - HEADER_WIDTH) / self.pps)
            self.set_playhead_time(new_time)
            self.playhead_moved.emit(self.playhead_time)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._scrubbing_ruler:
            self._scrubbing_ruler = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def add_clip(self, clip_data: dict):
        item = ClipItem(
            clip_data,
            self.pps,
            self.tracks,
            HEADER_WIDTH,
            RULER_HEIGHT,
            TRACK_HEIGHT,
        )
        self.addItem(item)
        self.clip_items.append(item)

        end_time = clip_data["start_time"] + clip_data["duration"]
        self.ensure_time_capacity(end_time + 60.0, margin=120.0)

    def remove_selected_clip(self):
        for item in list(self.selectedItems()):
            if isinstance(item, ClipItem):
                self.clip_items.remove(item)
                self.removeItem(item)
        self.clip_selected.emit(None)
        self.timeline_changed.emit()

    def ensure_time_capacity(self, target_seconds: float, margin: float = 120.0):
        """Agrandit dynamiquement la scène si la timeline approche de sa borne droite."""
        needed = int(target_seconds + margin)
        if needed > self.total_seconds:
            self.total_seconds = needed
            width = HEADER_WIDTH + self.total_seconds * self.pps
            height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
            self.setSceneRect(0, 0, width, height)
            self.invalidate(self.sceneRect(), QGraphicsScene.SceneLayer.BackgroundLayer)
            self.update()
