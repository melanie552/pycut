from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget, QListWidget, QListWidgetItem, QHBoxLayout
from PyQt6.QtCore import Qt
from src.data import list_recent_projects
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parents[3] / "assets" / "icons"

class HomeView(QWidget):

    def __init__(self, on_open_editor_callback):
        super().__init__()
        self.on_open_editor = on_open_editor_callback
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(40, 30, 40, 40)
        layout.setSpacing(24)

        # --- En-tête ---
        LOGO_HEIGHT = 150

        header = QHBoxLayout()
        header.setSpacing(10)

        logo = QLabel()
        pixmap = QPixmap(str(ASSETS_DIR / "logo.png"))
        logo.setPixmap(
            pixmap.scaledToHeight(LOGO_HEIGHT, Qt.TransformationMode.SmoothTransformation)
        )
        header.addWidget(logo, alignment=Qt.AlignmentFlag.AlignBottom)

        slogan = QLabel("LIFE'S A MOVIE.\nMAKE THE FINAL CUT.")
        slogan.setFont(QFont("Arial", 12, QFont.Weight.Bold))
        slogan.setStyleSheet("color: white;")
        slogan.setAlignment(Qt.AlignmentFlag.AlignLeft)
        slogan.setContentsMargins(0, 0, 0, int(LOGO_HEIGHT * 0.17))
        header.addWidget(slogan, alignment=Qt.AlignmentFlag.AlignBottom)

        header.addStretch()
        layout.addLayout(header)

        #Titre + slogan
        title = QLabel("PYCUT make your own ideas")
        title.setFont(QFont("Arial", 22, QFont.Weight.Bold))
        title.setStyleSheet("color: #FFFFFF; margin-bottom: 20px;")
        layout.addWidget(title)
        # --- Section projets ---
        section = QLabel("Mes projets")
        section.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        section.setStyleSheet("color: #E0B0FF;")
        layout.addWidget(section)

        # --- Bouton pour ajouter un projet ---
        btn_new_project = QPushButton("+ Créer un projet")
        btn_new_project.setFixedHeight(120)
        btn_new_project.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        btn_new_project.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_project.setStyleSheet("""
            QPushButton {
                background-color: #5D2A80;
                color: white;
                border-radius: 16px;
                border: 2px dashed #9B59B6;
            }
            QPushButton:hover {
                background-color: #7D3C98;
                border: 2px dashed #E0B0FF;
            }
        """)
        btn_new_project.clicked.connect(self.on_open_editor)
        layout.addWidget(btn_new_project)

        # Liste des projets récents
        recent_label = QLabel("Projets récents")
        recent_label.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        recent_label.setStyleSheet("color: #FFFFFF; margin-top: 20px;")
        layout.addWidget(recent_label)

        self.project_list = QListWidget()
        self.project_list.setStyleSheet("""
            QListWidget {
                background-color: #25133E;
                color: #FFFFFF;
                border-radius: 8px;
                padding: 8px;
            }
            QListWidget::item {
                padding: 10px;
            }
            QListWidget::item:hover {
                background-color: #3A1F5D;
            }
        """)
        self.project_list.itemDoubleClicked.connect(self._open_selected_project)
        layout.addWidget(self.project_list)

        self._load_recent_projects()

        layout.addStretch()
        self.setLayout(layout)

    def _load_recent_projects(self):
        """Remplit la liste à partir du registre SQLite."""
        self.project_list.clear()
        for project in list_recent_projects():
            item = QListWidgetItem(f"{project.name}  —  modifié le {project.updated_at[:10]}")
            item.setData(Qt.ItemDataRole.UserRole, project.file_path)
            self.project_list.addItem(item)

    def _open_selected_project(self, item: QListWidgetItem):
        file_path = item.data(Qt.ItemDataRole.UserRole)
        self.on_open_editor(file_path)