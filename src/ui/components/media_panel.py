import os
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QLabel,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from src.playback.media_info import AUDIO_EXTENSIONS as _AUDIO_EXTENSIONS
from src.ui.components.media_list_widget import MediaListWidget

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}
AUDIO_EXTENSIONS = set(_AUDIO_EXTENSIONS)
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}

def get_media_type(path: str) -> str | None:
    """Retourne 'video', 'audio', 'image' ou None selon l'extension."""
    ext = os.path.splitext(path)[1].lower()
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    return None


def _build_file_filter() -> str:
    def patterns(exts):
        return " ".join(f"*{e}" for e in sorted(exts))

    all_exts = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | IMAGE_EXTENSIONS
    return (
        f"Tous les médias ({patterns(all_exts)});;"
        f"Vidéos ({patterns(VIDEO_EXTENSIONS)});;"
        f"Audio ({patterns(AUDIO_EXTENSIONS)});;"
        f"Images ({patterns(IMAGE_EXTENSIONS)})"
    )

class MediaPanelWidget(QFrame):
    """Panneau de gestion des ressources médias (bouton d'import + liste)."""

    MEDIA_ICONS = {"video": "🎬", "audio": "🎵", "image": "🖼️"}
    media_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.media_files: dict[str, str] = {}
        self._init_ui()

    def _init_ui(self):
        self.setStyleSheet(
            "background-color: #2D1B4E; border-radius: 8px; padding: 8px;"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        lbl_title = QLabel("Ressources")
        lbl_title.setStyleSheet("color: #E0B0FF; font-weight: bold; font-size: 14px;")
        layout.addWidget(lbl_title)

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

        self.list_widget = MediaListWidget()
        self.list_widget.files_dropped.connect(self.add_media_files)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget)

    def _on_import_button_clicked(self):
        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Importer des médias",
            "",
            _build_file_filter(),
        )
        if file_paths:
            self.add_media_files(file_paths)

    def add_media_files(self, file_paths: list[str]):
        for path in file_paths:
            media_type = get_media_type(path)
            if media_type is None:
                continue  # extension non supportée (utile pour le drag & drop)

            file_name = os.path.basename(path)
            if file_name not in self.media_files:
                self.media_files[file_name] = path
                icon = self.MEDIA_ICONS[media_type]
                item = QListWidgetItem(f" {icon}  {file_name}")
                item.setData(Qt.ItemDataRole.UserRole, path)
                self.list_widget.addItem(item)

    def get_media_paths(self) -> list[str]:
        return list(self.media_files.values())

    def _on_item_double_clicked(self, item: QListWidgetItem):
        file_path = item.data(Qt.ItemDataRole.UserRole)
        if file_path:
            self.media_selected.emit(file_path)