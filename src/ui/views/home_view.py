from pathlib import Path
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.data import delete_project, list_recent_projects
from src.ui.components.project_card import ProjectCard

ASSETS_DIR = Path(__file__).resolve().parents[3] / "assets" / "icons"


class HomeView(QWidget):
    """Vue d'accueil affichant les projets récents et la création de projet."""

    def __init__(self, on_open_editor_callback):
        super().__init__()
        self.on_open_editor = on_open_editor_callback
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(40, 30, 40, 40)
        layout.setSpacing(24)

        logo_height = 150
        header = QHBoxLayout()
        header.setSpacing(10)

        logo = QLabel()
        pixmap = QPixmap(str(ASSETS_DIR / "logo.png"))
        logo.setPixmap(
            pixmap.scaledToHeight(
                logo_height, Qt.TransformationMode.SmoothTransformation
            )
        )
        header.addWidget(logo, alignment=Qt.AlignmentFlag.AlignBottom)

        slogan = QLabel("LIFE'S A MOVIE.\nMAKE THE FINAL CUT.")
        slogan.setFont(QFont("Arial", 12, QFont.Weight.Bold))
        slogan.setStyleSheet("color: white;")
        slogan.setAlignment(Qt.AlignmentFlag.AlignLeft)
        slogan.setContentsMargins(0, 0, 0, int(logo_height * 0.17))
        header.addWidget(slogan, alignment=Qt.AlignmentFlag.AlignBottom)

        header.addStretch()
        layout.addLayout(header)

        section = QLabel("Mes projets")
        section.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        section.setStyleSheet("color: #E0B0FF;")
        layout.addWidget(section)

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
        btn_new_project.clicked.connect(lambda: self.on_open_editor())
        layout.addWidget(btn_new_project)

        recent_label = QLabel("Projets récents")
        recent_label.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        recent_label.setStyleSheet("color: #FFFFFF; margin-top: 20px;")
        layout.addWidget(recent_label)

        self.thumb_size = QSize(180, 101)
        self.grid_cell_size = QSize(200, 150)

        self.project_list = QListWidget()
        self.project_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.project_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.project_list.setMovement(QListWidget.Movement.Static)
        self.project_list.setUniformItemSizes(True)
        self.project_list.setIconSize(self.thumb_size)
        self.project_list.setGridSize(self.grid_cell_size)
        self.project_list.setSpacing(12)
        self.project_list.setWordWrap(True)
        self.project_list.setStyleSheet("""
            QListWidget {
                background-color: #25133E;
                color: #FFFFFF;
                border-radius: 8px;
                padding: 12px;
                border: none;
            }
            QListWidget::item {
                border-radius: 8px;
                padding: 6px;
            }
            QListWidget::item:hover {
                background-color: #3A1F5D;
            }
            QListWidget::item:selected {
                background-color: #3A1F5D;
            }
        """)
        self.project_list.itemDoubleClicked.connect(self._open_selected_project)
        layout.addWidget(self.project_list)

        self._load_recent_projects()
        layout.addStretch()
        self.setLayout(layout)

    def refresh_projects(self):
        self._load_recent_projects()

    def _make_thumbnail_icon(self, thumbnail_path: str | None) -> QIcon:
        if thumbnail_path and Path(thumbnail_path).exists():
            pm = QPixmap(thumbnail_path)
            if not pm.isNull():
                return QIcon(
                    pm.scaled(
                        self.thumb_size,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        pm = QPixmap(self.thumb_size)
        pm.fill(Qt.GlobalColor.darkMagenta)
        return QIcon(pm)

    def _load_recent_projects(self):
        self.project_list.clear()
        for project in list_recent_projects():
            item = QListWidgetItem()
            item.setSizeHint(self.grid_cell_size)
            item.setData(Qt.ItemDataRole.UserRole, project.file_path)
            self.project_list.addItem(item)

            icon = self._make_thumbnail_icon(project.thumbnail_path)
            card = ProjectCard(project, icon.pixmap(self.thumb_size), self.thumb_size)
            card.delete_requested.connect(self._confirm_delete_project)
            self.project_list.setItemWidget(item, card)

    def _open_selected_project(self, item: QListWidgetItem):
        file_path = item.data(Qt.ItemDataRole.UserRole)
        if file_path:
            self.on_open_editor(file_path)

    def _confirm_delete_project(self, project):
        reply = QMessageBox.question(
            self,
            "Supprimer le projet",
            f"Supprimer « {project.name} » de la liste ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            delete_project(project.id, delete_files=False)
            self._load_recent_projects()