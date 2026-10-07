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

        # Seule la vue d'accueil existe dès le départ.
        # L'éditeur est créé à la demande (voir show_editor_screen),
        # pour pouvoir lui passer le projet à ouvrir.
        self.home_view = HomeView(on_open_editor_callback=self.show_editor_screen)
        self.editor_view = None

        self.stacked_widget.addWidget(self.home_view)  # Index 0

        self.show_home_screen()

    def show_home_screen(self):
        self.stacked_widget.setCurrentWidget(self.home_view)

        self.home_view.refresh_projects()
        if self.editor_view is not None:
            self.editor_view.cleanup()  # <- stoppe le lecteur AVANT de détruire
            self.stacked_widget.removeWidget(self.editor_view)
            self.editor_view.deleteLater()
            self.editor_view = None

    def show_editor_screen(self, file_path: str | None = None):
        self.editor_view = EditorView(
            on_back_home_callback=self.show_home_screen,
            file_path=file_path,
        )
        self.stacked_widget.addWidget(self.editor_view)
        self.stacked_widget.setCurrentWidget(self.editor_view)