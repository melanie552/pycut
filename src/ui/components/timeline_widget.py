import os
import uuid
import cv2
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from src.ui.components.timeline_scene import TimelineScene
from src.ui.components.timeline_view import TimelineView


def get_media_duration(file_path: str) -> float:
    """Récupère la durée d'un média en secondes via OpenCV."""
    cap = cv2.VideoCapture(file_path)
    if not cap.isOpened():
        return 5.0
    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    if fps and fps > 0 and frame_count > 0:
        return round(frame_count / fps, 3)
    return 5.0


class TimelineWidget(QFrame):
    """Composant complet de la timeline (ajout de pistes, zoom, tête de lecture)."""

    playhead_changed = pyqtSignal(float)
    clip_selected = pyqtSignal(object)
    media_imported_by_drop = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #25133E; border-radius: 8px; padding: 8px;")
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        toolbar = QHBoxLayout()
        lbl_title = QLabel("Timeline Multipistes")
        lbl_title.setStyleSheet("color: #E0B0FF; font-weight: bold; font-size: 14px;")

        self.lbl_timecode = QLabel("00:00.0")
        self.lbl_timecode.setStyleSheet(
            "color: #F1C40F; font-family: monospace; font-weight: bold; padding: 0 10px;"
        )

        btn_style = """
            QPushButton {
                background-color: #3A1F5D;
                color: white;
                border-radius: 4px;
                padding: 4px 10px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #5D2A80; }
        """

        btn_add_video = QPushButton("+ Piste Vidéo")
        btn_add_video.setStyleSheet(btn_style)
        btn_add_video.clicked.connect(lambda: self.scene.add_track("video"))

        btn_add_audio = QPushButton("+ Piste Audio")
        btn_add_audio.setStyleSheet(btn_style)
        btn_add_audio.clicked.connect(lambda: self.scene.add_track("audio"))

        btn_zoom_out = QPushButton("−")
        btn_zoom_out.setStyleSheet(btn_style)
        btn_zoom_out.setToolTip("Dézoomer")
        btn_zoom_out.clicked.connect(lambda: self.scene.set_zoom(self.scene.pps - 8.0))

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setStyleSheet(btn_style)
        btn_zoom_in.setToolTip("Zoomer")
        btn_zoom_in.clicked.connect(lambda: self.scene.set_zoom(self.scene.pps + 8.0))

        btn_delete = QPushButton("🗑 Supprimer clip")
        btn_delete.setStyleSheet(btn_style)
        btn_delete.clicked.connect(lambda: self.scene.remove_selected_clip())

        toolbar.addWidget(lbl_title)
        toolbar.addWidget(self.lbl_timecode)
        toolbar.addWidget(btn_add_video)
        toolbar.addWidget(btn_add_audio)
        toolbar.addStretch()
        toolbar.addWidget(btn_zoom_out)
        toolbar.addWidget(btn_zoom_in)
        toolbar.addWidget(btn_delete)
        layout.addLayout(toolbar)

        self.scene = TimelineScene()
        self.view = TimelineView(self.scene)
        layout.addWidget(self.view)

        self.view.media_dropped.connect(self._on_media_dropped)
        self.scene.playhead_moved.connect(self._on_playhead_moved)
        self.scene.clip_selected.connect(self.clip_selected.emit)

    def _on_media_dropped(self, file_path: str, track_index: int, start_time: float):
        duration = get_media_duration(file_path)
        clip_data = {
            "id": str(uuid.uuid4()),
            "name": os.path.basename(file_path),
            "file_path": file_path,
            "track_index": track_index,
            "start_time": start_time,
            "duration": duration,
            "in_point": 0.0,
            "out_point": duration,
        }
        self.scene.add_clip(clip_data)
        self.media_imported_by_drop.emit(file_path)

    def _on_playhead_moved(self, seconds: float):
        self.update_timecode_label(seconds)
        self.playhead_changed.emit(seconds)

    def update_timecode_label(self, seconds: float):
        mins, secs = divmod(seconds, 60)
        self.lbl_timecode.setText(f"{int(mins):02d}:{secs:04.1f}")

    def set_playhead_from_player(self, seconds: float):
        self.scene.set_playhead_time(seconds)
        self.update_timecode_label(seconds)

    def get_playhead_time(self) -> float:
        return self.scene.playhead_time

    def get_clip_at(self, time_sec: float) -> dict | None:
        candidates = []
        for item in self.scene.clip_items:
            c = item.clip_data
            if c["start_time"] <= time_sec < (c["start_time"] + c["duration"]):
                candidates.append(c)
        if not candidates:
            return None
        candidates.sort(key=lambda c: c["track_index"])
        return candidates[0]

    def get_next_clip_after(self, time_sec: float) -> dict | None:
        upcoming = [
            item.clip_data
            for item in self.scene.clip_items
            if item.clip_data["start_time"] >= time_sec - 0.05
        ]
        if not upcoming:
            return None
        upcoming.sort(key=lambda c: (c["start_time"], c["track_index"]))
        return upcoming[0]

    def get_total_duration(self) -> float:
        if not self.scene.clip_items:
            return 0.0
        return round(
            max(
                item.clip_data["start_time"] + item.clip_data["duration"]
                for item in self.scene.clip_items
            ),
            3,
        )

    def export_state(self) -> tuple[list[dict], list[dict], float]:
        clips = [dict(item.clip_data) for item in self.scene.clip_items]
        return list(self.scene.tracks), clips, self.get_total_duration()

    def load_state(self, tracks: list[dict], clips: list[dict]):
        if tracks:
            self.scene.tracks = tracks
        for clip in clips:
            self.scene.add_clip(dict(clip))
        self.scene._update_scene_rect()