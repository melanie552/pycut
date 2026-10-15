import os
from pathlib import Path
from PyQt6.QtGui import QIcon
from PyQt6.QtCore import Qt, QUrl, pyqtSignal, QTimer, QSize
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

ICONS_DIR = Path(__file__).resolve().parents[4] / "images"

class HoldButton(QPushButton):
    held = pyqtSignal(bool)

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.timer = QTimer()
        self.timer.setInterval(100)  # Vitesse défilement
        self.timer.timeout.connect(self._on_timeout)
        self.is_held = False

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_holding = True
            self.held.emit(True)  
            self.timer.start()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.is_holding:
            self.is_holding = False
            self.timer.stop()
            self.held.emit(False)

    def _on_timeout(self):
        if self.is_holding:
            self.held.emit(True)


class PlayerWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.video_path = None

        #Initialisation Média et Audio
        self.media_player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.media_player.setAudioOutput(self.audio_output)

        self._init_ui()
        self._connect_signals()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        #Surface d'affichage
        self.video_widget = QVideoWidget()
        self.video_widget.setStyleSheet(
            "background-color: #000000; border-radius: 8px;"
        )
        self.media_player.setVideoOutput(self.video_widget)
        layout.addWidget(self.video_widget, stretch=4)

        #barre de progression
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

        #barre d'outils/controles
        controls_layout = QHBoxLayout()

        self.btn_import = QPushButton("📁 Importer Vidéo")
        self.btn_import.setStyleSheet(
            "background-color: #5D2A80; color: white; padding: 6px 12px;"
            " border-radius: 4px;"
        )

        self.btn_play = QPushButton()
        self.btn_play.setFixedSize(30,30)
        self.btn_play.setIcon(QIcon(str(ICONS_DIR / "play.png")))
        self.btn_play.setIconSize(QSize(18, 18))
        self.btn_play.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )

        self.btn_fast_forward = HoldButton()
        self.btn_fast_forward.setFixedSize(30,30)
        self.btn_fast_forward.setIcon(QIcon(str(ICONS_DIR / "avance-rapide.png")))
        self.btn_fast_forward.setIconSize(QSize(18, 18))
        self.btn_fast_forward.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )

        self.btn_rewind = HoldButton()
        self.btn_rewind.setFixedSize(30,30)
        self.btn_rewind.setIcon(QIcon(str(ICONS_DIR / "retour-rapide.png")))
        self.btn_rewind.setIconSize(QSize(18, 18))
        self.btn_rewind.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )

        self.btn_frame_forward = QPushButton()
        self.btn_frame_forward.setFixedSize(30,30)
        self.btn_frame_forward.setIcon(QIcon(str(ICONS_DIR / "avance-frame.png")))
        self.btn_frame_forward.setIconSize(QSize(18, 18))
        self.btn_frame_forward.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )  

        self.btn_frame_backward = QPushButton()
        self.btn_frame_backward.setFixedSize(30,30)
        self.btn_frame_backward.setIcon(QIcon(str(ICONS_DIR / "retour-frame.png")))
        self.btn_frame_backward.setIconSize(QSize(18, 18))
        self.btn_frame_backward.setStyleSheet(
            "background-color: #3A1F5D; border-radius: 4px; border: none;"
        )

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

    def _connect_signals(self):
        #bouton
        self.btn_import.clicked.connect(self.open_file)
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_fast_forward.held.connect(self.fast_forward_hold)
        self.btn_rewind.held.connect(self.rewind_hold)
        self.btn_frame_forward.clicked.connect(self.frame_forward)
        self.btn_frame_backward.clicked.connect(self.frame_backward)

        #signal lecteur
        self.media_player.positionChanged.connect(self._on_position_changed)
        self.media_player.durationChanged.connect(self._on_duration_changed)

        #curseur de la progression
        self.slider.sliderMoved.connect(self.set_position)

    def open_file(self):
        """Ouvre une boite de dialogue pour importer une vidéo"""
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Sélectionner une vidéo", "", "Vidéos (*.mp4 *.avi *.mov *.mkv)"
        )
        if file_name:
            self.load_video(file_name)

    def load_video(self, file_path: str):
        """Charge un fichier vidéo dans le lecteur"""
        self.video_path = file_path
        self.media_player.setSource(QUrl.fromLocalFile(file_path))
        self.btn_play.setEnabled(True)
        self.media_player.play()
        self.btn_play.setIcon(QIcon(str(ICONS_DIR / "pause.png")))
        self.btn_rewind.setEnabled(True)
        self.btn_fast_forward.setEnabled(True)
        self.btn_frame_forward.setEnabled(True)
        self.btn_frame_backward.setEnabled(True)

    def toggle_play(self):
        """Bascule entre Lecture et pause"""
        if(
            self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.media_player.pause()
            self.btn_play.setIcon(QIcon(str(ICONS_DIR / "play.png")))
        else:
            self.media_player.play()
            self.btn_play.setIcon(QIcon(str(ICONS_DIR / "pause.png")))

    def fast_forward_hold(self, active: bool):
        """Avance en x2"""
        if active:
            new_position = self.media_player.position() + 1500
            self.media_player.setPosition(min(new_position, self.media_player.duration()))

    def rewind_hold(self, active: bool):
        """Recul en x2"""
        if active:
            new_position = self.media_player.position() - 1500
            self.media_player.setPosition(max(new_position, 0))

    def frame_forward(self):
        """Avance d'une frame (1/30 secondes)"""
        new_position = self.media_player.position() + 33
        self.media_player.setPosition(min(new_position, self.media_player.duration()))

    def frame_backward(self):
        """Recul d'une frame (1/30 secondes)"""
        new_position = self.media_player.position() - 33
        self.media_player.setPosition(max(new_position, 0))

    def _on_position_changed(self, position : int):
        """Met a jour le slider et le temps ecoucler"""
        self.slider.setValue(position)
        self._update_time_label(position, self.media_player.duration())

    def _on_duration_changed(self, duration : int):
        """Définit la portée du slider lors du chragement"""
        self.slider.setRange(0, duration)
        self._update_time_label(self.media_player.position(), duration)

    def set_position(self, position: int):
        """Déplace la vidéo a la position séléctionnée sur le slider"""
        self.media_player.setPosition(position)

    def _update_time_label(self, position : int, duration: int):
        pos_sec = position // 1000
        dur_sec = duration // 1000
        pos_str = f"{pos_sec // 60:02d}:{pos_sec % 60:02d}"
        dur_str = f"{dur_sec // 60:02d}:{dur_sec % 60:02d}"
        self.lbl_time.setText(f"{pos_str} / {dur_str}")

    def stop_and_release(self):
        """À appeler avant de détruire ce widget, pour que QMediaPlayer
        arrête proprement le flux FFmpeg au lieu de laisser le pipeline
        en cours au moment du deleteLater (source de freeze)."""
        self.media_player.stop()
        self.media_player.setSource(QUrl())