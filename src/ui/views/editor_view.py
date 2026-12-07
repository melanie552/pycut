import copy
from pathlib import Path
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.data import create_project, get_project_by_path, update_project
from src.data.project_file import (
    default_project_data,
    generate_thumbnail,
    load_project_file,
    project_file_path,
    save_project_file,
    thumbnail_file_path,
)
from src.playback.image_decoder import is_image
from src.ui.components.media_panel import MediaPanelWidget
from src.ui.components.player_widget import PlayerWidget
from src.ui.components.timeline_widget import TimelineWidget
from src.ui.components.effects_panel import EffectsPanelWidget
from src.ui.components.effect_controls_panel import EffectControlsPanel
from src.processing.effect_stack import is_adjustment_clip, new_instance, preset_effects, resolve_clip
from src.processing.effects_catalog import get_effect_info, is_audio_effect
from src.processing.exporter import AUDIO_FORMATS, AudioExportWorker, ExportWorker

_EXPORT_FILTERS = {
    "Vidéo MP4 (*.mp4)": ".mp4",
    "Son seul WAV (*.wav)": ".wav",
    "Son seul MP3 (*.mp3)": ".mp3",
    "Son seul FLAC (*.flac)": ".flac",
    "Son seul AAC (*.m4a)": ".m4a",
}
_AUDIO_FILTERS = ";;".join(k for k, v in _EXPORT_FILTERS.items() if v != ".mp4")

_TABS_STYLE = """
    QTabWidget::pane { border: none; }
    QTabBar::tab {
        background-color: #25133E; color: #B892D6; padding: 6px 14px;
        border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px;
        font-weight: bold;
    }
    QTabBar::tab:selected { background-color: #2D1B4E; color: #E0B0FF; }
"""

class EditorView(QWidget):
    """Vue principale d'édition regroupant ressources, lecteur et timeline."""

    def __init__(self, on_back_home_callback, file_path: str | None = None):
        super().__init__()
        self.on_back_home_callback = on_back_home_callback

        self.file_path = file_path
        self.project_id = None
        self.project_name = "Projet_sans_nom"
        self._active_timeline_clip: dict | None = None

        self._export_worker: ExportWorker | None = None
        self._export_dialog: QProgressDialog | None = None

        self._init_ui()
        self._load_existing_project()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)

        top_bar = QHBoxLayout()
        here = Path(__file__).resolve()
        image_path = next(
            (
                c / "fleche-retour.png"
                for c in (here.parents[4] / "images", here.parents[3] / "images")
                if (c / "fleche-retour.png").exists()
            ),
            here.parents[4] / "images" / "fleche-retour.png",
        )

        icon_retour = QIcon(str(image_path))
        btn_back = QPushButton(" Projets")
        btn_back.setIcon(icon_retour)
        btn_back.setIconSize(QSize(20, 20))
        btn_back.setStyleSheet(
            "background-color: #3A1F5D; color: white; border-radius: 4px; padding:"
            " 6px 12px;"
        )
        btn_back.clicked.connect(self.on_back_home_callback)

        self.file_title = QLabel(self.project_name)
        self.file_title.setStyleSheet("color: white; font-weight: bold;")

        btn_export = QPushButton("🎬 Exporter")
        btn_export.setStyleSheet(
            "background-color: #5D2A80; color: white; border-radius: 4px; padding:"
            " 6px 12px;"
        )
        btn_export.clicked.connect(self._export_video)

        btn_save = QPushButton("💾 Enregistrer")
        btn_save.setStyleSheet(
            "background-color: #5D2A80; color: white; border-radius: 4px; padding:"
            " 6px 12px;"
        )
        btn_save.clicked.connect(self._save_project)

        history_style = (
            "QPushButton { background-color: #3A1F5D; color: white; border-radius: 4px;"
            " padding: 6px 10px; font-weight: bold; }"
            " QPushButton:disabled { color: #6E5A8A; }"
        )
        self.btn_undo = QPushButton("↶ Annuler")
        self.btn_undo.setToolTip("Annuler (Ctrl+Z)")
        self.btn_undo.setStyleSheet(history_style)
        self.btn_undo.clicked.connect(self._undo)
        self.btn_redo = QPushButton("↷ Rétablir")
        self.btn_redo.setToolTip("Rétablir (Ctrl+Maj+Z ou Ctrl+Y)")
        self.btn_redo.setStyleSheet(history_style)
        self.btn_redo.clicked.connect(self._redo)

        top_bar.addWidget(btn_back)
        top_bar.addWidget(self.file_title)
        top_bar.addSpacing(16)
        top_bar.addWidget(self.btn_undo)
        top_bar.addWidget(self.btn_redo)
        top_bar.addStretch()
        top_bar.addWidget(btn_save)
        top_bar.addWidget(btn_export)
        main_layout.addLayout(top_bar)

        center_layout = QHBoxLayout()

        # Colonne de gauche : ressources et bibliothèque d'effets en onglets
        self.media_panel = MediaPanelWidget()
        self.effects_panel = EffectsPanelWidget()
        self.left_tabs = QTabWidget()
        self.left_tabs.setStyleSheet(_TABS_STYLE)
        self.left_tabs.addTab(self.media_panel, "🎞 Médias")
        self.left_tabs.addTab(self.effects_panel, "✨ Effets")
        center_layout.addWidget(self.left_tabs, stretch=1)

        self.player_widget = PlayerWidget()
        center_layout.addWidget(self.player_widget, stretch=3)

        self.media_panel.media_selected.connect(self._preview_media_file)

        # Colonne de droite : options d'effet du clip sélectionné
        self.effect_controls = EffectControlsPanel()
        self.effect_controls.setMinimumWidth(360)
        center_layout.addWidget(self.effect_controls, stretch=1)

        self.effects_panel.effect_selected.connect(self._on_effect_selected)
        self.effects_panel.preset_selected.connect(self._on_preset_selected)
        self.effects_panel.transition_selected.connect(self._on_transition_chosen)
        self.effect_controls.transition_changed.connect(self._on_transition_edited)
        self.effect_controls.transition_removed.connect(self._on_transition_removed)
        self.effect_controls.effects_changed.connect(self._on_effects_edited)
        self.effect_controls.seek_requested.connect(self._seek_timeline)
        self.effect_controls.preset_saved.connect(self.effects_panel.refresh)

        main_layout.addLayout(center_layout, stretch=3)

        self.timeline_widget = TimelineWidget()
        self.timeline_widget.media_imported_by_drop.connect(
            lambda path: self.media_panel.add_media_files([path])
        )
        self.timeline_widget.clip_selected.connect(self._on_timeline_clip_selected)
        self.timeline_widget.playhead_changed.connect(self._on_timeline_scrubbed)
        self.timeline_widget.scene.timeline_changed.connect(self._on_timeline_changed)
        self.timeline_widget.scene.timeline_changed.connect(self._push_audio_timeline)
        self.timeline_widget.effects_modified.connect(self._push_audio_timeline)
        self.effect_controls.effects_changed.connect(self._push_audio_timeline)
        self.timeline_widget.history_restored.connect(self._push_audio_timeline)
        self.timeline_widget.effects_modified.connect(self._on_effects_modified)
        self.timeline_widget.transition_selected.connect(self._on_transition_selected)
        self.timeline_widget.history_restored.connect(self._on_history_restored)
        self.timeline_widget.history.changed.connect(self._update_history_buttons)
        self.effect_controls.audio_action.connect(self.timeline_widget._on_audio_action)
        self.effect_controls.set_detach_check(
            lambda c: self.timeline_widget.is_visual_clip(c) and not c.get("audio_detached")
        )
        self.timeline_widget.export_clip_audio_requested.connect(self._export_clip_audio)
        self.effect_controls.effects_changed.connect(self.timeline_widget.history.schedule)
        self.effect_controls.structure_changed.connect(self.timeline_widget.history.schedule_now)

        # Raccourcis valables partout dans l'éditeur
        for seq, slot in (
            (QKeySequence.StandardKey.Undo, self._undo),
            (QKeySequence.StandardKey.Redo, self._redo),
            (QKeySequence("Ctrl+Y"), self._redo),
        ):
            sc = QShortcut(seq, self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)
        self._update_history_buttons()

        self.player_widget.playback_tick.connect(self._on_player_tick)
        self.player_widget.play_requested.connect(self._start_timeline_playback)

        main_layout.addWidget(self.timeline_widget, stretch=2)

    @staticmethod
    def _clip_media_offset_sec(clip: dict, timeline_time_sec: float) -> float:
        in_point = float(clip.get("in_point", 0.0))
        duration = float(clip["duration"])
        rel = max(0.0, float(timeline_time_sec) - float(clip["start_time"]))
        clamped_rel = min(rel, duration)
        return in_point + clamped_rel

    def _on_timeline_changed(self):
        """Une image étirée sur la timeline change la durée du lecteur."""
        # Clip déplacé, coupé ou étiré : les effets sous la tête de lecture peuvent changer
        shown = self.effect_controls.transition()
        if shown is not None and not any(shown is t for t in self.timeline_widget.scene.transitions):
            self.effect_controls.set_transition(None)  # transition disparue (clips séparés)
        self.effect_controls.refresh()
        self._sync_effects(self.timeline_widget.get_playhead_time())
        clip = self._active_timeline_clip
        if (
            clip
            and is_image(clip["file_path"])
            and self.player_widget.video_path == clip["file_path"]
        ):
            self.player_widget.set_duration_ms(self._clip_media_end_ms(clip))

    @staticmethod
    def _clip_media_end_ms(clip: dict) -> int:
        """Fin du clip dans le média (utile pour les images, qui n'ont pas de durée propre)."""
        return int(round((float(clip.get("in_point", 0.0)) + float(clip["duration"])) * 1000))

    def _activate_clip_at(self, clip: dict, timeline_time_sec: float, auto_play: bool):
        """Active `clip`. Si c'est une image posée sur une vidéo, la vidéo reste la source
        (horloge + son) et l'image n'est qu'un calque affiché par-dessus."""
        driver = clip
        overlay = None
        if is_image(clip["file_path"]):
            base = self.timeline_widget.get_media_clip_at(timeline_time_sec)
            if base is not None:
                driver, overlay = base, clip

        self._active_timeline_clip = driver
        self.player_widget.set_overlay_image(overlay["file_path"] if overlay else None)
        media_sec = self._clip_media_offset_sec(driver, timeline_time_sec)
        self.player_widget.load_video(
            driver["file_path"],
            seek_ms=int(round(media_sec * 1000)),
            auto_play=auto_play,
            duration_ms=self._clip_media_end_ms(driver),
            timeline_offset=self._timeline_offset(driver),
        )

    @staticmethod
    def _timeline_offset(clip: dict) -> float:
        """Temps timeline - temps média du clip (lien entre le lecteur et le son de la timeline)."""
        return float(clip["start_time"]) - float(clip.get("in_point", 0.0))

    def _play_gap(self, timeline_time: float, keep_playing: bool):
        """Pas d'image à afficher : écran noir, le son de la timeline continue si besoin."""
        self._active_timeline_clip = None
        total = self.timeline_widget.get_total_duration()
        self.player_widget.play_gap(timeline_time, keep_playing=keep_playing and timeline_time < total)

    def _push_audio_timeline(self, *_):
        """Transmet l'état de la timeline au moteur audio (copie, lue par le thread de mixage)."""
        tracks, clips, _total = self.timeline_widget.export_state()
        self.player_widget.audio_stream.set_timeline(clips, tracks, self.timeline_widget.get_transitions())

    def _sync_layers(self, clip: dict, top: dict | None, timeline_pos: float):
        """Pendant la lecture : gère calque image / changement de clip SANS relancer le son
        quand une image passe simplement par-dessus la vidéo en cours."""
        if top is None:
            return
        clip_is_image = is_image(clip["file_path"])
        base = self.timeline_widget.get_media_clip_at(timeline_pos)

        if clip_is_image:
            # Une vidéo vient d'apparaître sous l'image : elle reprend la main (son compris)
            if top["id"] != clip["id"] or base is not None:
                self._activate_clip_at(top, timeline_pos, auto_play=True)
            return

        # Le pilote actuel est une vidéo
        if top["id"] == clip["id"]:
            self.player_widget.set_overlay_image(None)
        elif is_image(top["file_path"]):
            if base is not None and base["id"] != clip["id"]:
                self._activate_clip_at(top, timeline_pos, auto_play=True)
            else:
                self.player_widget.set_overlay_image(top["file_path"])
        else:
            self._activate_clip_at(top, timeline_pos, auto_play=True)

    def _preview_media_file(self, file_path: str):
        self._active_timeline_clip = None
        self.player_widget.set_overlay_image(None)
        self.player_widget.load_video(file_path, seek_ms=0, auto_play=True)
        self.player_widget.set_effects([])

    def _on_timeline_clip_selected(self, clip_data: dict | None):
        self.effect_controls.set_clip(clip_data)
        if clip_data and not is_adjustment_clip(clip_data) and not self.timeline_widget.is_visual_clip(clip_data):
            # Clip son : on se place dessus, l'image affichée reste celle de la timeline
            start_t = float(clip_data["start_time"])
            end_t = start_t + float(clip_data["duration"])
            if not (start_t <= self.timeline_widget.get_playhead_time() < end_t):
                self._seek_timeline(start_t)
            return
        if clip_data and is_adjustment_clip(clip_data):
            # Calque d'effets : on amène la tête de lecture dessus pour voir son action
            start_t = float(clip_data["start_time"])
            end_t = start_t + float(clip_data["duration"])
            if not (start_t <= self.timeline_widget.get_playhead_time() < end_t):
                self._seek_timeline(start_t)
            return
        if clip_data and clip_data.get("file_path"):
            self._active_timeline_clip = clip_data
            start_t = float(clip_data["start_time"])
            end_t = start_t + float(clip_data["duration"])
            playhead_t = self.timeline_widget.get_playhead_time()
            if not (start_t <= playhead_t <= end_t):
                self.timeline_widget.set_playhead_from_player(start_t)
                playhead_t = start_t
            media_sec = self._clip_media_offset_sec(clip_data, playhead_t)
            self.player_widget.load_video(
                clip_data["file_path"],
                seek_ms=int(round(media_sec * 1000)),
                auto_play=False,
                duration_ms=self._clip_media_end_ms(clip_data),
                timeline_offset=self._timeline_offset(clip_data),
            )
            self._sync_effects(playhead_t)

    def _seek_timeline(self, time_sec: float):
        """Déplace la tête de lecture (navigation entre images clés, sélection d'un calque)."""
        self.timeline_widget.set_playhead_from_player(time_sec)
        self._on_timeline_scrubbed(time_sec)

    def _on_timeline_scrubbed(self, time_sec: float):
        clip = self.timeline_widget.get_clip_at(time_sec)
        if clip:
            self._activate_clip_at(
                clip, time_sec, auto_play=self.player_widget.is_playing()
            )
        else:
            self._play_gap(time_sec, keep_playing=self.player_widget.is_playing())
        self._sync_effects(time_sec)

    def _start_timeline_playback(self):
        """Démarre la lecture du montage depuis la position actuelle de la tête de lecture."""
        t = self.timeline_widget.get_playhead_time()
        clip = self.timeline_widget.get_clip_at(t)
        if clip:
            self._activate_clip_at(clip, t, auto_play=True)
            return

        self._play_gap(t, keep_playing=True)

    def _on_player_tick(self, position_ms: int, duration_ms: int):
        # Cas 1 : écran noir -> MasterClock porte directement le temps de la timeline
        if position_ms < 0:
            next_t = self.player_widget.clock.current_time()
            self.timeline_widget.set_playhead_from_player(next_t)

            clip = self.timeline_widget.get_clip_at(next_t)
            if clip:
                self._activate_clip_at(clip, next_t, auto_play=True)
            elif next_t >= self.timeline_widget.get_total_duration():
                self._play_gap(next_t, keep_playing=False)  # fin du montage
            return

        # Cas 2 : lecture d'un clip actif
        if self._active_timeline_clip is None:
            current_t = self.timeline_widget.get_playhead_time()
            clip = self.timeline_widget.get_clip_at(current_t)
            if clip and clip["file_path"] == self.player_widget.video_path:
                self._active_timeline_clip = clip
            else:
                return

        clip = self._active_timeline_clip
        pos_sec = position_ms / 1000.0
        in_point = float(clip.get("in_point", 0.0))
        duration = float(clip.get("duration", 0.0))
        clip_start = float(clip.get("start_time", 0.0))
        clip_end = clip_start + duration

        played_in_clip = max(0.0, pos_sec - in_point)
        timeline_pos = clip_start + played_in_clip

        speed = float(getattr(self.player_widget.clock, "speed", 1.0))
        end_epsilon = max(0.025, 0.025 * speed)
        reached_clip_end = timeline_pos >= clip_end - end_epsilon
        reached_media_end = duration_ms > 0 and position_ms >= duration_ms - 40

        if not reached_clip_end and not reached_media_end:
            self.timeline_widget.set_playhead_from_player(timeline_pos)
            self._sync_effects(timeline_pos)
            # Un clip d'une piste plus haute démarre/est présent : il prend le dessus
            # (une image devient un simple calque, la vidéo et son son continuent)
            top = self.timeline_widget.get_clip_at(timeline_pos)
            self._sync_layers(clip, top, timeline_pos)
            return

        self.timeline_widget.set_playhead_from_player(clip_end)

        # Le clip du dessus est fini : on revient sur un clip plus bas encore en cours
        under = self.timeline_widget.get_clip_at(clip_end + 0.001)
        if under is not None and under["id"] != clip["id"]:
            self._activate_clip_at(under, clip_end, auto_play=True)
            return

        next_clip = self.timeline_widget.get_next_clip_after(clip_end)
        if next_clip and next_clip["id"] != clip["id"]:
            if next_clip["start_time"] <= clip_end + 0.05:
                self._activate_clip_at(next_clip, next_clip["start_time"], auto_play=True)
            else:
                self._play_gap(clip_end, keep_playing=True)
        else:
            # Plus d'image, mais du son peut encore suivre (musique de fin)
            self._play_gap(clip_end, keep_playing=True)

    def _load_existing_project(self):
        if not self.file_path:
            return

        existing = get_project_by_path(self.file_path)
        if existing:
            self.project_id = existing.id
            self.project_name = existing.name
            self.file_title.setText(self.project_name)

        data = load_project_file(self.file_path)

        media_files = data.get("media_files") or []
        if media_files:
            self.media_panel.add_media_files(media_files)

        tracks = data.get("tracks") or []
        clips = data.get("clips") or []
        if tracks or clips:
            self.timeline_widget.load_state(tracks, clips, data.get("transitions") or [])
        self._push_audio_timeline()

        video_path = data.get("video_path")
        if video_path:
            self.player_widget.load_video(video_path, seek_ms=0, auto_play=False)

    def _save_project(self):
        if self.file_path is None:
            name, ok = QInputDialog.getText(
                self, "Enregistrer le projet", "Nom du projet :"
            )
            if not ok or not name.strip():
                return
            self.project_name = name.strip()
            self.file_path = project_file_path(self.project_name)
            self.file_title.setText(self.project_name)

        tracks, clips, total_duration = self.timeline_widget.export_state()

        data = default_project_data(self.project_name)
        data["video_path"] = self.player_widget.video_path
        data["media_files"] = self.media_panel.get_media_paths()
        data["tracks"] = tracks
        data["clips"] = clips
        data["transitions"] = self.timeline_widget.get_transitions()
        data["duration"] = total_duration
        save_project_file(self.file_path, data)

        thumbnail_path = None
        if self.player_widget.video_path:
            candidate = thumbnail_file_path(self.file_path)
            if generate_thumbnail(self.player_widget.video_path, candidate):
                thumbnail_path = str(candidate)

        if self.project_id is None:
            project = create_project(
                name=self.project_name,
                file_path=str(self.file_path),
                thumbnail_path=thumbnail_path,
                duration=data["duration"],
            )
            self.project_id = project.id
        else:
            update_project(
                self.project_id,
                thumbnail_path=thumbnail_path,
                duration=data["duration"],
            )

        QMessageBox.information(self, "PyCut", "Projet enregistré.")

    def _export_video(self):
        tracks, clips, total_duration = self.timeline_widget.export_state()
        if not clips or total_duration <= 0:
            QMessageBox.warning(self, "PyCut", "La timeline est vide, rien à exporter.")
            return
        if self._export_worker is not None and self._export_worker.isRunning():
            return

        default_name = f"{self.project_name}.mp4"
        path, chosen = QFileDialog.getSaveFileName(
            self,
            "Exporter le montage",
            str(Path.home() / "Videos" / default_name),
            ";;".join(_EXPORT_FILTERS),
        )
        if not path:
            return
        ext = Path(path).suffix.lower()
        if ext not in AUDIO_FORMATS and ext != ".mp4":
            ext = _EXPORT_FILTERS.get(chosen, ".mp4")
            path += ext

        transitions = self.timeline_widget.get_transitions()
        if ext in AUDIO_FORMATS:
            worker = AudioExportWorker(tracks, clips, transitions, 0.0, total_duration, path, parent=self)
        else:
            worker = ExportWorker(tracks, clips, total_duration, path, transitions=transitions, parent=self)
        self._start_export(worker, "Export en cours…")

    def _start_export(self, worker, label: str):
        # On met la lecture en pause pour libérer le CPU pendant l'export
        self.player_widget.pause_playback()

        self._export_dialog = QProgressDialog(label, "Annuler", 0, 100, self)
        self._export_dialog.setWindowTitle("Exporter")
        self._export_dialog.setMinimumDuration(0)
        self._export_dialog.setAutoClose(False)
        self._export_dialog.setAutoReset(False)

        self._export_worker = worker
        worker.progress.connect(self._export_dialog.setValue)
        worker.finished_ok.connect(self._on_export_done)
        worker.failed.connect(self._on_export_failed)
        self._export_dialog.canceled.connect(worker.cancel)
        worker.start()

    def _export_clip_audio(self, clip: dict):
        """Enregistre le son d'un clip (volume, balance et effets compris) dans un fichier."""
        if self._export_worker is not None and self._export_worker.isRunning():
            return
        name = Path(clip.get("name") or "son").stem
        path, chosen = QFileDialog.getSaveFileName(
            self, "Exporter le son du clip", str(Path.home() / "Music" / f"{name}.wav"), _AUDIO_FILTERS
        )
        if not path:
            return
        if Path(path).suffix.lower() not in AUDIO_FORMATS:
            path += _EXPORT_FILTERS.get(chosen, ".wav")
        solo = copy.deepcopy(clip)
        solo["track_index"] = 0
        solo["audio_detached"] = False
        solo.setdefault("audio", {})["muted"] = False
        worker = AudioExportWorker(
            [{"type": "audio"}], [solo], [], float(clip["start_time"]), float(clip["duration"]), path, parent=self
        )
        self._start_export(worker, "Export du son…")

    def _close_export_dialog(self):
        if self._export_dialog is not None:
            self._export_dialog.canceled.disconnect()
            self._export_dialog.close()
            self._export_dialog = None

    def _on_export_done(self, path: str):
        self._close_export_dialog()
        QMessageBox.information(self, "PyCut", f"Fichier exporté :\n{path}")

    def _on_export_failed(self, message: str):
        self._close_export_dialog()
        QMessageBox.warning(self, "PyCut", message)

    def cleanup(self):
        if self._export_worker is not None and self._export_worker.isRunning():
            self._export_worker.cancel()
            self._export_worker.wait(3000)
        self.player_widget.stop_and_release()

    def _on_effect_selected(self, effect_id: str):
        """Double-clic dans la bibliothèque : sur le clip sélectionné, sinon nouveau calque."""
        if self.effect_controls.clip() is not None:
            self.effect_controls.add_effect(effect_id)
        elif is_audio_effect(effect_id):
            QMessageBox.information(
                self, "PyCut", "Sélectionnez d'abord dans la timeline le clip dont vous voulez traiter le son."
            )
        else:
            self.timeline_widget.add_adjustment_layer(
                self.timeline_widget.get_playhead_time(),
                [new_instance(effect_id)],
                get_effect_info(effect_id).name,
            )

    def _on_preset_selected(self, name: str):
        if self.effect_controls.clip() is not None:
            self.effect_controls.add_preset(name)
        elif all(is_audio_effect(e["effect_id"]) for e in preset_effects(name)):
            QMessageBox.information(
                self, "PyCut", "Sélectionnez d'abord dans la timeline le clip dont vous voulez traiter le son."
            )
        else:
            self.timeline_widget.add_adjustment_layer(
                self.timeline_widget.get_playhead_time(), preset_effects(name), name
            )

    def _on_effects_edited(self):
        """Réglage modifié dans « Options d'effet »."""
        clip = self.effect_controls.clip()
        if clip is not None:
            item = self.timeline_widget.scene.item_for_clip(clip)
            if item is not None:
                item.update()
        self._sync_effects(self.timeline_widget.get_playhead_time())

    def _on_effects_modified(self, clip: dict):
        """Pile modifiée depuis la timeline (dépôt, coller, menu contextuel)."""
        if clip is self.effect_controls.clip():
            self.effect_controls.refresh()
        else:
            self.effect_controls.set_clip(clip)
        self._sync_effects(self.timeline_widget.get_playhead_time())

    def _undo(self):
        self.timeline_widget.undo()

    def _redo(self):
        self.timeline_widget.redo()

    def _update_history_buttons(self):
        history = self.timeline_widget.history
        self.btn_undo.setEnabled(history.can_undo())
        self.btn_redo.setEnabled(history.can_redo())

    def _on_history_restored(self):
        """Un état précédent a été restauré : tout ce qui pointait sur les anciens clips est rechargé."""
        self.effect_controls.set_transition(None)
        self.effect_controls.set_clip(None)
        self._active_timeline_clip = None
        self._on_timeline_scrubbed(self.timeline_widget.get_playhead_time())

    def _on_transition_selected(self, tr: dict | None):
        if tr is not None or self.effect_controls.transition() is not None:
            self.effect_controls.set_transition(tr)

    def _on_transition_chosen(self, type_id: str):
        """Double-clic sur une transition : point de montage le plus proche de la tête de lecture."""
        tw = self.timeline_widget
        selected = tw.get_selected_clip()
        track = int(selected["track_index"]) if selected and not is_adjustment_clip(selected) else -1
        if tw.add_transition_near(type_id, tw.get_playhead_time(), track) is None:
            QMessageBox.information(
                self,
                "PyCut",
                "Aucun bord de clip près de la tête de lecture.\n"
                "Placez-la sur une coupe, ou glissez la transition sur la timeline.",
            )

    def _on_transition_edited(self, tr: dict):
        self.timeline_widget.scene.notify_transition_edited(tr)

    def _on_transition_removed(self, tr: dict):
        self.effect_controls.set_transition(None)
        self.timeline_widget.scene.remove_transition(tr)

    def _sync_effects(self, time_sec: float):
        """Calcule ce qu'il faut afficher à `time_sec` : effets du clip, transition, calques."""
        tw = self.timeline_widget
        adjustment = tw.get_adjustment_stack(time_sec)
        driver = self._active_timeline_clip
        clip_stack = resolve_clip(driver, time_sec) if driver else []
        transition = tw.get_transition_frame(driver, time_sec) if driver else None

        overlay = None
        top = tw.get_clip_at(time_sec)
        if (
            top is not None
            and driver is not None
            and top["id"] != driver["id"]
            and is_image(top["file_path"])
        ):
            overlay = resolve_clip(top, time_sec) + adjustment
        self.player_widget.set_effects(clip_stack, overlay, adjustment, transition)
        self.effect_controls.set_playhead(time_sec)