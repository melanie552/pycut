from PyQt6.QtWidgets import QMainWindow, QStackedWidget
from src.ui.views.editor_view import EditorView
from src.ui.views.home_view import HomeView

class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PyCut - Logiciel de montage vidéo")
        self.resize(1100, 700)

        # Conteneur empilé QStackedWidget
        self.stacked_widget = QStackedWidget()
        self.setCentralWidget(self.stacked_widget)

        # Instanciation des vues
        self.home_view = HomeView(on_open_editor_callback=self.show_editor_screen)
        self.editor_view = EditorView(on_back_home_callback=self.show_home_screen)

        # Ajout au QStackedWidget
        self.stacked_widget.addWidget(self.home_view)  # Index 0
        self.stacked_widget.addWidget(self.editor_view)  # Index 1

        # Écran d'accueil au démarrage
        self.show_home_screen()

    def show_home_screen(self):
        self.stacked_widget.setCurrentIndex(0)

    def show_editor_screen(self):
        self.stacked_widget.setCurrentIndex(1)