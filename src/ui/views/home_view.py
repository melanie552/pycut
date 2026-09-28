from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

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

        layout.addStretch()
        self.setLayout(layout)