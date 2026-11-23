from PyQt6.QtCore import QMimeData, Qt, pyqtSignal
from PyQt6.QtWidgets import QAbstractItemView, QFrame, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from src.processing.effects_catalog import AVAILABLE_EFFECTS


class EffectsPanelWidget(QFrame):
    """Panneau de droite : liste des effets disponibles."""

    effect_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()
        self._populate()

    def _init_ui(self):
        self.setStyleSheet(
            "background-color: #2D1B4E; border-radius: 8px; padding: 8px;"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        lbl_title = QLabel("Propriétés / Effets")
        lbl_title.setStyleSheet("color: #E0B0FF; font-weight: bold; font-size: 14px;")
        layout.addWidget(lbl_title)

        self.list_widget = _EffectList()
        self.list_widget.setStyleSheet("""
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
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget)

    def _populate(self):
        for effect in AVAILABLE_EFFECTS:
            item = QListWidgetItem(f" {effect.icon}  {effect.name}")
            item.setData(Qt.ItemDataRole.UserRole, effect.id)
            item.setToolTip(effect.description)
            self.list_widget.addItem(item)

    def _on_item_double_clicked(self, item: QListWidgetItem):
        effect_id = item.data(Qt.ItemDataRole.UserRole)
        if effect_id:
            self.effect_selected.emit(effect_id)

class _EffectList(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)

    def mimeData(self, items):
        mime = QMimeData()
        if items:
            effect_id = items[0].data(Qt.ItemDataRole.UserRole)
            mime.setData("application/x-pycut-effect", str(effect_id).encode("utf-8"))
        return mime