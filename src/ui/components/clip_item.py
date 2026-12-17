import numpy as np
from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QGraphicsItem, QGraphicsRectItem

from src.playback.image_decoder import is_image
from src.playback.media_info import get_media_duration, has_video, is_audio_file
from src.processing.audio_effects import db_to_gain
from src.processing.audio_engine import (
    AUDIO_CACHE,
    CLIP_VOLUME,
    PEAKS_PER_SECOND,
    clip_can_sound,
    track_is_audible,
)
from src.processing.effect_stack import is_adjustment_clip, stack_keyframe_times
from src.processing.effects_catalog import get_effect_info

EDGE_GRAB_PX = 8  # largeur de la zone de saisie sur les bords d'un clip
MIN_IMAGE_DURATION_S = 0.2
RESIZE_STEP_S = 0.1  # pas d'arrondi pendant l'étirement (images, calques)
TRIM_STEP_S = 0.04  # pas d'arrondi pendant le rognage d'une vidéo (1 image à 25 i/s)


class _AudioEvents(QObject):
    """Relais vers le thread de l'interface : un fichier son vient d'être décodé."""

    ready = pyqtSignal(str)

    def notify(self, path: str):
        try:
            self.ready.emit(path)
        except RuntimeError:
            pass


AUDIO_EVENTS = _AudioEvents()
AUDIO_CACHE.add_listener(AUDIO_EVENTS.notify)


def clip_fits_track(clip: dict, track_type: str) -> bool:
    """Un calque va sur une piste d'effets, une image sur une piste vidéo, un son sur une piste audio."""
    if is_adjustment_clip(clip):
        return track_type == "effect"
    if track_type == "effect":
        return False
    path = clip.get("file_path", "")
    if track_type == "audio":
        return not is_image(path)
    return is_image(path) or (not is_audio_file(path) and has_video(path))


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

        # Tous les clips se rognent par leurs bords. Une vidéo ou un son est limité
        # par la durée de son média ; une image ou un calque s'étire librement.
        self._is_media = not is_adjustment_clip(clip_data) and not is_image(clip_data.get("file_path", ""))
        self._resizable = True
        self._resize_edge: str | None = None
        self._resize_origin_x = 0.0
        self._orig_start = 0.0
        self._orig_duration = 0.0
        self._orig_in = 0.0

        self.setAcceptHoverEvents(True)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._wave_key = None
        self._wave_path: QPainterPath | None = None
        if self._is_media:
            AUDIO_CACHE.request(clip_data.get("file_path", ""))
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

    # Étirement par les bords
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

    def _media_duration(self) -> float:
        if "media_duration" not in self.clip_data:
            self.clip_data["media_duration"] = get_media_duration(self.clip_data["file_path"])
        return float(self.clip_data["media_duration"])

    def _apply_resize(self, scene_x: float):
        orig_end = self._orig_start + self._orig_duration
        edge_time = orig_end if self._resize_edge == "right" else self._orig_start
        edge_x = self.header_width + edge_time * self.pps + (scene_x - self._resize_origin_x)

        scene = self.scene()
        snap = scene.snap_offset([edge_x], exclude=self) if scene and hasattr(scene, "snap_offset") else 0.0
        delta = (edge_x + snap - self.header_width) / self.pps - edge_time
        if not snap:
            step = TRIM_STEP_S if self._is_media else RESIZE_STEP_S
            delta = round(delta / step) * step

        in_point = self._orig_in
        if self._resize_edge == "right":
            new_start = self._orig_start
            new_duration = max(MIN_IMAGE_DURATION_S, self._orig_duration + delta)
            if self._is_media:
                new_duration = min(new_duration, self._media_duration() - in_point)
        else:  # bord gauche : le début bouge, la fin reste fixe
            lower = 0.0
            if self._is_media:
                # Impossible de remonter avant le début du média
                lower = max(0.0, self._orig_start - self._orig_in)
            new_start = max(lower, min(self._orig_start + delta, orig_end - MIN_IMAGE_DURATION_S))
            new_duration = orig_end - new_start
            if self._is_media:
                in_point = self._orig_in + (new_start - self._orig_start)

        self.clip_data["start_time"] = round(new_start, 3)
        self.clip_data["duration"] = round(new_duration, 3)
        self.clip_data["in_point"] = round(in_point, 3)
        self.clip_data["out_point"] = round(in_point + new_duration, 3)
        self.update_geometry()
        if scene and hasattr(scene, "sync_transition_items"):
            scene.sync_transition_items()

        scene = self.scene()
        if scene and hasattr(scene, "ensure_time_capacity"):
            scene.ensure_time_capacity(new_start + new_duration + 60.0, margin=120.0)

    # Souris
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
                self._orig_in = float(self.clip_data.get("in_point", 0.0))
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

        old_track = int(self.clip_data.get("track_index", 0))
        current_x = self.rect().x() + self.pos().x()
        current_y = self.rect().y() + self.pos().y()

        new_start = max(0.0, (current_x - self.header_width) / self.pps)
        raw_track = int(
            (current_y - self.ruler_height + self.track_height / 2) // self.track_height
        )
        new_track = max(0, min(len(self.tracks) - 1, raw_track))
        if not self._track_accepts(new_track):
            # Un calque d'effets reste sur une piste d'effets, un média sur une piste média
            new_track = old_track

        self.clip_data["start_time"] = round(new_start, 3)
        self.clip_data["track_index"] = new_track
        self.update_geometry(self.pps, self.tracks)

        if self.scene() and hasattr(self.scene(), "notify_timeline_changed"):
            self.scene().notify_timeline_changed()

    def itemChange(self, change, value):
        # Magnétisme pendant le déplacement : le début ou la fin du clip
        # s'aimante sur les bords des autres clips et sur la tête de lecture.
        if (
            change == QGraphicsItem.GraphicsItemChange.ItemPositionChange
            and not self._resize_edge
            and self.scene() is not None
            and hasattr(self.scene(), "snap_offset")
        ):
            r = self.rect()
            start_x = r.left() + value.x()
            corr = self.scene().snap_offset([start_x, start_x + r.width()], exclude=self)
            min_dx = self.header_width - r.left()  # pas avant 0 s
            return QPointF(max(min_dx, value.x() + corr), value.y())
        return super().itemChange(change, value)

    def _track_accepts(self, track_index: int) -> bool:
        if not (0 <= track_index < len(self.tracks)):
            return False
        return clip_fits_track(self.clip_data, self.tracks[track_index].get("type", "video"))

    def set_drop_highlight(self, active: bool):
        if getattr(self, "_drop_highlight", False) != active:
            self._drop_highlight = active
            self.update()

    def _paint_drop_highlight(self, painter: QPainter, rect: QRectF):
        if getattr(self, "_drop_highlight", False):
            painter.setBrush(QColor(255, 255, 255, 40))
            painter.setPen(QPen(QColor("white"), 2, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 5, 5)

    def _effects_summary(self) -> str:
        effects = self.clip_data.get("effects") or []
        names = []
        for inst in effects:
            info = get_effect_info(inst.get("effect_id", "")) if isinstance(inst, dict) else None
            if info is not None and inst.get("enabled", True):
                names.append(info.name)
        if not names:
            return "fx (contournés)" if effects else ""
        text = ", ".join(names[:2])
        if len(names) > 2:
            text += f" +{len(names) - 2}"
        return "fx " + text

    def _paint_effects_info(self, painter: QPainter, rect: QRectF, selected: bool):
        """Badge des effets (bas gauche) et losanges des images clés."""
        effects = [e for e in (self.clip_data.get("effects") or []) if isinstance(e, dict)]
        summary = self._effects_summary()
        if summary:
            painter.setPen(QColor("#F7DC6F"))
            painter.setFont(QFont("Sans", 7, QFont.Weight.Bold))
            painter.drawText(
                rect.adjusted(12, 2, -12, -2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom | Qt.TextFlag.TextSingleLine,
                summary,
            )

        audio = self.clip_data.get("audio")
        times = stack_keyframe_times(effects + ([audio] if isinstance(audio, dict) else []))
        if not times:
            return
        in_point = float(self.clip_data.get("in_point", 0.0))
        duration = float(self.clip_data.get("duration", 0.0))
        y = rect.top() + 5
        painter.setPen(QPen(QColor("#1A0C2E"), 1))
        painter.setBrush(QColor("#F1C40F") if selected else QColor(241, 196, 15, 150))
        for t in times:
            local = t - in_point
            if local < -1e-6 or local > duration + 1e-6:
                continue
            x = rect.left() + local * self.pps
            painter.drawPolygon(QPolygonF([
                QPointF(x, y - 4), QPointF(x + 4, y), QPointF(x, y + 4), QPointF(x - 4, y),
            ]))

    def paint(self, painter: QPainter, option, widget=None):
        rect = self.rect()
        is_selected = self.isSelected()

        track_idx = self.clip_data.get("track_index", 0)
        track_type = "video"
        if 0 <= track_idx < len(self.tracks):
            track_type = self.tracks[track_idx].get("type", "video")

        base_color = QColor("#1F6E8C") if track_type == "audio" else QColor("#6C3483")
        silent = self._is_silenced()
        if silent and track_type == "audio":
            base_color = QColor("#2C3E50")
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
        if track_type == "audio":
            self._paint_waveform(painter, rect, silent)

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
        state = self._audio_state_label()
        if state:
            label = f"{state}  {label}"
        text_rect = rect.adjusted(text_margin, 2, -text_margin, -12)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
            label,
        )
        self._paint_effects_info(painter, rect, is_selected)
        self._paint_drop_highlight(painter, rect)


    def _is_silenced(self) -> bool:
        audio = self.clip_data.get("audio")
        muted = isinstance(audio, dict) and audio.get("muted")
        idx = int(self.clip_data.get("track_index", 0))
        return bool(muted or self.clip_data.get("audio_detached") or not track_is_audible(self.tracks, idx))

    def _audio_state_label(self) -> str:
        if not self._is_media or not clip_can_sound(self.clip_data):
            return ""
        if self.clip_data.get("audio_detached"):
            return "[son séparé]"
        audio = self.clip_data.get("audio")
        if isinstance(audio, dict) and audio.get("muted"):
            return "[muet]"
        return ""

    def _paint_waveform(self, painter: QPainter, rect: QRectF, silent: bool):
        """Forme d'onde du son utilisé par le clip, à l'échelle de son volume."""
        if not self._is_media:
            return
        peaks = AUDIO_CACHE.peaks(self.clip_data.get("file_path", ""))
        if peaks is None or not len(peaks):
            return
        audio = self.clip_data.get("audio") or {}
        volume = CLIP_VOLUME.clamp((audio.get("params") or {}).get("volume", 0.0))
        in_point = float(self.clip_data.get("in_point", 0.0))
        duration = float(self.clip_data.get("duration", 0.0))
        points = max(1, min(int(rect.width()), 1500))  # au-delà, l'oeil ne voit pas la différence
        key = (points, in_point, duration, volume, len(peaks))
        if key != self._wave_key:
            self._wave_key = key
            self._wave_path = self._build_wave_path(peaks, in_point, duration, points, db_to_gain(volume))
        if self._wave_path is None:
            return
        painter.save()
        painter.translate(rect.left(), rect.center().y() + 4)
        painter.scale(rect.width() / points, (rect.height() - 18) / 2.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(120, 140, 150, 110) if silent else QColor(127, 219, 255, 150))
        painter.drawPath(self._wave_path)
        painter.restore()

    @staticmethod
    def _build_wave_path(peaks: np.ndarray, in_point: float, duration: float, points: int, gain: float):
        edges = (in_point + np.linspace(0.0, duration, points + 1)) * PEAKS_PER_SECOND
        starts = np.clip(edges[:-1].astype(np.int64), 0, len(peaks) - 1)
        values = np.maximum.reduceat(peaks, starts) if len(starts) else np.zeros(0, np.float32)
        values = np.clip(values * gain, 0.0, 1.0)
        if not values.any():
            return None
        path = QPainterPath()
        path.moveTo(0.0, 0.0)
        for x, v in enumerate(values):
            path.lineTo(float(x), -float(v))
        for x in range(len(values) - 1, -1, -1):
            path.lineTo(float(x), float(values[x]))
        path.closeSubpath()
        return path


class EffectItem(ClipItem):
    """Calque d'effets posé sur une piste d'effets (orange) : agit sur tout ce qui est dessous."""

    def paint(self, painter: QPainter, option, widget=None):
        rect = self.rect()
        selected = self.isSelected()
        color = QColor("#B9550F")
        if selected:
            color = color.lighter(125)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(QColor("#F1C40F") if selected else QColor("#F5B041"), 2 if selected else 1))
        painter.drawRoundedRect(rect, 5, 5)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 170 if selected else 80))
        grip_y = rect.center().y() - 8
        painter.drawRoundedRect(QRectF(rect.left() + 3, grip_y, 3, 16), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(rect.right() - 6, grip_y, 3, 16), 1.5, 1.5)

        painter.setPen(QColor("white"))
        painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
        label = f"✨ {self.clip_data['name']} ({self.clip_data['duration']:.1f}s)"
        painter.drawText(
            rect.adjusted(12, 2, -12, -12),
            Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
            label,
        )
        self._paint_effects_info(painter, rect, selected)
        self._paint_drop_highlight(painter, rect)