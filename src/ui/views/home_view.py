from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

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
        title.setStyleSheet("color: #E0B0FF; margin-bottom: 20px;")
        layout.addWidget(title)

        #Bouton pour ajouter projet
        btn_new_project = QPushButton("+ Créer un projet")
        btn_new_project.setFixedHeight(120)
        btn_new_project.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        btn_new_project.setStyleSheet("""
                QPushButton {
                    background-color: #5D2A80;
                    color: white;
                    border-radius: 12px;
                    border: 2px dashed #9B59B6;
                }
                QPushButton:hover {
                    background-color: #7D3C98;
                }
            """)
        btn_new_project.clicked.connect(self.on_open_editor)
        layout.addWidget(btn_new_project)

        layout.addStretch()
        self.setLayout(layout)