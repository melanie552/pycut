import copy
import uuid
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsLineItem, QGraphicsScene
import math

from src.processing import transitions as trx
from src.processing.effect_stack import is_adjustment_clip, normalize_clip
from src.processing.audio_engine import TRACK_VOLUME, link_group
from src.ui.components.clip_item import AUDIO_EVENTS, ClipItem, EffectItem
from src.ui.components.transition_item import TransitionItem

HEADER_WIDTH = 125
RULER_HEIGHT = 28
TRACK_HEIGHT = 52
SNAP_PX = 8.0
TRACK_BUTTON_W = 18
TRACK_BUTTON_H = 16


def track_button_rect(track_index: int, which: str) -> QRectF:
    """Bouton M (muet) ou S (solo) dans l'en-tête d'une piste."""
    y = RULER_HEIGHT + track_index * TRACK_HEIGHT + (TRACK_HEIGHT - TRACK_BUTTON_H) / 2
    x = HEADER_WIDTH - 2 * (TRACK_BUTTON_W + 3) if which == "mute" else HEADER_WIDTH - (TRACK_BUTTON_W + 3)
    return QRectF(x, y, TRACK_BUTTON_W, TRACK_BUTTON_H)


class TimelineScene(QGraphicsScene):
    """Scène graphique gérant les pistes vidéo/audio, la règle et la tête de lecture."""

    playhead_moved = pyqtSignal(float)
    clip_selected = pyqtSignal(object)
    timeline_changed = pyqtSignal()
    effects_modified = pyqtSignal(object)  # clip dont la pile d'effets a changé
    transition_selected = pyqtSignal(object)  # transition sélectionnée (ou None)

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
        self.transitions: list[dict] = []
        self.transition_items: list[TransitionItem] = []
        self.snapping = True  # magnétisme : les bords des clips s'aimantent

        # Connecté en premier : les transitions sont recalées avant tout autre abonné
        self.timeline_changed.connect(self.sync_transition_items)
        self.selectionChanged.connect(self._on_selection_changed)
        AUDIO_EVENTS.ready.connect(self._on_audio_ready)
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
        self.sync_transition_items()
        self._update_scene_rect()

    def set_playhead_time(self, seconds: float):
        self.playhead_time = max(0.0, seconds)
        self.ensure_time_capacity(self.playhead_time + 30.0, margin=120.0)

        x = HEADER_WIDTH + self.playhead_time * self.pps
        height = RULER_HEIGHT + len(self.tracks) * TRACK_HEIGHT
        self.playhead_line.setLine(x, 0, x, height)

    def notify_timeline_changed(self):
        self.timeline_changed.emit()

    def _on_audio_ready(self, path: str):
        """Un fichier vient d'être décodé : on peut dessiner sa forme d'onde."""
        for item in self.clip_items:
            if item.clip_data.get("file_path") == path:
                item.update()

    def _refresh_headers(self):
        self.invalidate(self.sceneRect(), QGraphicsScene.SceneLayer.BackgroundLayer)
        self.update()

    def toggle_track_flag(self, track_index: int, flag: str):
        """Active / désactive « muted » ou « solo » sur une piste."""
        if not (0 <= track_index < len(self.tracks)):
            return
        track = self.tracks[track_index]
        track[flag] = not track.get(flag, False)
        self._refresh_headers()
        for item in self.clip_items:
            item.update()
        self.timeline_changed.emit()

    def set_track_volume(self, track_index: int, volume_db: float):
        if 0 <= track_index < len(self.tracks):
            self.tracks[track_index]["volume"] = TRACK_VOLUME.clamp(volume_db)
            self._refresh_headers()
            self.timeline_changed.emit()

    def track_at(self, pos) -> int | None:
        if pos.y() <= RULER_HEIGHT:
            return None
        idx = math.floor((pos.y() - RULER_HEIGHT) / TRACK_HEIGHT)
        return idx if 0 <= idx < len(self.tracks) else None

    def _on_selection_changed(self):
        selected = self.selectedItems()
        if selected and isinstance(selected[0], TransitionItem):
            self.clip_selected.emit(None)
            self.transition_selected.emit(selected[0].transition)
        elif selected and isinstance(selected[0], ClipItem):
            self.transition_selected.emit(None)
            self.clip_selected.emit(selected[0].clip_data)
        else:
            self.transition_selected.emit(None)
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
        # Vidéo au son séparé ou son séparé : les deux moitiés restent reliées
        group = link_group(left_data)
        if group and (left_data.get("audio_detached") or left_data.get("linked_to")):
            left_data["link_group"] = group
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

        # Une transition posée sur la fin du clip appartient désormais à la moitié droite
        for tr in self.transitions:
            if tr.get("clip_a") == left_data["id"]:
                tr["clip_a"] = right_data["id"]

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
            name_width = HEADER_WIDTH - 12 if is_effect else HEADER_WIDTH - 2 * (TRACK_BUTTON_W + 3) - 10
            name_rect = QRectF(8, y, name_width, TRACK_HEIGHT)
            volume = float(track.get("volume", 0.0) or 0.0)
            if not is_effect and volume:
                name_rect = QRectF(8, y, name_width, TRACK_HEIGHT - 12)
            painter.drawText(
                name_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
                painter.fontMetrics().elidedText(f"{badge} {track['name']}", Qt.TextElideMode.ElideRight, int(name_width)),
            )
            if not is_effect:
                if volume:
                    painter.setFont(QFont("Sans", 7))
                    painter.setPen(QColor("#B892D6"))
                    painter.drawText(
                        QRectF(8, y + TRACK_HEIGHT - 20, name_width, 14),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        f"{volume:+.1f} dB",
                    )
                self._draw_track_button(painter, idx, "mute", "M", bool(track.get("muted")), QColor("#C0392B"))
                self._draw_track_button(painter, idx, "solo", "S", bool(track.get("solo")), QColor("#D4AC0D"))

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

    def _draw_track_button(self, painter: QPainter, idx: int, which: str, text: str, active: bool, color: QColor):
        rect = track_button_rect(idx, which)
        painter.save()
        painter.setPen(QPen(QColor("#5D2A80"), 1))
        painter.setBrush(color if active else QColor("#25133E"))
        painter.drawRoundedRect(rect, 3, 3)
        painter.setPen(QColor("white") if active else QColor("#8E7AA8"))
        painter.setFont(QFont("Sans", 7, QFont.Weight.Bold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def mousePressEvent(self, event):
        pos = event.scenePos()

        # Boutons muet / solo de l'en-tête d'une piste
        if event.button() == Qt.MouseButton.LeftButton and 0.0 <= pos.x() <= HEADER_WIDTH:
            idx = self.track_at(pos)
            if idx is not None and self.tracks[idx].get("type") != "effect":
                for which, flag in (("mute", "muted"), ("solo", "solo")):
                    if track_button_rect(idx, which).contains(pos):
                        self.toggle_track_flag(idx, flag)
                        event.accept()
                        return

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

    def remove_clip(self, clip_data: dict):
        item = self.item_for_clip(clip_data)
        if item is None:
            return
        if item.isSelected():
            item.setSelected(False)
        self.clip_items.remove(item)
        self.removeItem(item)

    def remove_selected_clip(self):
        for item in list(self.selectedItems()):
            if isinstance(item, ClipItem):
                self.clip_items.remove(item)
                self.removeItem(item)
            elif isinstance(item, TransitionItem):
                self.remove_transition(item.transition, notify=False)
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

    # Transitions

    def clips_by_id(self) -> dict[str, dict]:
        return {i.clip_data["id"]: i.clip_data for i in self.clip_items}

    def transition_on_edge(self, clip_id: str, edge: str) -> dict | None:
        """Transition déjà posée sur le début ("start") ou la fin ("end") d'un clip."""
        key = "clip_b" if edge == "start" else "clip_a"
        return next((t for t in self.transitions if t.get(key) == clip_id), None)

    def add_transition(self, tr: dict):
        self.transitions.append(tr)
        self.timeline_changed.emit()
        item = next((i for i in self.transition_items if i.transition is tr), None)
        if item is not None:
            self.clearSelection()
            item.setSelected(True)

    def remove_transition(self, tr: dict, notify: bool = True):
        if tr in self.transitions:
            self.transitions.remove(tr)
        if notify:
            self.timeline_changed.emit()
        else:
            self.sync_transition_items()

    def notify_transition_edited(self, tr: dict):
        self.timeline_changed.emit()

    def sync_transition_items(self):
        """Supprime les transitions devenues invalides et recale leurs blocs."""
        clips = self.clips_by_id()
        self.transitions = [t for t in self.transitions if trx.is_valid(t, clips)]
        for tr in self.transitions:
            tr["duration"] = round(
                max(trx.MIN_TRANSITION_S, min(float(tr["duration"]), trx.max_duration(tr, clips))), 3
            )

        by_tr = {id(i.transition): i for i in self.transition_items}
        kept: list[TransitionItem] = []
        for tr in self.transitions:
            item = by_tr.pop(id(tr), None)
            if item is None:
                item = TransitionItem(tr, HEADER_WIDTH, RULER_HEIGHT, TRACK_HEIGHT)
                self.addItem(item)
            win = trx.window(tr, clips)
            item.update_geometry(win[0], win[1], trx.track_of(tr, clips), trx.cut_time(tr, clips), self.pps)
            kept.append(item)
        for orphan in by_tr.values():
            if orphan.isSelected():
                orphan.setSelected(False)
            self.removeItem(orphan)
        self.transition_items = kept

    # Magnétisme

    def snap_points(self, exclude=None) -> list[float]:
        points = [HEADER_WIDTH, self._playhead_x()]
        for item in self.clip_items:
            if item is exclude or item.isSelected() and exclude is not None and exclude.isSelected():
                continue
            r = item.rect()
            points.extend((r.left() + item.pos().x(), r.right() + item.pos().x()))
        return points

    def snap_offset(self, xs: list[float], exclude=None) -> float:
        """Correction en x pour aimanter l'un des `xs` sur un bord proche (0 si rien)."""
        if not self.snapping:
            return 0.0
        best = 0.0
        best_dist = SNAP_PX + 1
        for point in self.snap_points(exclude):
            for x in xs:
                d = abs(point - x)
                if d < best_dist:
                    best, best_dist = point - x, d
        return best if best_dist <= SNAP_PX else 0.0

    # État complet (annuler / rétablir)

    def snapshot(self) -> dict:
        return {
            "tracks": copy.deepcopy(self.tracks),
            "clips": [copy.deepcopy(i.clip_data) for i in self.clip_items],
            "transitions": copy.deepcopy(self.transitions),
        }

    def restore(self, state: dict):
        self.blockSignals(True)
        self.clearSelection()
        for item in self.clip_items:
            self.removeItem(item)
        for item in self.transition_items:
            self.removeItem(item)
        self.clip_items = []
        self.transition_items = []
        self.tracks = copy.deepcopy(state["tracks"])
        self.transitions = copy.deepcopy(state.get("transitions") or [])
        for clip in state["clips"]:
            self.add_clip(copy.deepcopy(clip))
        if self.selected_track_index is not None and self.selected_track_index >= len(self.tracks):
            self.selected_track_index = None
        self.sync_transition_items()
        self._update_scene_rect()
        self.blockSignals(False)
