from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget, QListWidget, QListWidgetItem
from PyQt6.QtCore import Qt

from src.data import list_recent_projects

class HomeView(QWidget):

    def __init__(self, on_open_editor_callback):
        super().__init__()
        self.on_open_editor = on_open_editor_callback
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(40, 40, 40, 40)

        #Titre + slogan
        title = QLabel("PYCUT make your own ideas")
        title.setFont(QFont("Arial", 22, QFont.Weight.Bold))
        title.setStyleSheet("color: #FFFFFF; margin-bottom: 20px;")
        layout.addWidget(title)

        #Bouton pour ajouter projet
        btn_new_project = QPushButton("+ Créer un projet")
        btn_new_project.setFixedHeight(120)
        btn_new_project.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        btn_new_project.setStyleSheet("""
                QPushButton {
                    background-color: #2D1B4E;
                    color: #FFFFFF;
                    border-radius: 12px;
                    border: 2px dashed #3A1F5D;
                }
                QPushButton:hover {
                    background-color: #3A1F5D;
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