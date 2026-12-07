from PyQt6.QtCore import QMimeData, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from src.processing.effect_stack import delete_user_preset, list_presets
from src.processing.effects_catalog import effects_by_category, get_effect_info
from src.processing.transitions import TRANSITIONS, get_transition_info

EFFECT_MIME = "application/x-pycut-effect"
PRESET_MIME = "application/x-pycut-preset"
TRANSITION_MIME = "application/x-pycut-transition"

_ROLE_KIND = Qt.ItemDataRole.UserRole
_ROLE_VALUE = Qt.ItemDataRole.UserRole + 1


class EffectsPanelWidget(QFrame):
    """Bibliothèque d'effets : catégories, recherche, préréglages.

    Un double-clic applique l'effet (ou le préréglage) au clip sélectionné ;
    on peut aussi le glisser sur un clip de la timeline, sur une zone vide
    (création d'un calque d'effets) ou dans le panneau « Options d'effet ».
    """

    effect_selected = pyqtSignal(str)
    preset_selected = pyqtSignal(str)
    transition_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()
        self.refresh()

    def _init_ui(self):
        self.setStyleSheet("background-color: #2D1B4E; border-radius: 8px; padding: 8px;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        lbl_title = QLabel("Effets")
        lbl_title.setStyleSheet("color: #E0B0FF; font-weight: bold; font-size: 14px;")
        layout.addWidget(lbl_title)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Rechercher un effet…")
        self.search.setClearButtonEnabled(True)
        self.search.setStyleSheet(
            "background-color: #1A0C2E; color: white; border: 1px solid #3A1F5D;"
            " border-radius: 4px; padding: 4px 6px;"
        )
        self.search.textChanged.connect(self._apply_filter)
        layout.addWidget(self.search)

        self.tree = _EffectTree()
        self.tree.setStyleSheet("""
            QTreeWidget {
                background-color: #1A0C2E;
                color: white;
                border: 1px solid #3A1F5D;
                border-radius: 6px;
                padding: 2px;
            }
            QTreeWidget::item { padding: 4px 2px; border-radius: 3px; }
            QTreeWidget::item:hover { background-color: #3A1F5D; }
            QTreeWidget::item:selected { background-color: #5D2A80; }
        """)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.currentItemChanged.connect(self._on_current_changed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self.tree, stretch=1)

        self.lbl_description = QLabel("Glissez un effet sur un clip, ou double-cliquez pour l'appliquer au clip sélectionné.")
        self.lbl_description.setWordWrap(True)
        self.lbl_description.setStyleSheet("color: #B892D6; font-size: 11px; padding: 2px;")
        self.lbl_description.setMinimumHeight(44)
        layout.addWidget(self.lbl_description)

    def refresh(self):
        """Reconstruit l'arbre (appelé aussi après l'enregistrement d'un préréglage)."""
        self.tree.clear()

        transitions_root = QTreeWidgetItem(["⧓  Transitions"])
        transitions_root.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.tree.addTopLevelItem(transitions_root)
        for info in TRANSITIONS:
            item = QTreeWidgetItem([f"{info.icon}  {info.name}"])
            item.setData(0, _ROLE_KIND, "transition")
            item.setData(0, _ROLE_VALUE, info.id)
            item.setToolTip(0, info.description)
            transitions_root.addChild(item)

        presets_root = QTreeWidgetItem(["⭐  Préréglages"])
        presets_root.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.tree.addTopLevelItem(presets_root)
        for name, builtin in list_presets():
            item = QTreeWidgetItem([("  " if builtin else "👤 ") + name])
            item.setData(0, _ROLE_KIND, "preset")
            item.setData(0, _ROLE_VALUE, name)
            item.setToolTip(0, "Préréglage intégré" if builtin else "Préréglage personnel (clic droit pour supprimer)")
            presets_root.addChild(item)

        for category, effects in effects_by_category():
            root = QTreeWidgetItem([category])
            root.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(root)
            for effect in effects:
                item = QTreeWidgetItem([f"{effect.icon}  {effect.name}"])
                item.setData(0, _ROLE_KIND, "effect")
                item.setData(0, _ROLE_VALUE, effect.id)
                item.setToolTip(0, effect.description)
                root.addChild(item)

        self.tree.expandAll()
        self._apply_filter(self.search.text())

    def _apply_filter(self, text: str):
        needle = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            root = self.tree.topLevelItem(i)
            visible = 0
            for j in range(root.childCount()):
                child = root.child(j)
                match = not needle or needle in child.text(0).lower() or needle in (child.toolTip(0) or "").lower()
                child.setHidden(not match)
                visible += int(match)
            root.setHidden(visible == 0)
            if needle:
                root.setExpanded(True)

    def _on_current_changed(self, item: QTreeWidgetItem | None, _previous=None):
        if item is None:
            return
        kind, value = item.data(0, _ROLE_KIND), item.data(0, _ROLE_VALUE)
        if kind == "effect":
            info = get_effect_info(value)
            if info:
                params = ", ".join(p.label for p in info.params)
                where = "<br>Effet audio, il agit sur le son du clip." if info.is_audio else ""
                self.lbl_description.setText(f"<b>{info.name}</b> — {info.description}{where}<br><i>{params}</i>")
        elif kind == "transition":
            info = get_transition_info(value)
            if info:
                self.lbl_description.setText(
                    f"<b>{info.name}</b> — {info.description}<br>"
                    "<i>Glissez-la sur la coupe entre deux clips, ou sur le bord d'un clip.</i>"
                )
        elif kind == "preset":
            self.lbl_description.setText(f"<b>Préréglage « {value} »</b> — ajoute toute une pile d'effets d'un coup.")

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int = 0):
        kind, value = item.data(0, _ROLE_KIND), item.data(0, _ROLE_VALUE)
        if kind == "effect":
            self.effect_selected.emit(value)
        elif kind == "preset":
            self.preset_selected.emit(value)
        elif kind == "transition":
            self.transition_selected.emit(value)

    def _show_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None or item.data(0, _ROLE_KIND) is None:
            return
        kind, value = item.data(0, _ROLE_KIND), item.data(0, _ROLE_VALUE)
        menu = QMenu(self)
        text = "Poser au point de montage le plus proche" if kind == "transition" else "Appliquer au clip sélectionné"
        menu.addAction(text, lambda: self._on_item_double_clicked(item))
        if kind == "preset" and not dict(list_presets()).get(value, True):
            menu.addSeparator()
            menu.addAction("Supprimer ce préréglage", lambda: self._delete_preset(value))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _delete_preset(self, name: str):
        reply = QMessageBox.question(self, "Supprimer le préréglage", f"Supprimer le préréglage « {name} » ?")
        if reply == QMessageBox.StandardButton.Yes:
            delete_user_preset(name)
            self.refresh()


class _EffectTree(QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setIndentation(12)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)

    def mimeData(self, items):
        mime = QMimeData()
        if items:
            kind, value = items[0].data(0, _ROLE_KIND), items[0].data(0, _ROLE_VALUE)
            if kind == "effect":
                mime.setData(EFFECT_MIME, str(value).encode("utf-8"))
            elif kind == "preset":
                mime.setData(PRESET_MIME, str(value).encode("utf-8"))
            elif kind == "transition":
                mime.setData(TRANSITION_MIME, str(value).encode("utf-8"))
        return mime
