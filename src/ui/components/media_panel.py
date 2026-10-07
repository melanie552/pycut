import os
from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class MediaListWidget(QListWidget):
  """QListWidget personnalisé gérant le Drag & Drop de fichiers vidéo depuis l'OS."""

  files_dropped = pyqtSignal(list)

  def __init__(self, parent=None):
    super().__init__(parent)
    self.setAcceptDrops(True)
    self.setDragEnabled(True)
    self.setSelectionMode(
        QAbstractItemView.SelectionMode.SingleSelection
    )  # Permet la sélection
    self.setIconSize(QSize(32, 32))
    self.setStyleSheet("""
            QListWidget {
                background-color: #1A0C2E;
                color: white;
                border: 2px dashed #3A1F5D;
                border-radius: 6px;
                padding: 4px;
            }
            QListWidget::item {
                padding: 8px;
                border-radius: 4px;
                background-color: #25133E;
                margin-bottom: 4px;
            }
            QListWidget::item:hover {
                background-color: #3A1F5D;
            }
            QListWidget::item:selected {
                background-color: #5D2A80;
                border: 1px solid #9B59B6;
            }
        """)

  def dragEnterEvent(self, event):
    if event.mimeData().hasUrls():
      event.acceptProposedAction()
    else:
      event.ignore()

  def dragMoveEvent(self, event):
    if event.mimeData().hasUrls():
      event.acceptProposedAction()
    else:
      event.ignore()

  def dropEvent(self, event):
    if event.mimeData().hasUrls():
      event.acceptProposedAction()
      file_paths = []
      for url in event.mimeData().urls():
        path = url.toLocalFile()
        if path.lower().endswith((".mp4", ".avi", ".mov", ".mkv")):
          file_paths.append(path)
      if file_paths:
        self.files_dropped.emit(file_paths)


class MediaPanelWidget(QFrame):
  """Panneau complet pour la zone des ressources (bouton d'import + liste Drag&Drop)."""

  media_selected = pyqtSignal(
      str
  )  # Émis quand une vidéo est double-cliquée/sélectionnée

  def __init__(self, parent=None):
    super().__init__(parent)
    self.media_files = {}  # Dict {nom_fichier: chemin_complet}
    self._init_ui()

  def _init_ui(self):
    self.setStyleSheet(
        "background-color: #2D1B4E; border-radius: 8px; padding: 8px;"
    )

    layout = QVBoxLayout(self)
    layout.setContentsMargins(6, 6, 6, 6)

    # Titre du panneau
    lbl_title = QLabel("Ressources")
    lbl_title.setStyleSheet("color: #E0B0FF; font-weight: bold; font-size: 14px;")
    layout.addWidget(lbl_title)

    # Bouton Importer
    self.btn_import = QPushButton("+ Importer Média")
    self.btn_import.setStyleSheet("""
            QPushButton {
                background-color: #5D2A80;
                color: white;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px;
            }
            QPushButton:hover {
                background-color: #7D3C98;
            }
        """)
    self.btn_import.clicked.connect(self._on_import_button_clicked)
    layout.addWidget(self.btn_import)

    # Liste réceptive au Drag & Drop
    self.list_widget = MediaListWidget()
    self.list_widget.files_dropped.connect(self.add_media_files)
    self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
    layout.addWidget(self.list_widget)

  def _on_import_button_clicked(self):
    file_paths, _ = QFileDialog.getOpenFileNames(
        self,
        "Importer des vidéos",
        "",
        "Fichiers Vidéo (*.mp4 *.avi *.mov *.mkv)",
    )
    if file_paths:
      self.add_media_files(file_paths)

  def add_media_files(self, file_paths: list[str]):
    """Ajoute les fichiers vidéo dans le panneau de ressources s'ils ne sont pas déjà présents."""
    for path in file_paths:
      file_name = os.path.basename(path)
      if file_name not in self.media_files:
        self.media_files[file_name] = path

        # Création de l'élément dans la liste UI
        item = QListWidgetItem(f" 🎬  {file_name}")
        item.setData(
            Qt.ItemDataRole.UserRole, path
        )  # Stocke le chemin d'accès absolu
        self.list_widget.addItem(item)

  def get_media_paths(self) -> list[str]:
    """Tous les chemins actuellement importés, pour la sauvegarde du projet."""
    return list(self.media_files.values())

  def _on_item_double_clicked(self, item: QListWidgetItem):
    """Envoie le chemin de la vidéo sélectionnée pour la lire dans le lecteur."""
    file_path = item.data(Qt.ItemDataRole.UserRole)
    if file_path:
      self.media_selected.emit(file_path)