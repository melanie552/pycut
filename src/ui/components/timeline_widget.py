import copy
import os
import uuid
from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from src.playback.image_decoder import is_image
from src.playback.media_info import get_media_duration, has_video
from src.ui.components.timeline_scene import TimelineScene
from src.ui.components.timeline_view import TimelineView
from src.processing import effect_stack as fx
from src.processing.effects_catalog import get_effect_info
from src.processing import transitions as trx
from src.ui.components.timeline_history import TimelineHistory
from src.ui.components.clip_item import clip_fits_track
from src.processing.audio_engine import (
    CLIP_VOLUME,
    TRACK_VOLUME,
    clip_audio,
    clip_can_sound,
    clip_peak_db,
    default_clip_audio,
    link_group,
    media_range,
    remaining_pieces,
)
from src.processing.effects_catalog import is_audio_effect

ADJUSTMENT_DEFAULT_DURATION_S = 5.0

class TimelineWidget(QFrame):
    """Composant complet de la timeline (ajout de pistes, zoom, coupe, tête de lecture)."""

    playhead_changed = pyqtSignal(float)
    clip_selected = pyqtSignal(object)
    media_imported_by_drop = pyqtSignal(str)
    effects_modified = pyqtSignal(object)  # clip dont la pile d'effets a changé
    transition_selected = pyqtSignal(object)
    history_restored = pyqtSignal()
    export_clip_audio_requested = pyqtSignal(object)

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

        self.btn_snap = QPushButton("🧲")
        self.btn_snap.setCheckable(True)
        self.btn_snap.setChecked(True)
        self.btn_snap.setToolTip("Magnétisme : aimanter les clips entre eux et sur la tête de lecture (S)")
        self.btn_snap.setStyleSheet(btn_style + "QPushButton:checked { background-color: #9B59B6; }")
        self.btn_snap.toggled.connect(self._set_snapping)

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
        toolbar.addWidget(self.btn_snap)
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
        self.scene.transition_selected.connect(self.transition_selected.emit)
        self.view.transition_dropped.connect(self._on_transition_dropped)
        self.view.transition_requested.connect(
            lambda type_id, clip, edge: self.add_transition_on_edge(type_id, clip, edge)
        )
        self.view.snapping_toggled.connect(self.btn_snap.setChecked)
        self.view.audio_action_requested.connect(self._on_audio_action)
        self.view.track_action_requested.connect(self._on_track_action)

        self.history = TimelineHistory(self.scene, self)
        self.scene.timeline_changed.connect(self.history.schedule_now)
        self.scene.effects_modified.connect(self.history.schedule_now)
        self.history.restored.connect(self._on_history_restored)
        self._scrolled_once = False

    def showEvent(self, event):
        super().showEvent(event)
        if not self._scrolled_once:
            self._scrolled_once = True
            QTimer.singleShot(0, self.scroll_to_start)

    def scroll_to_start(self):
        self.view.horizontalScrollBar().setValue(0)

    def _set_snapping(self, enabled: bool):
        self.scene.snapping = bool(enabled)

    def undo(self) -> bool:
        return self._keeping_selection(self.history.undo)

    def redo(self) -> bool:
        return self._keeping_selection(self.history.redo)

    def _keeping_selection(self, action) -> bool:
        """Annuler/rétablir recrée les éléments : on resélectionne le même clip ou la même transition."""
        key = None
        for item in self.scene.selectedItems():
            if hasattr(item, "clip_data"):
                key = ("clip", item.clip_data.get("id"))
            elif hasattr(item, "transition"):
                key = ("transition", item.transition.get("id"))
            break
        done = action()
        if done and key:
            items = self.scene.clip_items if key[0] == "clip" else self.scene.transition_items
            for item in items:
                data = item.clip_data if key[0] == "clip" else item.transition
                if data.get("id") == key[1]:
                    item.setSelected(True)
                    break
        return done

    def get_transition_frame(self, clip: dict, time_sec: float):
        """Transition en cours sur `clip` à `time_sec`, au format attendu par le lecteur."""
        act = trx.find_active(self.scene.transitions, self.scene.clips_by_id(), clip, time_sec)
        if act is None:
            return None
        other = act.other
        return trx.TransitionFrame(
            act.transition.get("type", "dissolve"),
            round(act.progress, 3),
            tuple(sorted((act.transition.get("params") or {}).items())),
            other.get("file_path") if other else None,
            round(trx.clip_source_time(other, time_sec), 3) if other else 0.0,
            tuple(fx.resolve_clip(other, time_sec)) if other else (),
            act.driver_is_a,
        )

    def _on_history_restored(self):
        self.history_restored.emit()

    def split_at_playhead(self) -> bool:
        return self.scene.split_at(self.scene.playhead_time)

    def _track_for_media(self, file_path: str, track_index: int) -> int:
        """Piste qui accepte le média, la plus proche de celle visée (créée au besoin).

        Un son seul va sur une piste audio, une image sur une piste vidéo. Une
        vidéo posée sur une piste audio n'y apporte que son son.
        """
        tracks = self.scene.tracks
        target_type = tracks[track_index].get("type", "video") if 0 <= track_index < len(tracks) else "video"
        probe_clip = {"file_path": file_path}
        if clip_fits_track(probe_clip, target_type):
            return track_index
        wanted = "video" if clip_fits_track(probe_clip, "video") else "audio"
        candidates = [i for i, t in enumerate(tracks) if t.get("type") == wanted]
        if not candidates:
            self.scene.add_track(wanted)
            tracks = self.scene.tracks
            candidates = [i for i, t in enumerate(tracks) if t.get("type") == wanted]
        return min(candidates, key=lambda i: abs(i - track_index))

    def _on_media_dropped(self, file_path: str, track_index: int, start_time: float):
        track_index = self._track_for_media(file_path, track_index)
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
            "media_duration": duration,
            "audio": default_clip_audio(),
        }
        self.scene.add_clip(clip_data)
        self.scene.notify_timeline_changed()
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

    def is_visual_clip(self, clip: dict) -> bool:
        """Clip qui s'affiche dans le lecteur : image ou vidéo posée sur une piste vidéo."""
        if fx.is_adjustment_clip(clip) or not clip.get("file_path"):
            return False
        idx = int(clip.get("track_index", 0))
        tracks = self.scene.tracks
        if 0 <= idx < len(tracks) and tracks[idx].get("type") != "video":
            return False
        return is_image(clip["file_path"]) or has_video(clip["file_path"])

    def _visual_clips(self) -> list[dict]:
        return [c for c in self._media_clips() if self.is_visual_clip(c)]

    def get_clip_at(self, time_sec: float) -> dict | None:
        candidates = [
            c for c in self._visual_clips()
            if c["start_time"] <= time_sec < c["start_time"] + c["duration"]
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda c: (c["track_index"], c["start_time"]))
        return candidates[0]

    def get_media_clip_at(self, time_sec: float) -> dict | None:
        """Clip vidéo/audio (hors images) prioritaire à `time_sec` : il pilote horloge et son."""
        candidates = []
        for c in self._visual_clips():
            if is_image(c["file_path"]):
                continue
            if c["start_time"] <= time_sec < (c["start_time"] + c["duration"]):
                candidates.append(c)
        if not candidates:
            return None
        candidates.sort(key=lambda c: (c["track_index"], c["start_time"]))
        return candidates[0]

    def get_next_clip_after(self, time_sec: float) -> dict | None:
        upcoming = [c for c in self._visual_clips() if c["start_time"] >= time_sec - 0.05]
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

    def get_transitions(self) -> list[dict]:
        return [dict(t) for t in self.scene.transitions]

    def load_state(self, tracks: list[dict], clips: list[dict], transitions: list[dict] | None = None):
        if tracks:
            self.scene.tracks = tracks
        for clip in clips:
            self.scene.add_clip(dict(clip))
        self.scene.transitions = [dict(t) for t in transitions or []]
        self.scene.sync_transition_items()
        self.scene._update_scene_rect()
        self.history.reset()
        QTimer.singleShot(0, self.scroll_to_start)

    def _media_clip_at_edge(self, track_index: int, time_sec: float, edge: str) -> dict | None:
        """Clip média de la piste dont le bord `edge` est à `time_sec` (± tolérance)."""
        for c in self._media_clips():
            if int(c["track_index"]) != track_index:
                continue
            t = float(c["start_time"]) + (float(c["duration"]) if edge == "end" else 0.0)
            if abs(t - time_sec) <= trx.EDIT_POINT_TOLERANCE:
                return c
        return None

    def add_transition_on_edge(self, type_id: str, clip: dict, edge: str) -> dict | None:
        """Pose (ou remplace) une transition sur le début ou la fin de `clip`."""
        if trx.get_transition_info(type_id) is None or fx.is_adjustment_clip(clip):
            return None
        existing = self.scene.transition_on_edge(clip["id"], edge)
        if existing is not None:
            trx.set_transition_type(existing, type_id)
            self.scene.notify_transition_edited(existing)
            for item in self.scene.transition_items:
                if item.transition is existing:
                    self.scene.clearSelection()
                    item.setSelected(True)
            return existing
        track = int(clip["track_index"])
        if edge == "end":
            a = clip
            b = self._media_clip_at_edge(track, float(clip["start_time"]) + float(clip["duration"]), "start")
        else:
            b = clip
            a = self._media_clip_at_edge(track, float(clip["start_time"]), "end")
        tr = trx.new_transition(type_id, a["id"] if a else None, b["id"] if b else None)
        self.scene.add_transition(tr)
        return tr

    def _on_transition_dropped(self, type_id: str, track_index: int, time_sec: float, target: dict | None):
        self.add_transition_near(type_id, time_sec, track_index, target)

    def add_transition_near(
        self, type_id: str, time_sec: float, track_index: int = -1, clip: dict | None = None
    ) -> dict | None:
        """Pose une transition sur le bord de clip le plus proche de `time_sec`.

        Sur un clip ciblé, on prend son bord le plus proche ; sinon on cherche
        un point de montage proche sur la piste (ou sur toutes si track_index < 0).
        """
        if clip is not None:
            candidates = [clip]
            max_dist = float("inf")
        else:
            candidates = [
                c for c in self._media_clips()
                if track_index < 0 or int(c["track_index"]) == track_index
            ]
            max_dist = max(1.0, 40.0 / self.scene.pps)
        best = None
        for c in candidates:
            start = float(c["start_time"])
            end = start + float(c["duration"])
            for edge, t in (("start", start), ("end", end)):
                d = abs(t - time_sec)
                # À distance égale, on préfère une coupe entre deux clips
                key = (d, 0 if self._media_clip_at_edge(int(c["track_index"]), t, "start" if edge == "end" else "end") else 1)
                if d <= max_dist and (best is None or key < best[0]):
                    best = (key, c, edge)
        if best is None:
            return None
        return self.add_transition_on_edge(type_id, best[1], best[2])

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
        if all(is_audio_effect(e["effect_id"]) for e in effects) and (
            target is None or fx.is_adjustment_clip(target)
        ):
            return  # un effet audio se pose sur un clip qui a du son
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

    # Audio

    def _selected_clips(self) -> list[dict]:
        return [
            i.clip_data for i in self.scene.selectedItems()
            if hasattr(i, "clip_data") and not fx.is_adjustment_clip(i.clip_data)
        ]

    def _on_audio_action(self, action: str, clip: dict | None):
        clips = [clip] if clip is not None else self._selected_clips()
        if not clips:
            return
        if action == "toggle_mute":
            self.toggle_mute(clips)
        elif action == "detach":
            for c in clips:
                self.detach_audio(c)
        elif action == "reattach":
            for c in clips:
                self.reattach_audio(c)
        elif action == "normalize":
            self.normalize_clips(clips)
        elif action == "export":
            self.export_clip_audio_requested.emit(clips[0])

    def toggle_mute(self, clips: list[dict]):
        """Coupe le son des clips (ou le rétablit si tous sont déjà muets)."""
        clips = [c for c in clips if clip_can_sound(c)]
        if not clips:
            return
        mute = not all(clip_audio(c).get("muted") for c in clips)
        for c in clips:
            clip_audio(c)["muted"] = mute
            item = self.scene.item_for_clip(c)
            if item is not None:
                item.update()
        self.scene.notify_effects_modified(clips[0])
        self.scene.notify_timeline_changed()

    def free_audio_track(self, start: float, end: float) -> int:
        """Première piste audio libre sur [start, end) (une piste est ajoutée si besoin)."""
        for i, track in enumerate(self.scene.tracks):
            if track.get("type") != "audio":
                continue
            busy = any(
                int(c.get("track_index", -1)) == i
                and float(c["start_time"]) < end
                and start < float(c["start_time"]) + float(c["duration"])
                for c in self._media_clips()
            )
            if not busy:
                return i
        self.scene.add_track("audio")
        return len(self.scene.tracks) - 1

    def detach_audio(self, clip: dict) -> dict | None:
        """Sépare le son d'une vidéo : il devient un clip indépendant sur une piste audio.

        Les effets audio du clip partent avec le son, les effets vidéo restent sur l'image.
        """
        if not self.is_visual_clip(clip) or not clip_can_sound(clip) or clip.get("audio_detached"):
            return None
        start = float(clip["start_time"])
        end = start + float(clip["duration"])
        track_index = self.free_audio_track(start, end)
        effects = clip.get("effects") or []
        audio = copy.deepcopy(clip_audio(clip))
        audio["muted"] = False
        group = clip.get("link_group") or uuid.uuid4().hex
        clip["link_group"] = group
        audio_clip = {
            "id": str(uuid.uuid4()),
            "name": clip.get("name", ""),
            "file_path": clip["file_path"],
            "track_index": track_index,
            "start_time": start,
            "duration": float(clip["duration"]),
            "in_point": float(clip.get("in_point", 0.0)),
            "out_point": float(clip.get("out_point", float(clip.get("in_point", 0.0)) + float(clip["duration"]))),
            "media_duration": clip.get("media_duration", get_media_duration(clip["file_path"])),
            "effects": [e for e in effects if is_audio_effect(e.get("effect_id", ""))],
            "audio": audio,
            "linked_to": clip["id"],
            "link_group": group,
        }
        clip["effects"] = [e for e in effects if not is_audio_effect(e.get("effect_id", ""))]
        clip["audio_detached"] = True
        self.scene.add_clip(audio_clip)
        item = self.scene.item_for_clip(clip)
        if item is not None:
            item.update()
        self.scene.select_clip(audio_clip)
        self.scene.notify_timeline_changed()
        return audio_clip

    def reattach_audio(self, clip: dict) -> bool:
        """Rend son son à une vidéo.

        Seule la portion du son séparé qui correspond à ce morceau de vidéo est
        retirée (même passage du média). Si la vidéo a été coupée, le son des
        autres morceaux reste sur sa piste audio.
        """
        if not clip.get("audio_detached"):
            return False
        group = link_group(clip)
        m0, m1 = media_range(clip)
        overlapping = []
        for c in self._media_clips():
            if c is clip or not c.get("linked_to") or link_group(c) != group:
                continue
            a0, a1 = media_range(c)
            overlap = min(a1, m1) - max(a0, m0)
            if overlap > 0:
                overlapping.append((overlap, c))
        if overlapping:
            # Réglages du son repris du morceau qui couvre le plus la vidéo
            source = max(overlapping, key=lambda o: o[0])[1]
            clip["audio"] = copy.deepcopy(clip_audio(source))
            clip["audio"]["muted"] = False
            for inst in source.get("effects") or []:
                if is_audio_effect(inst.get("effect_id", "")):
                    dup = copy.deepcopy(inst)
                    dup["uid"] = uuid.uuid4().hex
                    clip.setdefault("effects", []).append(dup)
            for _overlap, c in overlapping:
                self._cut_out_media(c, m0, m1)
        clip["audio_detached"] = False
        item = self.scene.item_for_clip(clip)
        if item is not None:
            item.update()
        self.scene.select_clip(clip)
        self.scene.notify_effects_modified(clip)
        self.scene.notify_timeline_changed()
        return True

    def _cut_out_media(self, clip: dict, m0: float, m1: float):
        """Retire d'un clip son la portion [m0, m1) de son média (il peut en rester deux morceaux)."""
        pieces = remaining_pieces(clip, m0, m1)
        if not pieces:
            self.scene.remove_clip(clip)
            return
        template = copy.deepcopy(clip)
        for i, (start, in_point, duration) in enumerate(pieces):
            target = clip if i == 0 else copy.deepcopy(template)
            target.update({
                "start_time": start,
                "in_point": in_point,
                "duration": duration,
                "out_point": round(in_point + duration, 3),
            })
            if i == 0:
                item = self.scene.item_for_clip(clip)
                if item is not None:
                    item.update_geometry(self.scene.pps, self.scene.tracks)
            else:
                target["id"] = str(uuid.uuid4())
                for inst in target.get("effects") or []:
                    inst["uid"] = uuid.uuid4().hex
                self.scene.add_clip(target)

    def normalize_clips(self, clips: list[dict], target_db: float = -1.0) -> int:
        """Règle le volume pour que la crête du son atteigne `target_db`. Renvoie le nombre de clips réglés."""
        done = 0
        for clip in clips:
            if not clip_can_sound(clip):
                continue
            peak = clip_peak_db(clip)
            if peak is None:
                continue
            audio = clip_audio(clip)
            normalize_audio_volume(audio, (target_db - peak) - float(audio["params"].get("volume", 0.0)))
            item = self.scene.item_for_clip(clip)
            if item is not None:
                item.update()
            done += 1
        if done:
            self.scene.notify_effects_modified(clips[0])
            self.scene.notify_timeline_changed()
        return done

    def _on_track_action(self, action: str, track_index: int):
        if not (0 <= track_index < len(self.scene.tracks)):
            return
        track = self.scene.tracks[track_index]
        if action in ("muted", "solo"):
            self.scene.toggle_track_flag(track_index, action)
        elif action == "volume":
            value, ok = QInputDialog.getDouble(
                self,
                "Volume de la piste",
                f"Volume de « {track.get('name', '')} » (dB) :",
                float(track.get("volume", 0.0) or 0.0),
                TRACK_VOLUME.minimum,
                TRACK_VOLUME.maximum,
                1,
            )
            if ok:
                self.scene.set_track_volume(track_index, value)
        elif action == "reset_volume":
            self.scene.set_track_volume(track_index, 0.0)
        elif action == "rename":
            name, ok = QInputDialog.getText(self, "Renommer la piste", "Nom :", text=track.get("name", ""))
            if ok and name.strip():
                track["name"] = name.strip()
                self.scene._refresh_headers()
                self.scene.notify_timeline_changed()

    def get_adjustment_stack(self, time_sec: float) -> list:
        """Effets des calques actifs à `time_sec`, prêts à être rendus."""
        return fx.adjustment_stack([i.clip_data for i in self.scene.clip_items], time_sec)


def normalize_audio_volume(audio: dict, delta_db: float):
    """Décale le volume du clip (valeur fixe et images clés) de `delta_db`."""
    audio["params"]["volume"] = CLIP_VOLUME.clamp(float(audio["params"].get("volume", 0.0)) + delta_db)
    for key in audio.get("keyframes", {}).get("volume", []):
        key[1] = CLIP_VOLUME.clamp(float(key[1]) + delta_db)
