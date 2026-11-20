from pathlib import Path
from PyQt6.QtCore import QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from src.ui.components.hold_button import HoldButton

ICONS_DIR = Path(__file__).resolve().parents[4] / "images"


class PlayerWidget(QWidget):
    """Lecteur vidéo et audio basé sur QtMultimedia."""

    playback_tick = pyqtSignal(int, int)
    play_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.video_path: str | None = None
        self._pending_seek_ms: int | None = None
        self._pending_autoplay: bool = True

        self.media_player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.audio_output.setVolume(1.0)
        self.audio_output.setMuted(False)
        self.media_player.setAudioOutput(self.audio_output)

        self.media_player.errorOccurred.connect(
            lambda err, msg: print(f"[QMediaPlayer error] {err}: {msg}")
        )
        self.audio_output.deviceChanged.connect(
            lambda: print("[QAudioOutput] device changed:", self.audio_output.device().description())
        )

        self._init_ui()
        self._connect_signals()

        self._timeline_timer = QTimer(self)
        self._timeline_timer.setInterval(50)
        self._timeline_timer.timeout.connect(self._on_gap_timer_tick)
        self._gap_playing = False

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Conteneur noir pour garantir un écran noir net quand video_widget est masqué
        video_container = QWidget()
        video_container.setStyleSheet(
            "background-color: #000000; border-radius: 8px;"
        )
        video_layout = QVBoxLayout(video_container)
        video_layout.setContentsMargins(0, 0, 0, 0)

        self.video_widget = QVideoWidget()
        self.video_widget.setStyleSheet("background-color: #000000;")
        self.media_player.setVideoOutput(self.video_widget)
        video_layout.addWidget(self.video_widget)

        layout.addWidget(video_container, stretch=4)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.setStyleSheet("""
            QSlider::groove:horizontal {
                height: 6px;
                background: #3A1F5D;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #9B59B6;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #E0B0FF;
                width: 14px;
                margin-top: -4px;
                margin-bottom: -4px;
                border-radius: 7px;
            }
        """)
        layout.addWidget(self.slider)

        controls_layout = QHBoxLayout()

        self.btn_import = QPushButton("📁 Importer Vidéo")
        self.btn_import.setStyleSheet(
            "background-color: #5D2A80; color: white; padding: 6px 12px;"
            " border-radius: 4px;"
        )

        self.btn_play = self._make_icon_button("play.png")
        self.btn_fast_forward = self._make_hold_button("avance-rapide.png")
        self.btn_rewind = self._make_hold_button("retour-rapide.png")
        self.btn_frame_forward = self._make_icon_button("avance-frame.png")
        self.btn_frame_backward = self._make_icon_button("retour-frame.png")

        self.lbl_time = QLabel("00:00 / 00:00")
        self.lbl_time.setStyleSheet("color: #E0B0FF; font-weight: bold;")

        controls_layout.addWidget(self.btn_import)
        controls_layout.addWidget(self.btn_frame_backward)
        controls_layout.addWidget(self.btn_rewind)
        controls_layout.addWidget(self.btn_play)
        controls_layout.addWidget(self.btn_fast_forward)
        controls_layout.addWidget(self.btn_frame_forward)
        controls_layout.addWidget(self.lbl_time)
        controls_layout.addStretch()

        layout.addLayout(controls_layout)

    def _make_icon_button(self, icon_name: str) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(30, 30)
        btn.setIcon(QIcon(str(ICONS_DIR / icon_name)))
        btn.setIconSize(QSize(18, 18))
        btn.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )
        return btn

    def _make_hold_button(self, icon_name: str) -> HoldButton:
        btn = HoldButton()
        btn.setFixedSize(30, 30)
        btn.setIcon(QIcon(str(ICONS_DIR / icon_name)))
        btn.setIconSize(QSize(18, 18))
        btn.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )
        return btn

    def _connect_signals(self):
        self.btn_import.clicked.connect(self.open_file)
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_fast_forward.held.connect(self.fast_forward_hold)
        self.btn_rewind.held.connect(self.rewind_hold)
        self.btn_frame_forward.clicked.connect(self.frame_forward)
        self.btn_frame_backward.clicked.connect(self.frame_backward)

        self.media_player.positionChanged.connect(self._on_position_changed)
        self.media_player.durationChanged.connect(self._on_duration_changed)
        self.media_player.mediaStatusChanged.connect(self._on_media_status_changed)

        self.slider.sliderMoved.connect(self.set_position)

    def open_file(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Sélectionner une vidéo", "", "Vidéos (*.mp4 *.avi *.mov *.mkv)"
        )
        if file_name:
            self.load_video(file_name)

    def load_video(self, file_path: str, seek_ms: int = 0, auto_play: bool = True):
        """Charge ou réutilise la vidéo, réactive l'audio et se place à seek_ms."""
        self.stop_gap_playback()
        self.audio_output.setMuted(False)
        self.video_widget.show()

        self.btn_play.setEnabled(True)
        self.btn_rewind.setEnabled(True)
        self.btn_fast_forward.setEnabled(True)
        self.btn_frame_forward.setEnabled(True)
        self.btn_frame_backward.setEnabled(True)

        same_source = (
            self.video_path == file_path and self.media_player.source().isValid()
        )
        self._pending_autoplay = auto_play

        if same_source:
            self._pending_seek_ms = None
            target_ms = max(0, seek_ms)
            if abs(self.media_player.position() - target_ms) > 80:
                self.media_player.setPosition(target_ms)

            if auto_play:
                if (
                    self.media_player.playbackState()
                    != QMediaPlayer.PlaybackState.PlayingState
                ):
                    self.media_player.play()
                self.btn_play.setIcon(QIcon(str(ICONS_DIR / "pause.png")))
            else:
                if (
                    self.media_player.playbackState()
                    != QMediaPlayer.PlaybackState.PausedState
                ):
                    self.media_player.pause()
                self.btn_play.setIcon(QIcon(str(ICONS_DIR / "play.png")))
            return

        self.video_path = file_path
        self._pending_seek_ms = max(0, seek_ms) if seek_ms > 0 else None
        self.media_player.setSource(QUrl.fromLocalFile(file_path))
        self.btn_play.setIcon(
            QIcon(str(ICONS_DIR / ("pause.png" if auto_play else "play.png")))
        )

    def _on_media_status_changed(self, status):
        if status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            if self._pending_seek_ms is not None:
                target = self._pending_seek_ms
                self._pending_seek_ms = None
                self.media_player.setPosition(target)

            if self._pending_autoplay and not self._gap_playing:
                self.media_player.play()
                self.btn_play.setIcon(QIcon(str(ICONS_DIR / "pause.png")))
            elif not self._pending_autoplay:
                self.media_player.pause()
                self.btn_play.setIcon(QIcon(str(ICONS_DIR / "play.png")))

    def is_playing(self) -> bool:
        return (
            self.media_player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
            or self._gap_playing
        )

    def toggle_play(self):
        if self.is_playing():
            self.stop_gap_playback()
            self.media_player.pause()
            self.btn_play.setIcon(QIcon(str(ICONS_DIR / "play.png")))
        else:
            self.play_requested.emit()

    def fast_forward_hold(self, active: bool):
        if active:
            new_position = self.media_player.position() + 1500
            self.media_player.setPosition(
                min(new_position, self.media_player.duration())
            )

    def rewind_hold(self, active: bool):
        if active:
            new_position = self.media_player.position() - 1500
            self.media_player.setPosition(max(new_position, 0))

    def frame_forward(self):
        new_position = self.media_player.position() + 33
        self.media_player.setPosition(
            min(new_position, self.media_player.duration())
        )

    def frame_backward(self):
        new_position = self.media_player.position() - 33
        self.media_player.setPosition(max(new_position, 0))

    def _on_position_changed(self, position: int):
        self.slider.setValue(position)
        duration = self.media_player.duration()
        self._update_time_label(position, duration)
        self.playback_tick.emit(position, duration)

    def _on_duration_changed(self, duration: int):
        self.slider.setRange(0, duration)
        self._update_time_label(self.media_player.position(), duration)

    def set_position(self, position: int):
        self.media_player.setPosition(position)

    def _update_time_label(self, position: int, duration: int):
        pos_sec = max(0, position // 1000)
        dur_sec = max(0, duration // 1000)
        pos_str = f"{pos_sec // 60:02d}:{pos_sec % 60:02d}"
        dur_str = f"{dur_sec // 60:02d}:{dur_sec % 60:02d}"
        self.lbl_time.setText(f"{pos_str} / {dur_str}")

    def stop_and_release(self):
        self.media_player.stop()
        self.media_player.setSource(QUrl())

    def show_black_screen(self, keep_playing: bool = False):
        """Affiche un écran noir et coupe le son hors clip sans casser le pipeline."""
        self.video_widget.hide()
        self.audio_output.setMuted(True)
        self._gap_playing = keep_playing

        if keep_playing:
            # Si le lecteur tourne déjà sur la source active, on laisse l'horloge avancer
            # sans faire pause() + play() pour préserver la synchro A/V.
            if (
                self.media_player.playbackState()
                != QMediaPlayer.PlaybackState.PlayingState
            ):
                self._timeline_timer.start()
            self.btn_play.setIcon(QIcon(str(ICONS_DIR / "pause.png")))
        else:
            self._timeline_timer.stop()
            self.media_player.pause()
            self.btn_play.setIcon(QIcon(str(ICONS_DIR / "play.png")))

    def start_gap_playback(self):
        """Démarre l'avance de la tête de lecture sur une zone vide (écran noir)."""
        self._gap_playing = True
        self._timeline_timer.start()
        self.btn_play.setIcon(QIcon(str(ICONS_DIR / "pause.png")))

    def stop_gap_playback(self):
        self._gap_playing = False
        self._timeline_timer.stop()

    def _on_gap_timer_tick(self):
        if not self._gap_playing:
            self._timeline_timer.stop()
            return
        self.playback_tick.emit(-1, 0)