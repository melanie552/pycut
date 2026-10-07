from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from src.ui.components.media_panel import MediaPanelWidget
from src.ui.components.player_widget import PlayerWidget


class EditorView(QWidget):

  def __init__(self, on_back_home_callback):
    super().__init__()
    self.on_back_home = on_back_home_callback
    self._init_ui()

  def _init_ui(self):
    main_layout = QVBoxLayout(self)
    main_layout.setContentsMargins(10, 10, 10, 10)

    # Barre supérieure
    top_bar = QHBoxLayout()
    btn_back = QPushButton("← Projets")
    btn_back.setStyleSheet(
        "background-color: #3A1F5D; color: white; border-radius: 4px; padding:"
        " 6px 12px;"
    )
    btn_back.clicked.connect(self.on_back_home)

    file_title = QLabel("Projet_Sans_Titre.mp4")
    file_title.setStyleSheet("color: white; font-weight: bold;")

    top_bar.addWidget(btn_back)
    top_bar.addWidget(file_title)
    top_bar.addStretch()
    main_layout.addLayout(top_bar)

    # Zone Centrale (3 colonnes)
    center_layout = QHBoxLayout()

    # Panneau Gauche : Ressources (Avec Drag&Drop + Importation)
    self.media_panel = MediaPanelWidget()
    center_layout.addWidget(self.media_panel, stretch=1)

    # Panneau Centre : Lecteur Vidéo
    self.player_widget = PlayerWidget()
    center_layout.addWidget(self.player_widget, stretch=3)

    # Connexion : Double-cliquer sur une ressource la charge dans le lecteur
    self.media_panel.media_selected.connect(self.player_widget.load_video)

    # Panneau Droit : Effets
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

    # Zone Basse : Timeline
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