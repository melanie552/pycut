from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMenu, QToolButton, QVBoxLayout, QWidget


class ProjectCard(QWidget):
    """Carte d'un projet dans la grille d'accueil."""

    delete_requested = pyqtSignal(object)

    def __init__(self, project, pixmap: QPixmap, thumb_size: QSize):
        super().__init__()
        self.project = project
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        thumb = QLabel()
        thumb.setPixmap(pixmap)
        thumb.setFixedSize(thumb_size)
        thumb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(thumb, alignment=Qt.AlignmentFlag.AlignHCenter)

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