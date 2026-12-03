import os
import uuid
import cv2
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QMessageBox

from src.playback.image_decoder import DEFAULT_IMAGE_DURATION_S, is_image
from src.ui.components.timeline_scene import TimelineScene
from src.ui.components.timeline_view import TimelineView
from src.processing import effect_stack as fx
from src.processing.effects_catalog import get_effect_info

ADJUSTMENT_DEFAULT_DURATION_S = 5.0

def get_media_duration(file_path: str) -> float:
    """Récupère la durée d'un média en secondes via OpenCV (durée par défaut pour une image)."""
    if is_image(file_path):
        return DEFAULT_IMAGE_DURATION_S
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
    """Composant complet de la timeline (ajout de pistes, zoom, coupe, tête de lecture)."""

    playhead_changed = pyqtSignal(float)
    clip_selected = pyqtSignal(object)
    media_imported_by_drop = pyqtSignal(str)
    effects_modified = pyqtSignal(object)  # clip dont la pile d'effets a changé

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

        btn_add_fx = QPushButton("+ Piste Effets")
        btn_add_fx.setStyleSheet(btn_style)
        btn_add_fx.setToolTip(
            "Ajouter un calque d'effets à la tête de lecture : ses effets s'appliquent à tout ce qui est en dessous"
        )
        btn_add_fx.clicked.connect(
            lambda: self.add_adjustment_layer(self.scene.playhead_time, [])
        )

        btn_zoom_out = QPushButton("−")
        btn_zoom_out.setStyleSheet(btn_style)
        btn_zoom_out.setToolTip("Dézoomer")
        btn_zoom_out.clicked.connect(lambda: self.scene.set_zoom(self.scene.pps - 8.0))

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setStyleSheet(btn_style)
        btn_zoom_in.setToolTip("Zoomer")
        btn_zoom_in.clicked.connect(lambda: self.scene.set_zoom(self.scene.pps + 8.0))

        btn_split = QPushButton("✂ Couper")
        btn_split.setStyleSheet(btn_style)
        btn_split.setToolTip("Couper le clip à la tête de lecture (C)")
        btn_split.clicked.connect(self.split_at_playhead)

        btn_remove_track = QPushButton("− Piste")
        btn_remove_track.setStyleSheet(btn_style)
        btn_remove_track.setToolTip(
            "Supprimer la piste sélectionnée (ou la dernière piste)"
        )
        btn_remove_track.clicked.connect(self._on_remove_track_clicked)

        btn_delete = QPushButton("🗑 Supprimer clip")
        btn_delete.setStyleSheet(btn_style)
        btn_delete.clicked.connect(lambda: self.scene.remove_selected_clip())

        toolbar.addWidget(lbl_title)
        toolbar.addWidget(self.lbl_timecode)
        toolbar.addWidget(btn_add_video)
        toolbar.addWidget(btn_add_audio)
        toolbar.addWidget(btn_add_fx)
        toolbar.addWidget(btn_remove_track)
        toolbar.addStretch()
        toolbar.addWidget(btn_zoom_out)
        toolbar.addWidget(btn_zoom_in)
        toolbar.addWidget(btn_split)
        toolbar.addWidget(btn_delete)
        layout.addLayout(toolbar)

        self.scene = TimelineScene()
        self.view = TimelineView(self.scene)
        layout.addWidget(self.view)

        self.view.media_dropped.connect(self._on_media_dropped)
        self.view.effect_dropped.connect(self._on_effect_dropped)
        self.scene.playhead_moved.connect(self._on_playhead_moved)
        self.scene.clip_selected.connect(self.clip_selected.emit)
        self.scene.effects_modified.connect(self.effects_modified.emit)

    def split_at_playhead(self) -> bool:
        return self.scene.split_at(self.scene.playhead_time)

    def _on_media_dropped(self, file_path: str, track_index: int, start_time: float):
        tracks = self.scene.tracks
        if 0 <= track_index < len(tracks) and tracks[track_index].get("type") == "effect":
            # Pas de média sur une piste d'effets : on prend la piste média la plus proche
            media_tracks = [i for i, t in enumerate(tracks) if t.get("type") != "effect"]
            if not media_tracks:
                return
            track_index = min(media_tracks, key=lambda i: abs(i - track_index))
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

    def _media_clips(self) -> list[dict]:
        return [i.clip_data for i in self.scene.clip_items if not fx.is_adjustment_clip(i.clip_data)]

    def get_clip_at(self, time_sec: float) -> dict | None:
        candidates = [
            c for c in self._media_clips()
            if c["start_time"] <= time_sec < c["start_time"] + c["duration"]
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda c: (c["track_index"], c["start_time"]))
        return candidates[0]

    def get_media_clip_at(self, time_sec: float) -> dict | None:
        """Clip vidéo/audio (hors images) prioritaire à `time_sec` : il pilote horloge et son."""
        candidates = []
        for c in self._media_clips():
            if is_image(c["file_path"]):
                continue
            if c["start_time"] <= time_sec < (c["start_time"] + c["duration"]):
                candidates.append(c)
        if not candidates:
            return None
        candidates.sort(key=lambda c: (c["track_index"], c["start_time"]))
        return candidates[0]

    def get_next_clip_after(self, time_sec: float) -> dict | None:
        upcoming = [c for c in self._media_clips() if c["start_time"] >= time_sec - 0.05]
        if not upcoming:
            return None
        upcoming.sort(key=lambda c: (c["start_time"], c["track_index"]))
        return upcoming[0]

    def get_total_duration(self) -> float:
        clips = self._media_clips()
        if not clips:
            return 0.0
        return round(max(c["start_time"] + c["duration"] for c in clips), 3)

    def export_state(self) -> tuple[list[dict], list[dict], float]:
        clips = [dict(item.clip_data) for item in self.scene.clip_items]
        return list(self.scene.tracks), clips, self.get_total_duration()

    def load_state(self, tracks: list[dict], clips: list[dict]):
        if tracks:
            self.scene.tracks = tracks
        for clip in clips:
            self.scene.add_clip(dict(clip))
        self.scene._update_scene_rect()

    def _on_remove_track_clicked(self):
        target_idx = self.scene.selected_track_index
        if target_idx is None:
            audio_indices = [
                i for i, t in enumerate(self.scene.tracks) if t.get("type") == "audio"
            ]
            target_idx = (
                audio_indices[-1] if audio_indices else len(self.scene.tracks) - 1
            )

        if 0 <= target_idx < len(self.scene.tracks):
            has_clips = any(
                int(item.clip_data.get("track_index", -1)) == target_idx
                for item in self.scene.clip_items
            )
            if has_clips:

                track_name = self.scene.tracks[target_idx].get("name", "cette piste")
                reply = QMessageBox.question(
                    self,
                    "Supprimer la piste",
                    f"La piste « {track_name} » contient des clips. Supprimer la piste et ses clips ?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

        self.scene.remove_track(target_idx)

    def _on_effect_dropped(self, kind: str, value: str, start_time: float, target: dict | None):
        effects = (
            [fx.new_instance(value)] if kind == "effect" and get_effect_info(value)
            else fx.preset_effects(value) if kind == "preset"
            else []
        )
        if not effects:
            return
        if target is not None:
            self.apply_effects_to_clip(target, effects)
        else:
            name = get_effect_info(value).name if kind == "effect" else value
            self.add_adjustment_layer(start_time, effects, name)

    def apply_effects_to_clip(self, clip: dict, effects: list[dict]):
        clip.setdefault("effects", []).extend(effects)
        self.scene.select_clip(clip)
        self.scene.notify_effects_modified(clip)

    def add_adjustment_layer(self, start_time: float, effects: list[dict], name: str = "Calque d'effets") -> dict:
        """Crée un calque d'effets sur la piste d'effets (créée au besoin) et le sélectionne."""
        duration = ADJUSTMENT_DEFAULT_DURATION_S
        clip = {
            "id": str(uuid.uuid4()),
            "kind": "adjustment",
            "name": name,
            "track_index": self.scene.ensure_effect_track(),
            "start_time": round(max(0.0, start_time), 3),
            "duration": duration,
            "in_point": 0.0,
            "out_point": duration,
            "effects": effects,
        }
        self.scene.add_clip(clip)
        self.scene.select_clip(clip)
        self.scene.notify_timeline_changed()
        self.scene.notify_effects_modified(clip)
        return clip

    def get_selected_clip(self) -> dict | None:
        for item in self.scene.selectedItems():
            if hasattr(item, "clip_data"):
                return item.clip_data
        return None

    def get_adjustment_stack(self, time_sec: float) -> list:
        """Effets des calques actifs à `time_sec`, prêts à être rendus."""
        return fx.adjustment_stack([i.clip_data for i in self.scene.clip_items], time_sec)
