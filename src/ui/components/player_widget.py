import os
from PyQt6.QtCore import Qt, QUrl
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

        self.btn_play = QPushButton("▶")
        self.btn_play.setFixedHeight(40)
        self.btn_play.setStyleSheet(
            "background-color: #3A1F5D; color: white; border-radius: 4px;"
        )

        self.lbl_time = QLabel("00:00 / 00:00")
        self.lbl_time.setStyleSheet("color: #E0B0FF; font-weight: bold;")

        controls_layout.addWidget(self.btn_import)
        controls_layout.addWidget(self.btn_play)
        controls_layout.addWidget(self.lbl_time)
        controls_layout.addStretch()

        layout.addLayout(controls_layout)

    def _connect_signals(self):
        #bouton
        self.btn_import.clicked.connect(self.open_file)
        self.btn_play.clicked.connect(self.toggle_play)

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
        self.btn_play.setText("⏸")

    def toggle_play(self):
        """Bascule entre Lecture et pause"""
        if(
            self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.media_player.pause()
            self.btn_play.setText("▶")
        else:
            self.media_player.play()
            self.btn_play.setText("⏸")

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