import copy
import uuid
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsLineItem, QGraphicsScene
import math

from src.processing.effect_stack import is_adjustment_clip, normalize_clip
from src.ui.components.clip_item import ClipItem, EffectItem

HEADER_WIDTH = 125
RULER_HEIGHT = 28
TRACK_HEIGHT = 52


class TimelineScene(QGraphicsScene):
    """Scène graphique gérant les pistes vidéo/audio, la règle et la tête de lecture."""

    playhead_moved = pyqtSignal(float)
    clip_selected = pyqtSignal(object)
    timeline_changed = pyqtSignal()
    effects_modified = pyqtSignal(object)  # clip dont la pile d'effets a changé

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pps = 30.0
        self.total_seconds = 120
        self.playhead_time = 0.0
        self._scrubbing_ruler = False
        self._scrubbing_playhead = False

        self.selected_track_index: int | None = None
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

    def _playhead_x(self) -> float:
        return HEADER_WIDTH + self.playhead_time * self.pps

    def _is_near_playhead(self, pos, tolerance_px: float = 6.0) -> bool:
        total_height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        if pos.x() < HEADER_WIDTH or pos.y() < 0.0 or pos.y() > total_height:
            return False
        return abs(pos.x() - self._playhead_x()) <= tolerance_px

    def _scrub_to_scene_x(self, x: float):
        new_time = max(0.0, (x - HEADER_WIDTH) / self.pps)
        self.set_playhead_time(new_time)
        self.playhead_moved.emit(self.playhead_time)

    def _update_scene_rect(self):
        width = HEADER_WIDTH + self.total_seconds * self.pps
        height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        self.setSceneRect(0, 0, width, height)
        self.set_playhead_time(self.playhead_time)
        self.invalidate(self.sceneRect(), QGraphicsScene.SceneLayer.BackgroundLayer)
        self.update()

    def add_track(self, track_type: str):
        """Ajoute autant de pistes vidéo (en haut) ou audio (en bas) que souhaité."""
        if track_type == "effect":
            effect_count = sum(1 for t in self.tracks if t["type"] == "effect")
            new_track = {
                "id": str(uuid.uuid4()),
                "name": f"Effets {effect_count + 1}",
                "type": "effect",
            }
            self.tracks.insert(0, new_track)
            for item in self.clip_items:
                item.clip_data["track_index"] += 1
        elif track_type == "video":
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

    def _find_split_target(self, time_sec: float, min_duration: float) -> ClipItem | None:
        def contains_cut(item: ClipItem) -> bool:
            c = item.clip_data
            start = float(c["start_time"])
            end = start + float(c["duration"])
            return (time_sec - start) >= min_duration and (end - time_sec) >= min_duration

        selected = [
            item
            for item in self.selectedItems()
            if isinstance(item, ClipItem) and contains_cut(item)
        ]
        if selected:
            return selected[0]

        # Sans sélection, on ne coupe que les médias (pas les calques d'effets)
        candidates = [
            item for item in self.clip_items
            if contains_cut(item) and not is_adjustment_clip(item.clip_data)
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda item: item.clip_data.get("track_index", 0))
        return candidates[0]

    def split_at(
        self, time_sec: float | None = None, min_duration: float = 0.05
    ) -> bool:
        """Coupe le clip sélectionné (si sous la tête de lecture) ou le clip sous la tête de lecture."""
        t = self.playhead_time if time_sec is None else float(time_sec)
        target_item = self._find_split_target(t, min_duration)
        if target_item is None:
            return False

        left_data = target_item.clip_data
        old_start = float(left_data["start_time"])
        old_duration = float(left_data["duration"])
        old_in = float(left_data.get("in_point", 0.0))
        old_out = float(left_data.get("out_point", old_in + old_duration))

        cut_time = round(t, 3)
        delta = round(cut_time - old_start, 3)
        right_duration = round(old_duration - delta, 3)

        if delta < min_duration or right_duration < min_duration:
            return False

        left_data["duration"] = delta
        left_data["out_point"] = round(old_in + delta, 3)
        target_item.update_geometry(self.pps, self.tracks)

        right_in = round(old_in + delta, 3)
        # Copie profonde : chaque moitié a ses propres réglages d'effets.
        # Les images clés sont en temps média, elles restent donc bien placées.
        right_data = copy.deepcopy(left_data)
        right_data.update({
            "id": str(uuid.uuid4()),
            "start_time": cut_time,
            "duration": right_duration,
            "in_point": right_in,
            "out_point": max(right_in + right_duration, old_out),
        })
        for inst in right_data.get("effects") or []:
            inst["uid"] = uuid.uuid4().hex
        self.add_clip(right_data)

        self.clearSelection()
        right_item = self.clip_items[-1]
        right_item.setSelected(True)

        self.clip_selected.emit(right_data)
        self.timeline_changed.emit()
        return True

    def drawBackground(self, painter: QPainter, rect: QRectF):
        painter.fillRect(rect, QColor("#1A0C2E"))

        total_height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        total_width = HEADER_WIDTH + self.total_seconds * self.pps

        painter.fillRect(QRectF(0, 0, total_width, RULER_HEIGHT), QColor("#25133E"))

        for idx, track in enumerate(self.tracks):
            y = RULER_HEIGHT + idx * TRACK_HEIGHT
            is_audio = track.get("type") == "audio"
            is_effect = track.get("type") == "effect"
            if is_audio:
                row_color = QColor("#142230")
            elif is_effect:
                row_color = QColor("#2A1A12")
            else:
                row_color = QColor("#201036") if idx % 2 == 0 else QColor("#1A0C2E")
            painter.fillRect(
                QRectF(HEADER_WIDTH, y, total_width - HEADER_WIDTH, TRACK_HEIGHT),
                row_color,
            )

            header_color = (
                QColor("#1B3649") if is_audio else QColor("#3D2416") if is_effect else QColor("#2D1B4E")
            )
            painter.fillRect(QRectF(0, y, HEADER_WIDTH, TRACK_HEIGHT), header_color)
            painter.setPen(QPen(QColor("#3A1F5D"), 1))
            painter.drawRect(QRectF(0, y, HEADER_WIDTH, TRACK_HEIGHT))
            painter.drawLine(
                HEADER_WIDTH,
                int(y + TRACK_HEIGHT),
                int(total_width),
                int(y + TRACK_HEIGHT),
            )

            badge = "🔊" if is_audio else "✨" if is_effect else "🎬"
            painter.setPen(
                QColor("#7FDBFF") if is_audio else QColor("#F5B041") if is_effect else QColor("#E0B0FF")
            )
            painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
            painter.drawText(
                QRectF(8, y, HEADER_WIDTH - 12, TRACK_HEIGHT),
                Qt.AlignmentFlag.AlignVCenter,
                f"{badge} {track['name']}",
            )

            if idx == self.selected_track_index:
                painter.save()
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#F1C40F"), 2))
                painter.drawRect(QRectF(1, y + 1, HEADER_WIDTH - 2, TRACK_HEIGHT - 2))
                painter.restore()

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

        # 1. Clic sur le playhead (n'importe où sur sa hauteur) ou sur la règle
        if self._is_near_playhead(pos) or (
            pos.y() <= RULER_HEIGHT and pos.x() >= HEADER_WIDTH
        ):
            self._scrubbing_playhead = True
            self._scrub_to_scene_x(pos.x())
            event.accept()
            return

        # 2. Sélection d'une piste dans l'en-tête à gauche
        if 0.0 <= pos.x() <= HEADER_WIDTH and pos.y() > RULER_HEIGHT:
            raw_idx = math.floor((pos.y() - RULER_HEIGHT) / TRACK_HEIGHT)
            if 0 <= raw_idx < len(self.tracks):
                self.selected_track_index = raw_idx
                self.invalidate(
                    self.sceneRect(), QGraphicsScene.SceneLayer.BackgroundLayer
                )
                self.update()
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if getattr(self, "_scrubbing_playhead", False):
            self._scrub_to_scene_x(event.scenePos().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if getattr(self, "_scrubbing_playhead", False):
            self._scrubbing_playhead = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def add_clip(self, clip_data: dict):
        normalize_clip(clip_data)
        cls = EffectItem if is_adjustment_clip(clip_data) else ClipItem
        item = cls(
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

    def remove_track(self, track_index: int | None = None) -> bool:
        """Supprime une piste (sélectionnée, ciblée, ou la dernière piste ajoutée)."""
        if len(self.tracks) <= 1:
            return False

        if track_index is None:
            track_index = self.selected_track_index

        if track_index is None or not (0 <= track_index < len(self.tracks)):
            # Par défaut, retire la dernière piste audio si présente, sinon la dernière piste vidéo
            audio_indices = [i for i, t in enumerate(self.tracks) if t.get("type") == "audio"]
            track_index = audio_indices[-1] if audio_indices else len(self.tracks) - 1

        self.tracks.pop(track_index)

        kept_items: list[ClipItem] = []
        for item in self.clip_items:
            c_track = int(item.clip_data.get("track_index", 0))
            if c_track == track_index:
                if item.isSelected():
                    item.setSelected(False)
                self.removeItem(item)
            else:
                if c_track > track_index:
                    item.clip_data["track_index"] = c_track - 1
                kept_items.append(item)

        self.clip_items = kept_items

        if self.selected_track_index is not None:
            if not self.tracks:
                self.selected_track_index = None
            elif self.selected_track_index >= len(self.tracks):
                self.selected_track_index = len(self.tracks) - 1

        for item in self.clip_items:
            item.update_geometry(self.pps, self.tracks)

        self._update_scene_rect()
        self.clip_selected.emit(None)
        self.timeline_changed.emit()
        return True

    def ensure_effect_track(self) -> int:
        for i, t in enumerate(self.tracks):
            if t.get("type") == "effect":
                return i
        self.add_track("effect")
        return 0
    def item_for_clip(self, clip_data: dict) -> ClipItem | None:
        return next((i for i in self.clip_items if i.clip_data is clip_data), None)

    def select_clip(self, clip_data: dict):
        item = self.item_for_clip(clip_data)
        if item is not None and not item.isSelected():
            self.clearSelection()
            item.setSelected(True)

    def notify_effects_modified(self, clip_data: dict):
        """À appeler après toute modification de la pile d'effets d'un clip."""
        item = self.item_for_clip(clip_data)
        if item is not None:
            item.update()
        self.effects_modified.emit(clip_data)
