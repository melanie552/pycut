from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QGraphicsView

from src.playback.image_decoder import is_image

from src.ui.components.timeline_scene import (
    HEADER_WIDTH,
    RULER_HEIGHT,
    TRACK_HEIGHT,
    TimelineScene,
)


class TimelineView(QGraphicsView):
    """Vue graphique acceptant le drop de médias, la coupe (C) et la suppression au clavier."""

    media_dropped = pyqtSignal(str, int, float)

    def __init__(self, scene: TimelineScene, parent=None):
        super().__init__(scene, parent)
        self.setAcceptDrops(True)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheBackground)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setStyleSheet(
            "border: 1px solid #3A1F5D; border-radius: 6px; background-color: #1A0C2E;"
        )

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-pycut-media") or event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat("application/x-pycut-media") or event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        file_path = None
        if event.mimeData().hasFormat("application/x-pycut-media"):
            file_path = bytes(event.mimeData().data("application/x-pycut-media")).decode("utf-8")
        elif event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                candidate = url.toLocalFile()
                if candidate.lower().endswith((".mp4", ".avi", ".mov", ".mkv", ".mp3", ".wav")) or is_image(candidate):
                    file_path = candidate
                    break

        if not file_path:
            event.ignore()
            return

        scene_pos = self.mapToScene(event.position().toPoint())
        scene: TimelineScene = self.scene()

        start_time = max(0.0, round((scene_pos.x() - HEADER_WIDTH) / scene.pps, 3))
        raw_track = int((scene_pos.y() - RULER_HEIGHT) // TRACK_HEIGHT)
        track_index = max(0, min(len(scene.tracks) - 1, raw_track))

        event.acceptProposedAction()
        self.media_dropped.emit(file_path, track_index, start_time)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.scene().remove_selected_clip()
        elif event.key() == Qt.Key.Key_C and not (
            event.modifiers()
            & (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.MetaModifier
            )
        ):
            self.scene().split_at()
        else:
            super().keyPressEvent(event)

    def scrollContentsBy(self, dx: int, dy: int):
        super().scrollContentsBy(dx, dy)
        scene: TimelineScene = self.scene()
        if scene and dx < 0:
            right_edge_scene_x = self.mapToScene(self.viewport().rect().topRight()).x()
            visible_seconds = max(0.0, (right_edge_scene_x - HEADER_WIDTH) / scene.pps)
            if visible_seconds + 60.0 > scene.total_seconds:
                scene.ensure_time_capacity(visible_seconds + 180.0, margin=120.0)