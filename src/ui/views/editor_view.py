from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

class EditorView(QWidget):

    def __init__(self, on_back_home_callback):
        super().__init__()
        self.on_back_home_callback = on_back_home_callback
        self._init_ui()

    def _init_ui(self):
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(10, 10, 10, 10)

        #Barre de navigation
        top_bar = QHBoxLayout()
        btn_back = QPushButton("<- Projets")
        btn_back.setStyleSheet(
            "background-color: #3A1F5D; color: white; border-radius: 4px; padding:"
            " 6px 12px;"
        )
        btn_back.clicked.connect(self.on_back_home_callback)

        file_title = QLabel("Projet_sans_nom")
        file_title.setStyleSheet("color : white; font-weight: bold;")

        top_bar.addWidget(btn_back)
        top_bar.addWidget(file_title)
        top_bar.addStretch()
        main_layout.addLayout(top_bar)

        #zone ressource+lecteur+effets
        center_layout = QHBoxLayout()

        # ressource (a gauche)
        panel_left = QFrame()
        panel_left.setStyleSheet(
            "background-color: #2D1B4E; border-radius: 8px; padding: 8px;"
        )
        layout_left= QVBoxLayout(panel_left)
        layout_left.addWidget(
            QLabel("Ressources", styleSheet="color: #E0B0FF; font-weight: bold; ")
        )
        media_list = QListWidget()
        media_list.setStyleSheet(
            "background-color: #1A0C2E; color: white; border: none;"
        )
        layout_left.addWidget(media_list)
        center_layout.addWidget(panel_left, stretch=1)

        #visualisation vidéo (centre)
        panel_player =QFrame()
        panel_player.setStyleSheet(
            "background-color: #000000; border-radius: 8px;"
        )
        layout_player = QVBoxLayout(panel_player)
        player_placeholder = QLabel("Zone Prévisualisation Vidéo")
        player_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        player_placeholder.setStyleSheet("color: #888888; font-size: 16px;")
        layout_player.addWidget(player_placeholder)
        center_layout.addWidget(panel_player, stretch=3)

        #effet et propriété (droite)
        panel_right = QFrame()
        panel_right.setStyleSheet(
            "background-color: #2D1B4E; border-radius: 8px; padding: 8px;"
        )
        layout_right = QVBoxLayout(panel_right)
        layout_right.addWidget(
            QLabel(
                "Propriétés / Effets",
                styleSheet="color: #E0B0FF; font-weight: bold;",
            )
        )
        layout_right.addStretch()
        center_layout.addWidget(panel_right, stretch=1)

        main_layout.addLayout(center_layout, stretch=3)

        #timeline (zone en bas)
        panel_timeline = QFrame()
        panel_timeline.setStyleSheet(
            "background-color: #25133E; border-radius: 8px; padding: 8px;"
        )
        layout_timeline = QVBoxLayout(panel_timeline)
        layout_timeline.addWidget(
            QLabel(
                "Timeline Multipistes",
                styleSheet="color: #E0B0FF; font-weight: bold;",
            )
        )
        layout_timeline.addStretch()
        main_layout.addWidget(panel_timeline, stretch=2)

        self.setLayout(main_layout)
            