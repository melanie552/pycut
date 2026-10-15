from PyQt6.QtGui import QFont, QPixmap, QIcon, QColor
from PyQt6.QtWidgets import (
    QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QWidget, QListWidget, QListWidgetItem,
    QToolButton, QMenu, QMessageBox,
)
from PyQt6.QtCore import Qt, QSize, pyqtSignal

from src.data import list_recent_projects, delete_project
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parents[3] / "assets" / "icons"


class ProjectCard(QWidget):
    """Carte d'un projet dans la grille : miniature + nom + bouton « ⋮ » (menu d'actions)."""

    delete_requested = pyqtSignal(object)  # émet le Project à supprimer

    def __init__(self, project, pixmap: QPixmap, thumb_size: QSize):
        super().__init__()
        self.project = project
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Miniature (transparente aux clics pour que le double-clic arrive à la liste)
        thumb = QLabel()
        thumb.setPixmap(pixmap)
        thumb.setFixedSize(thumb_size)
        thumb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(thumb, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Ligne du bas : nom + bouton trois points
        row = QHBoxLayout()
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(0)

        name = QLabel()
        name.setStyleSheet("color: #FFFFFF; background: transparent;")
        name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        name.setText(
            name.fontMetrics().elidedText(
                project.name, Qt.TextElideMode.ElideRight, thumb_size.width() - 30
            )
        )
        name.setToolTip(f"{project.name}\nModifié le {project.updated_at[:10]}")
        row.addWidget(name, stretch=1)

        menu_btn = QToolButton()
        menu_btn.setText("⋮")
        menu_btn.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_btn.setStyleSheet("""
            QToolButton {
                color: white;
                background: transparent;
                border: none;
                border-radius: 6px;
                padding: 0 6px;
            }
            QToolButton:hover { background-color: #5D2A80; }
            QToolButton::menu-indicator { image: none; }
        """)

        menu = QMenu(menu_btn)
        delete_action = menu.addAction("Supprimer")
        delete_action.triggered.connect(lambda: self.delete_requested.emit(self.project))
        menu_btn.setMenu(menu)
        row.addWidget(menu_btn)

        layout.addLayout(row)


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
        btn_new_project.clicked.connect(lambda: self.on_open_editor())
        layout.addWidget(btn_new_project)

        # Liste des projets récents
        recent_label = QLabel("Projets récents")
        recent_label.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        recent_label.setStyleSheet("color: #FFFFFF; margin-top: 20px;")
        layout.addWidget(recent_label)

        # Taille des vignettes (16:9) et de la cellule de grille (vignette + nom + marges)
        self.THUMB_SIZE = QSize(180, 101)
        self.GRID_CELL_SIZE = QSize(200, 150)

        self.project_list = QListWidget()
        self.project_list.setViewMode(QListWidget.ViewMode.IconMode)   # mode grille (au lieu de liste)
        self.project_list.setResizeMode(QListWidget.ResizeMode.Adjust) # recalcule le nb de colonnes au resize
        self.project_list.setMovement(QListWidget.Movement.Static)     # items non déplaçables à la souris
        self.project_list.setUniformItemSizes(True)                    # perf : toutes les cellules de même taille
        self.project_list.setIconSize(self.THUMB_SIZE)
        self.project_list.setGridSize(self.GRID_CELL_SIZE)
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

    def _load_recent_projects(self):
        """Remplit la grille à partir du registre SQLite (une carte = miniature + nom + menu ⋮)."""
        self.project_list.clear()
        for project in list_recent_projects():
            item = QListWidgetItem()
            item.setSizeHint(self.GRID_CELL_SIZE)
            item.setData(Qt.ItemDataRole.UserRole, project.file_path)
            self.project_list.addItem(item)

            icon = self._make_thumbnail_icon(project.thumbnail_path)
            card = ProjectCard(project, icon.pixmap(self.THUMB_SIZE), self.THUMB_SIZE)
            card.delete_requested.connect(self._confirm_delete_project)
            self.project_list.setItemWidget(item, card)

    def _make_thumbnail_icon(self, thumbnail_path: str | None) -> QIcon:
        """Charge la miniature du projet, ou génère un carré de couleur si absente."""
        if thumbnail_path and Path(thumbnail_path).exists():
            pixmap = QPixmap(thumbnail_path)
            if not pixmap.isNull():
                return QIcon(
                    pixmap.scaled(
                        self.THUMB_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        # Placeholder : rectangle uni aux couleurs de la palette, en attendant une vraie vignette
        placeholder = QPixmap(self.THUMB_SIZE)
        placeholder.fill(QColor("#3A1F5D"))
        return QIcon(placeholder)

    def _confirm_delete_project(self, project):
        """Demande confirmation puis supprime le projet du registre ET ses fichiers (.pycut + miniature)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.NoIcon)  # pas d'icône « ? »
        box.setWindowTitle("Supprimer le projet")
        box.setText(
            f"Supprimer « {project.name} » ?\n\n"
            "Le fichier du projet et sa miniature seront supprimés définitivement."
        )
        btn_yes = box.addButton("Oui", QMessageBox.ButtonRole.YesRole)
        btn_no = box.addButton("Non", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(btn_no)
        box.exec()
        if box.clickedButton() != btn_yes:
            return

        failed = delete_project(project.id, delete_files=True)
        if failed:
            QMessageBox.warning(
                self,
                "Suppression incomplète",
                "Ces fichiers n'ont pas pu être supprimés :\n" + "\n".join(failed),
            )
        self._load_recent_projects()

    def _open_selected_project(self, item: QListWidgetItem):
        file_path = item.data(Qt.ItemDataRole.UserRole)
        self.on_open_editor(file_path)