from PyQt6.QtCore import QMimeData, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QDrag
from PyQt6.QtWidgets import QAbstractItemView, QListWidget

from src.playback.image_decoder import is_image
from src.playback.media_info import AUDIO_EXTENSIONS


class MediaListWidget(QListWidget):
    """Liste de médias supportant le drop depuis l'OS et le drag vers la timeline."""

    files_dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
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

    def startDrag(self, supportedActions):
        item = self.currentItem()
        if not item:
            return
        file_path = item.data(Qt.ItemDataRole.UserRole)
        if not file_path:
            return

        mime_data = QMimeData()
        mime_data.setData("application/x-pycut-media", file_path.encode("utf-8"))

        drag = QDrag(self)
        drag.setMimeData(mime_data)
        drag.exec(Qt.DropAction.CopyAction)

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
                if path.lower().endswith((".mp4", ".avi", ".mov", ".mkv", *AUDIO_EXTENSIONS)) or is_image(path):
                    file_paths.append(path)
            if file_paths:
                self.files_dropped.emit(file_paths)