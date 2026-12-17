from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QGraphicsView, QMenu

from src.playback.image_decoder import is_image
from src.playback.media_info import AUDIO_EXTENSIONS
from src.processing.audio_engine import clip_audio, clip_can_sound
from src.processing.effect_stack import EFFECTS_CLIPBOARD, is_adjustment_clip
from src.processing.transitions import TRANSITIONS
from src.ui.components.clip_item import ClipItem
from src.ui.components.effects_panel import EFFECT_MIME, PRESET_MIME, TRANSITION_MIME
from src.ui.components.transition_item import TransitionItem
from src.ui.components.timeline_scene import (
    HEADER_WIDTH,
    RULER_HEIGHT,
    TRACK_HEIGHT,
    TimelineScene,
)


class TimelineView(QGraphicsView):
    """Vue graphique : drop de médias et d'effets, menu contextuel des clips, raccourcis clavier."""

    media_dropped = pyqtSignal(str, int, float)
    # (type "effect" | "preset", identifiant, temps, clip ciblé ou None)
    effect_dropped = pyqtSignal(str, str, float, object)
    # (type de transition, piste, temps, clip ciblé ou None)
    transition_dropped = pyqtSignal(str, int, float, object)
    # (type de transition, clip, bord "start" | "end")
    transition_requested = pyqtSignal(str, object, str)
    snapping_toggled = pyqtSignal(bool)
    # (action audio, clip ou None pour la sélection)
    audio_action_requested = pyqtSignal(str, object)
    # (action, index de piste)
    track_action_requested = pyqtSignal(str, int)

    def __init__(self, scene: TimelineScene, parent=None):
        super().__init__(scene, parent)
        self.setAcceptDrops(True)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheBackground)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setStyleSheet(
            "border: 1px solid #3A1F5D; border-radius: 6px; background-color: #1A0C2E;"
        )
        self._highlighted: ClipItem | None = None

    def _accepts(self, mime) -> bool:
        return (
            mime.hasFormat(EFFECT_MIME)
            or mime.hasFormat(PRESET_MIME)
            or mime.hasFormat(TRANSITION_MIME)
            or mime.hasFormat("application/x-pycut-media")
            or mime.hasUrls()
        )

    def _is_effect_mime(self, mime) -> bool:
        return mime.hasFormat(EFFECT_MIME) or mime.hasFormat(PRESET_MIME)

    def _clip_item_at(self, view_pos) -> ClipItem | None:
        for item in self.items(view_pos):
            if isinstance(item, ClipItem):
                return item
        return None

    def _set_highlight(self, item: ClipItem | None):
        if self._highlighted is item:
            return
        if self._highlighted is not None:
            self._highlighted.set_drop_highlight(False)
        self._highlighted = item
        if item is not None:
            item.set_drop_highlight(True)

    def dragEnterEvent(self, event):
        if self._accepts(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        mime = event.mimeData()
        if not self._accepts(mime):
            event.ignore()
            return
        if self._is_effect_mime(mime) or mime.hasFormat(TRANSITION_MIME):
            item = self._clip_item_at(event.position().toPoint())
            if item is not None and mime.hasFormat(TRANSITION_MIME) and is_adjustment_clip(item.clip_data):
                item = None
            self._set_highlight(item)
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._set_highlight(None)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        mime = event.mimeData()
        self._set_highlight(None)
        scene: TimelineScene = self.scene()
        scene_pos = self.mapToScene(event.position().toPoint())
        start_time = max(0.0, round((scene_pos.x() - HEADER_WIDTH) / scene.pps, 3))

        # Transition : posée sur le point de montage le plus proche
        if mime.hasFormat(TRANSITION_MIME):
            type_id = bytes(mime.data(TRANSITION_MIME)).decode("utf-8")
            target = self._clip_item_at(event.position().toPoint())
            raw_track = int((scene_pos.y() - RULER_HEIGHT) // TRACK_HEIGHT)
            track_index = max(0, min(len(scene.tracks) - 1, raw_track))
            event.acceptProposedAction()
            exact_time = max(0.0, (scene_pos.x() - HEADER_WIDTH) / scene.pps)
            self.transition_dropped.emit(
                type_id, track_index, exact_time,
                target.clip_data if target and not is_adjustment_clip(target.clip_data) else None,
            )
            return

        # Effet ou préréglage glissé depuis la bibliothèque : sur un clip, il
        # s'ajoute à sa pile ; ailleurs, il crée un calque d'effets.
        if self._is_effect_mime(mime):
            kind = "effect" if mime.hasFormat(EFFECT_MIME) else "preset"
            fmt = EFFECT_MIME if kind == "effect" else PRESET_MIME
            value = bytes(mime.data(fmt)).decode("utf-8")
            target = self._clip_item_at(event.position().toPoint())
            event.acceptProposedAction()
            self.effect_dropped.emit(kind, value, start_time, target.clip_data if target else None)
            return

        # Média (vidéo / audio / image)
        file_path = None
        if mime.hasFormat("application/x-pycut-media"):
            file_path = bytes(mime.data("application/x-pycut-media")).decode("utf-8")
        elif mime.hasUrls():
            for url in mime.urls():
                candidate = url.toLocalFile()
                if candidate.lower().endswith((".mp4", ".avi", ".mov", ".mkv", *AUDIO_EXTENSIONS)) or is_image(candidate):
                    file_path = candidate
                    break

        if not file_path:
            event.ignore()
            return

        raw_track = int((scene_pos.y() - RULER_HEIGHT) // TRACK_HEIGHT)
        track_index = max(0, min(len(scene.tracks) - 1, raw_track))

        event.acceptProposedAction()
        self.media_dropped.emit(file_path, track_index, start_time)

    def _selected_clip(self) -> dict | None:
        for item in self.scene().selectedItems():
            if isinstance(item, ClipItem):
                return item.clip_data
        return None

    def copy_effects(self, clip: dict | None = None) -> bool:
        clip = clip or self._selected_clip()
        if clip and clip.get("effects"):
            EFFECTS_CLIPBOARD.copy(clip["effects"])
            return True
        return False

    def paste_effects(self, clip: dict | None = None) -> bool:
        clip = clip or self._selected_clip()
        if clip is None or not EFFECTS_CLIPBOARD.has_content():
            return False
        clip.setdefault("effects", []).extend(EFFECTS_CLIPBOARD.paste())
        self.scene().notify_effects_modified(clip)
        return True

    def _set_all_enabled(self, clip: dict, enabled: bool):
        for inst in clip.get("effects") or []:
            inst["enabled"] = enabled
        self.scene().notify_effects_modified(clip)

    def _clear_effects(self, clip: dict):
        clip["effects"] = []
        self.scene().notify_effects_modified(clip)

    def _track_menu(self, event, track_index: int):
        scene: TimelineScene = self.scene()
        track = scene.tracks[track_index]
        menu = QMenu(self)
        if track.get("type") != "effect":
            a = menu.addAction("Piste muette\tclic sur M", lambda: self.track_action_requested.emit("muted", track_index))
            a.setCheckable(True)
            a.setChecked(bool(track.get("muted")))
            a = menu.addAction("Piste en solo\tclic sur S", lambda: self.track_action_requested.emit("solo", track_index))
            a.setCheckable(True)
            a.setChecked(bool(track.get("solo")))
            menu.addSeparator()
            menu.addAction("Volume de la piste…", lambda: self.track_action_requested.emit("volume", track_index))
            a = menu.addAction("Remettre le volume à 0 dB", lambda: self.track_action_requested.emit("reset_volume", track_index))
            a.setEnabled(bool(track.get("volume")))
            menu.addSeparator()
        menu.addAction("Renommer la piste…", lambda: self.track_action_requested.emit("rename", track_index))
        menu.exec(event.globalPos())

    def _add_audio_menu(self, menu: QMenu, clip: dict):
        if not clip_can_sound(clip):
            return
        audio_menu = menu.addMenu("♪  Audio")
        muted = bool(clip_audio(clip).get("muted"))
        emit = self.audio_action_requested.emit
        audio_menu.addAction(
            ("Rétablir le son du clip" if muted else "Couper le son du clip") + "\tM",
            lambda: emit("toggle_mute", None),
        )
        scene: TimelineScene = self.scene()
        idx = int(clip.get("track_index", 0))
        on_video_track = 0 <= idx < len(scene.tracks) and scene.tracks[idx].get("type") == "video"
        if on_video_track:
            if clip.get("audio_detached"):
                audio_menu.addAction("Rattacher le son à la vidéo", lambda: emit("reattach", clip))
            else:
                audio_menu.addAction("Séparer le son de la vidéo\tCtrl+L", lambda: emit("detach", clip))
        audio_menu.addAction("Normaliser le volume (crête à -1 dB)", lambda: emit("normalize", None))
        audio_menu.addSeparator()
        audio_menu.addAction("Exporter le son du clip…", lambda: emit("export", clip))

    def contextMenuEvent(self, event):
        scene_pos = self.mapToScene(event.pos())
        if scene_pos.x() <= HEADER_WIDTH:
            idx = self.scene().track_at(scene_pos)
            if idx is not None:
                self._track_menu(event, idx)
                return
        for it in self.items(event.pos()):
            if isinstance(it, TransitionItem):
                self.scene().clearSelection()
                it.setSelected(True)
                menu = QMenu(self)
                menu.addAction("🗑  Supprimer la transition\tSuppr", self.scene().remove_selected_clip)
                menu.exec(event.globalPos())
                return
        item = self._clip_item_at(event.pos())
        if item is None:
            super().contextMenuEvent(event)
            return
        scene: TimelineScene = self.scene()
        if not item.isSelected():
            scene.clearSelection()
            item.setSelected(True)
        clip = item.clip_data
        effects = clip.get("effects") or []

        menu = QMenu(self)
        start = float(clip["start_time"])
        can_cut = start < scene.playhead_time < start + float(clip["duration"])
        act_cut = menu.addAction("✂  Couper à la tête de lecture\tC", lambda: scene.split_at())
        act_cut.setEnabled(can_cut)
        menu.addSeparator()

        fx_menu = menu.addMenu("✨  Effets")
        a = fx_menu.addAction("Copier les effets\tCtrl+Maj+C", lambda: self.copy_effects(clip))
        a.setEnabled(bool(effects))
        a = fx_menu.addAction("Coller les effets\tCtrl+Maj+V", lambda: self.paste_effects(clip))
        a.setEnabled(EFFECTS_CLIPBOARD.has_content())
        fx_menu.addSeparator()
        all_on = all(e.get("enabled", True) for e in effects)
        a = fx_menu.addAction(
            "Contourner tous les effets" if all_on else "Réactiver tous les effets",
            lambda: self._set_all_enabled(clip, not all_on),
        )
        a.setEnabled(bool(effects))
        a = fx_menu.addAction("Supprimer tous les effets", lambda: self._clear_effects(clip))
        a.setEnabled(bool(effects))

        if not is_adjustment_clip(clip):
            self._add_audio_menu(menu, clip)
            tr_menu = menu.addMenu("⧓  Transitions")
            for edge, title in (("start", "Au début du clip"), ("end", "À la fin du clip")):
                sub = tr_menu.addMenu(title)
                for info in TRANSITIONS:
                    sub.addAction(
                        f"{info.icon}  {info.name}",
                        lambda t=info.id, e=edge: self.transition_requested.emit(t, clip, e),
                    )

        menu.addSeparator()
        label = "Supprimer le calque" if is_adjustment_clip(clip) else "Supprimer le clip"
        menu.addAction(f"🗑  {label}\tSuppr", scene.remove_selected_clip)
        menu.exec(event.globalPos())

    def keyPressEvent(self, event):
        mods = event.modifiers()
        ctrl_shift = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        no_mods = not (
            mods
            & (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.MetaModifier
            )
        )
        if event.key() == Qt.Key.Key_T and mods == Qt.KeyboardModifier.ControlModifier:
            # Fondu enchaîné sur le point de montage le plus proche de la tête de lecture
            scene = self.scene()
            self.transition_dropped.emit("dissolve", -1, scene.playhead_time, None)
        elif event.key() == Qt.Key.Key_S and no_mods:
            scene = self.scene()
            scene.snapping = not scene.snapping
            self.snapping_toggled.emit(scene.snapping)
        elif (mods & ctrl_shift) == ctrl_shift and event.key() == Qt.Key.Key_C:
            self.copy_effects()
        elif (mods & ctrl_shift) == ctrl_shift and event.key() == Qt.Key.Key_V:
            self.paste_effects()
        elif event.key() == Qt.Key.Key_M and no_mods:
            self.audio_action_requested.emit("toggle_mute", None)
        elif event.key() == Qt.Key.Key_L and mods == Qt.KeyboardModifier.ControlModifier:
            self.audio_action_requested.emit("detach", None)
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.scene().remove_selected_clip()
        elif event.key() == Qt.Key.Key_C and not (
            mods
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
