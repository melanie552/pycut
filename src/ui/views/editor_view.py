from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtCore import QSize

from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.data.project_file import (
    default_project_data,
    generate_thumbnail,
    load_project_file,
    project_file_path,
    save_project_file,
    thumbnail_file_path,
)
from src.data import create_project, get_project_by_path, update_project
from src.ui.components.media_panel import MediaPanelWidget
from src.ui.components.player_widget import PlayerWidget


class EditorView(QWidget):

    def __init__(self, on_back_home_callback, file_path: str | None = None):
        super().__init__()
        self.on_back_home_callback = on_back_home_callback

        # État du projet en cours d'édition
        self.file_path = file_path
        self.project_id = None
        self.project_name = "Projet_sans_nom"

        self._init_ui()
        self._load_existing_project()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)

        # Barre de navigation
        top_bar = QHBoxLayout()
        ROOT_DIR = Path(__file__).resolve().parents[4]  
        image_path = ROOT_DIR / "images" / "fleche-retour.png"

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

        btn_save = QPushButton("💾 Enregistrer")
        btn_save.setStyleSheet(
            "background-color: #5D2A80; color: white; border-radius: 4px; padding:"
            " 6px 12px;"
        )
        btn_save.clicked.connect(self._save_project)

        top_bar.addWidget(btn_back)
        top_bar.addWidget(self.file_title)
        top_bar.addStretch()
        top_bar.addWidget(btn_save)
        main_layout.addLayout(top_bar)

        # Zone centrale (3 colonnes)
        center_layout = QHBoxLayout()

        # Panneau gauche : ressources (drag & drop + import)
        self.media_panel = MediaPanelWidget()
        center_layout.addWidget(self.media_panel, stretch=1)

        # Panneau centre : lecteur vidéo
        self.player_widget = PlayerWidget()
        center_layout.addWidget(self.player_widget, stretch=3)

        # Double-clic sur une ressource -> chargée dans le lecteur
        self.media_panel.media_selected.connect(self.player_widget.load_video)

        # Panneau droit : effets
        panel_right = QFrame()
        panel_right.setStyleSheet(
            "background-color: #2D1B4E; border-radius: 8px; padding: 8px;"
        )
        layout_right = QVBoxLayout(panel_right)
        layout_right.addWidget(
            QLabel("Propriétés / Effets", styleSheet="color: #E0B0FF; font-weight: bold;")
        )
        layout_right.addStretch()
        center_layout.addWidget(panel_right, stretch=1)

        main_layout.addLayout(center_layout, stretch=3)

        # Zone basse : timeline
        panel_timeline = QFrame()
        panel_timeline.setStyleSheet(
            "background-color: #25133E; border-radius: 8px; padding: 8px;"
        )
        layout_timeline = QVBoxLayout(panel_timeline)
        layout_timeline.addWidget(
            QLabel("Timeline Multipistes", styleSheet="color: #E0B0FF; font-weight: bold;")
        )
        layout_timeline.addStretch()
        main_layout.addWidget(panel_timeline, stretch=2)

    def _load_existing_project(self):
        """Si on arrive avec un file_path (double-clic sur l'accueil), on
        retrouve son id en base et on recharge le contenu du .pycut :
        vidéo en cours, médias importés."""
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

        video_path = data.get("video_path")
        if video_path:
            self.player_widget.load_video(video_path)

    def _save_project(self):
        # Premier enregistrement : on demande un nom
        if self.file_path is None:
            name, ok = QInputDialog.getText(
                self, "Enregistrer le projet", "Nom du projet :"
            )
            if not ok or not name.strip():
                return  # annulé
            self.project_name = name.strip()
            self.file_path = project_file_path(self.project_name)
            self.file_title.setText(self.project_name)

        # Écriture du contenu du montage dans le fichier .pycut
        data = default_project_data(self.project_name)
        data["video_path"] = self.player_widget.video_path
        data["media_files"] = self.media_panel.get_media_paths()
        save_project_file(self.file_path, data)

        # Vignette de couverture : 1re frame de la vidéo en cours (s'il y en a une)
        thumbnail_path = None
        if self.player_widget.video_path:
            candidate = thumbnail_file_path(self.file_path)
            if generate_thumbnail(self.player_widget.video_path, candidate):
                thumbnail_path = str(candidate)

        # Mise à jour du registre SQLite (pour l'écran d'accueil)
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

    def cleanup(self):
        """À appeler juste avant que la fenêtre principale détruise cette vue."""
        self.player_widget.stop_and_release()