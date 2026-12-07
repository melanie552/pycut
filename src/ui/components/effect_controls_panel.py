"""
Panneau « Options d'effet » : la pile d'effets du clip sélectionné.

Pour un clip qui porte du son, une carte « Son du clip » vient en tête :
volume et balance (animables), son coupé, normalisation, séparation du son
d'une vidéo.

Chaque effet est une carte repliable (activer/contourner, monter, descendre,
dupliquer, réinitialiser, supprimer). Chaque paramètre numérique a un
chronomètre : une fois activé, toute modification crée ou met à jour une
image clé à la position de la tête de lecture, et les boutons ◀ ◆ ▶ servent
à naviguer entre les images clés, à en ajouter ou à en retirer.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.processing import effect_stack as fx
from src.processing.audio_engine import CLIP_PAN, CLIP_VOLUME, clip_audio, clip_can_sound
from src.processing import transitions as trx
from src.processing.effects_catalog import ParamDef, effects_by_category, get_effect_info
from src.ui.components.effects_panel import EFFECT_MIME, PRESET_MIME

_TOOL_STYLE = """
    QToolButton {
        background-color: #3A1F5D; color: #E0B0FF; border: none;
        border-radius: 4px; padding: 3px 7px; font-weight: bold;
    }
    QToolButton:hover { background-color: #5D2A80; }
    QToolButton:checked { background-color: #9B59B6; color: white; }
    QToolButton:disabled { color: #5E4A7A; }
    QToolButton::menu-indicator { image: none; }
"""

_SMALL_BTN = """
    QToolButton {
        background: transparent; color: #B892D6; border: none;
        padding: 0px 3px; font-size: 12px;
    }
    QToolButton:hover { color: white; background-color: #3A1F5D; border-radius: 3px; }
    QToolButton:checked { color: #F1C40F; }
    QToolButton:disabled { color: #4A3666; }
"""

_INPUT_STYLE = (
    "background-color: #1A0C2E; color: white; border: 1px solid #3A1F5D;"
    " border-radius: 3px; padding: 1px 3px;"
)

_SLIDER_STYLE = """
    QSlider::groove:horizontal { height: 4px; background: #3A1F5D; border-radius: 2px; }
    QSlider::sub-page:horizontal { background: #9B59B6; border-radius: 2px; }
    QSlider::handle:horizontal {
        background: #E0B0FF; width: 10px; margin: -4px 0; border-radius: 5px;
    }
"""


def _fmt_time(seconds: float) -> str:
    m, s = divmod(max(0.0, seconds), 60)
    return f"{int(m):02d}:{s:05.2f}"


class _ParamRow(QWidget):
    """Une ligne de réglage pour un paramètre d'un effet."""

    def __init__(
        self, panel: "EffectControlsPanel", instance: dict, pdef: ParamDef, animatable: bool = True
    ):
        super().__init__()
        self.panel = panel
        self.instance = instance
        self.pdef = pdef
        self.animatable = animatable and pdef.animatable
        self._factor = 1.0 / pdef.step if pdef.step else 1.0

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 1, 0, 1)
        row.setSpacing(4)

        self.btn_watch = QToolButton()
        self.btn_watch.setText("⏱")
        self.btn_watch.setCheckable(True)
        self.btn_watch.setStyleSheet(_SMALL_BTN)
        self.btn_watch.setFixedWidth(22)
        row.addWidget(self.btn_watch)

        label = QLabel(pdef.label)
        label.setStyleSheet("color: #E0D0F0; font-size: 11px;")
        label.setFixedWidth(78)
        label.setToolTip(pdef.label)
        row.addWidget(label)

        self.slider = None
        self.spin = None
        self.check = None
        self.combo = None

        if pdef.kind in ("float", "int"):
            self.btn_watch.setToolTip(
                "Animer ce paramètre (images clés)\nClic droit : mode d'interpolation"
            )
            self.btn_watch.toggled.connect(self._on_watch_toggled)
            self.btn_watch.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.btn_watch.customContextMenuRequested.connect(self._show_interp_menu)

            self.slider = QSlider(Qt.Orientation.Horizontal)
            self.slider.setStyleSheet(_SLIDER_STYLE)
            self.slider.setMinimumWidth(40)
            self.slider.setRange(
                int(round(pdef.minimum * self._factor)), int(round(pdef.maximum * self._factor))
            )
            self.slider.valueChanged.connect(self._on_slider_changed)
            row.addWidget(self.slider, stretch=1)

            if pdef.kind == "int":
                self.spin = QSpinBox()
                self.spin.setRange(int(pdef.minimum), int(pdef.maximum))
            else:
                self.spin = QDoubleSpinBox()
                self.spin.setDecimals(pdef.decimals)
                self.spin.setRange(pdef.minimum, pdef.maximum)
                self.spin.setSingleStep(pdef.step)
            self.spin.setSuffix(pdef.suffix)
            self.spin.setKeyboardTracking(False)
            self.spin.setFixedWidth(70)
            self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            self.spin.setStyleSheet(_INPUT_STYLE)
            self.spin.valueChanged.connect(self._on_spin_changed)
            row.addWidget(self.spin)

            self.btn_prev = self._small("◀", "Image clé précédente", self._go_prev)
            self.btn_key = self._small("◆", "Ajouter / supprimer une image clé à la tête de lecture", self._toggle_key)
            self.btn_next = self._small("▶", "Image clé suivante", self._go_next)
            for b in (self.btn_prev, self.btn_key, self.btn_next):
                b.setVisible(self.animatable)
                row.addWidget(b)
        else:
            self.btn_watch.setEnabled(False)
            self.btn_watch.setText("")
            if pdef.kind == "bool":
                self.check = QCheckBox()
                self.check.toggled.connect(lambda v: self._commit(bool(v)))
                row.addWidget(self.check)
                row.addStretch()
            else:
                self.combo = QComboBox()
                self.combo.setStyleSheet(_INPUT_STYLE)
                for value, text in pdef.choices:
                    self.combo.addItem(text, value)
                self.combo.currentIndexChanged.connect(
                    lambda i: self._commit(self.combo.itemData(i))
                )
                row.addWidget(self.combo, stretch=1)

        if not animatable:  # réglage fixe (transition) : pas de chronomètre
            self.btn_watch.hide()
            label.setFixedWidth(100)

        self.refresh()

    def _small(self, text: str, tip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setStyleSheet(_SMALL_BTN)
        btn.setFixedWidth(18)
        btn.clicked.connect(slot)
        return btn

    @property
    def pid(self) -> str:
        return self.pdef.id

    def is_editing(self) -> bool:
        return bool(
            (self.slider and self.slider.isSliderDown()) or (self.spin and self.spin.hasFocus())
        )

    def refresh(self):
        """Recale l'affichage sur la valeur au temps courant."""
        t = self.panel.media_time()
        value = fx.value_at(self.instance, self.pid, t)
        animated = fx.is_animated(self.instance, self.pid)

        widgets = [w for w in (self.slider, self.spin, self.check, self.combo, self.btn_watch) if w]
        for w in widgets:
            w.blockSignals(True)
        if self.slider is not None:
            self.slider.setValue(int(round(float(value) * self._factor)))
            self.spin.setValue(value if self.pdef.kind == "float" else int(round(value)))
            self.btn_watch.setChecked(animated)
            times = fx.keyframe_times(self.instance, self.pid)
            on_key = fx.keyframe_index_at(self.instance, self.pid, t) >= 0
            eps = fx.KEYFRAME_EPSILON
            self.btn_prev.setEnabled(any(k < t - eps for k in times))
            self.btn_next.setEnabled(any(k > t + eps for k in times))
            self.btn_key.setEnabled(animated)
            self.btn_key.setStyleSheet(
                _SMALL_BTN + ("QToolButton { color: #F1C40F; }" if on_key else "")
            )
        elif self.check is not None:
            self.check.setChecked(bool(value))
        elif self.combo is not None:
            idx = self.combo.findData(value)
            self.combo.setCurrentIndex(max(0, idx))
        for w in widgets:
            w.blockSignals(False)

    def _on_slider_changed(self, raw: int):
        value = raw / self._factor
        self.spin.blockSignals(True)
        self.spin.setValue(value if self.pdef.kind == "float" else int(round(value)))
        self.spin.blockSignals(False)
        self._commit(value)

    def _on_spin_changed(self, value):
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(float(value) * self._factor)))
        self.slider.blockSignals(False)
        self._commit(value)

    def _commit(self, value):
        value = self.pdef.clamp(value)
        if fx.is_animated(self.instance, self.pid):
            fx.set_keyframe(self.instance, self.pid, self.panel.media_time(), value)
            self.refresh()
        else:
            self.instance["params"][self.pid] = value
        self.panel.notify_changed(structure=False)

    def _on_watch_toggled(self, checked: bool):
        fx.set_animated(self.instance, self.pid, checked, self.panel.media_time())
        self.refresh()
        self.panel.notify_changed(structure=False)

    def _toggle_key(self):
        t = self.panel.media_time()
        if fx.keyframe_index_at(self.instance, self.pid, t) >= 0:
            fx.remove_keyframe(self.instance, self.pid, t)
        else:
            fx.set_keyframe(self.instance, self.pid, t, fx.value_at(self.instance, self.pid, t))
        self.refresh()
        self.panel.notify_changed(structure=False)

    def _go_prev(self):
        t = self.panel.media_time()
        before = [k for k in fx.keyframe_times(self.instance, self.pid) if k < t - fx.KEYFRAME_EPSILON]
        if before:
            self.panel.seek_media_time(before[-1])

    def _go_next(self):
        t = self.panel.media_time()
        after = [k for k in fx.keyframe_times(self.instance, self.pid) if k > t + fx.KEYFRAME_EPSILON]
        if after:
            self.panel.seek_media_time(after[0])

    def _show_interp_menu(self, pos):
        menu = QMenu(self)
        current = self.instance.get("interp", {}).get(self.pid, "linear")
        for mode, text in fx.INTERPOLATIONS.items():
            act = menu.addAction(f"Interpolation {text.lower()}")
            act.setCheckable(True)
            act.setChecked(mode == current)
            act.triggered.connect(lambda _=False, m=mode: self._set_interp(m))
        menu.exec(self.btn_watch.mapToGlobal(pos))

    def _set_interp(self, mode: str):
        self.instance.setdefault("interp", {})[self.pid] = mode
        self.panel.notify_changed(structure=False)


class _ElidedLabel(QLabel):
    """Libellé qui se raccourcit avec « … » au lieu de pousser les boutons hors du panneau."""

    def __init__(self, text: str):
        super().__init__(text)
        self._full = text
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(30)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        elided = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
        if elided != self.text():
            self.setText(elided)


class _EffectCard(QFrame):
    """Carte repliable représentant une instance d'effet de la pile."""

    def __init__(self, panel: "EffectControlsPanel", instance: dict, index: int, count: int):
        super().__init__()
        self.panel = panel
        self.instance = instance
        info = get_effect_info(instance["effect_id"])
        enabled = instance.get("enabled", True)

        self.setObjectName("effectCard")
        self.setStyleSheet(
            "#effectCard { background-color: #25133E; border: 1px solid %s; border-radius: 6px; }"
            % ("#5D2A80" if enabled else "#3A2A4E")
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        layout.setSpacing(2)

        header = QHBoxLayout()
        header.setSpacing(2)
        collapsed = panel.is_collapsed(instance["uid"])
        btn_fold = self._btn("▸" if collapsed else "▾", "Replier / déplier", self._toggle_fold)
        header.addWidget(btn_fold)

        chk = QCheckBox()
        chk.setChecked(enabled)
        chk.setToolTip("Activer / contourner l'effet")
        chk.toggled.connect(self._toggle_enabled)
        header.addWidget(chk)

        name = f"{info.icon}  {info.name}" if info else f"? {instance['effect_id']}"
        lbl = _ElidedLabel(name)
        lbl.setStyleSheet(
            "color: %s; font-weight: bold;" % ("white" if enabled else "#7E6A99")
        )
        header.addWidget(lbl, stretch=1)

        if any(instance.get("keyframes", {}).values()):
            badge = QLabel("◆")
            badge.setToolTip("Cet effet est animé")
            badge.setStyleSheet("color: #F1C40F;")
            header.addWidget(badge)

        b_up = self._btn("↑", "Monter (appliqué plus tôt)", lambda: panel.move_effect(instance, -1))
        b_up.setEnabled(index > 0)
        b_down = self._btn("↓", "Descendre (appliqué plus tard)", lambda: panel.move_effect(instance, 1))
        b_down.setEnabled(index < count - 1)
        header.addWidget(b_up)
        header.addWidget(b_down)
        header.addWidget(self._btn("⧉", "Dupliquer", lambda: panel.duplicate_effect(instance)))
        header.addWidget(self._btn("⟲", "Réinitialiser les paramètres", lambda: panel.reset_effect(instance)))
        header.addWidget(self._btn("✕", "Supprimer l'effet", lambda: panel.remove_effect(instance)))
        layout.addLayout(header)

        self.rows: list[_ParamRow] = []
        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(4, 2, 0, 0)
        body_layout.setSpacing(0)
        if info:
            if info.is_audio and not info.animatable:
                note = QLabel("Réglages fixes sur tout le clip (effet à mémoire).")
                note.setStyleSheet("color: #8E7AA8; font-size: 10px;")
                body_layout.addWidget(note)
            for pdef in info.params:
                r = _ParamRow(panel, instance, pdef, animatable=info.animatable)
                self.rows.append(r)
                body_layout.addWidget(r)
        self.body.setVisible(not collapsed)
        self.body.setEnabled(enabled)
        layout.addWidget(self.body)

        self._index, self._count = index, count
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)

    def _show_menu(self, pos):
        panel, inst = self.panel, self.instance
        menu = QMenu(self)
        enabled = inst.get("enabled", True)
        menu.addAction("Contourner l'effet" if enabled else "Réactiver l'effet", lambda: self._toggle_enabled(not enabled))
        a = menu.addAction("Monter", lambda: panel.move_effect(inst, -1))
        a.setEnabled(self._index > 0)
        a = menu.addAction("Descendre", lambda: panel.move_effect(inst, 1))
        a.setEnabled(self._index < self._count - 1)
        menu.addAction("Dupliquer", lambda: panel.duplicate_effect(inst))
        menu.addAction("Copier cet effet", lambda: panel.copy_single_effect(inst))
        menu.addAction("Réinitialiser les paramètres", lambda: panel.reset_effect(inst))
        menu.addSeparator()
        menu.addAction("🗑  Supprimer l'effet", lambda: panel.remove_effect(inst))
        menu.exec(self.mapToGlobal(pos))

    def _btn(self, text: str, tip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setStyleSheet(_SMALL_BTN)
        btn.clicked.connect(slot)
        return btn

    def _toggle_fold(self):
        self.panel.toggle_collapsed(self.instance["uid"])

    def _toggle_enabled(self, checked: bool):
        self.instance["enabled"] = bool(checked)
        self.panel.notify_changed(structure=True)

    def refresh(self):
        for r in self.rows:
            if not r.is_editing():
                r.refresh()


class _AudioCard(QFrame):
    """Son du clip : volume et balance animables, son coupé, normalisation, séparation."""

    def __init__(self, panel: "EffectControlsPanel", clip: dict, can_detach: bool):
        super().__init__()
        self.panel = panel
        self.clip = clip
        self.audio = clip_audio(clip)
        detached = bool(clip.get("audio_detached"))
        muted = bool(self.audio.get("muted"))

        self.setObjectName("effectCard")
        self.setStyleSheet(
            "#effectCard { background-color: #13283A; border: 1px solid %s; border-radius: 6px; }"
            % ("#1F6E8C" if not (muted or detached) else "#34495E")
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        layout.setSpacing(2)

        header = QHBoxLayout()
        header.setSpacing(4)
        title = _ElidedLabel("♪  Son du clip")
        title.setStyleSheet("color: %s; font-weight: bold;" % ("#7FDBFF" if not muted else "#7E8C99"))
        header.addWidget(title, stretch=1)

        self.chk_mute = QCheckBox("Muet")
        self.chk_mute.setStyleSheet("color: #E0D0F0; font-size: 11px;")
        self.chk_mute.setToolTip("Couper le son de ce clip (M dans la timeline)")
        self.chk_mute.setChecked(muted)
        self.chk_mute.setEnabled(not detached)
        self.chk_mute.toggled.connect(self._toggle_mute)
        header.addWidget(self.chk_mute)
        header.addWidget(self._btn("⟲", "Volume et balance par défaut", self._reset))
        layout.addLayout(header)

        self.rows: list[_ParamRow] = []
        if detached:
            hint = QLabel("Le son de cette vidéo a été séparé sur une piste audio.")
            hint.setWordWrap(True)
            hint.setStyleSheet("color: #B892D6; font-size: 11px;")
            layout.addWidget(hint)
            actions = QHBoxLayout()
            actions.addWidget(self._action("Rattacher le son", lambda: panel.audio_action.emit("reattach", clip)))
            actions.addStretch()
            layout.addLayout(actions)
            return

        for pdef in (CLIP_VOLUME, CLIP_PAN):
            row = _ParamRow(panel, self.audio, pdef)
            self.rows.append(row)
            layout.addWidget(row)

        actions = QHBoxLayout()
        actions.setSpacing(4)
        actions.addWidget(self._action(
            "Normaliser", lambda: panel.audio_action.emit("normalize", clip),
            "Régler le volume pour que la crête du son atteigne -1 dB",
        ))
        if can_detach:
            actions.addWidget(self._action(
                "Séparer le son", lambda: panel.audio_action.emit("detach", clip),
                "Mettre le son de la vidéo sur une piste audio, comme un clip indépendant (Ctrl+L)",
            ))
        actions.addWidget(self._action(
            "Exporter…", lambda: panel.audio_action.emit("export", clip),
            "Enregistrer le son de ce clip (avec ses effets) dans un fichier",
        ))
        actions.addStretch()
        layout.addLayout(actions)

    def _btn(self, text: str, tip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setStyleSheet(_SMALL_BTN)
        btn.clicked.connect(slot)
        return btn

    def _action(self, text: str, slot, tip: str = "") -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setStyleSheet(_TOOL_STYLE)
        btn.clicked.connect(slot)
        return btn

    def _toggle_mute(self, checked: bool):
        self.audio["muted"] = bool(checked)
        self.panel.notify_changed(structure=True)

    def _reset(self):
        self.audio["params"] = {p.id: p.default for p in (CLIP_VOLUME, CLIP_PAN)}
        self.audio["keyframes"] = {}
        self.audio["interp"] = {}
        self.panel.notify_changed(structure=True)

    def refresh(self):
        for r in self.rows:
            if not r.is_editing():
                r.refresh()


class _TransitionCard(QFrame):
    """Réglages d'une transition : type, durée, lissage et paramètres propres."""

    def __init__(self, panel: "EffectControlsPanel", tr: dict):
        super().__init__()
        self.panel = panel
        self.tr = tr
        info = trx.get_transition_info(tr.get("type", ""))
        self.setObjectName("effectCard")
        self.setStyleSheet(
            "#effectCard { background-color: #25133E; border: 1px solid #ECF0F1; border-radius: 6px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(4)

        header = QHBoxLayout()
        name = f"{info.icon}  {info.name}" if info else "Transition"
        lbl = _ElidedLabel(name)
        lbl.setStyleSheet("color: white; font-weight: bold;")
        header.addWidget(lbl, stretch=1)
        btn_del = QToolButton()
        btn_del.setText("✕")
        btn_del.setToolTip("Supprimer la transition (Suppr)")
        btn_del.setStyleSheet(_SMALL_BTN)
        btn_del.clicked.connect(lambda: panel.transition_removed.emit(tr))
        header.addWidget(btn_del)
        layout.addLayout(header)

        if tr.get("clip_a") and tr.get("clip_b"):
            where = "Entre deux clips, centrée sur la coupe."
        elif tr.get("clip_b"):
            where = "Apparition depuis le noir, au début du clip."
        else:
            where = "Disparition vers le noir, à la fin du clip."
        hint = QLabel(where)
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #B892D6; font-size: 11px;")
        layout.addWidget(hint)

        self.combo_type = QComboBox()
        self.combo_type.setStyleSheet(_INPUT_STYLE)
        for t in trx.TRANSITIONS:
            self.combo_type.addItem(f"{t.icon}  {t.name}", t.id)
        self.combo_type.setCurrentIndex(max(0, self.combo_type.findData(tr.get("type"))))
        self.combo_type.currentIndexChanged.connect(self._on_type_changed)
        layout.addLayout(self._row("Type", self.combo_type))

        self.spin_duration = QDoubleSpinBox()
        self.spin_duration.setRange(trx.MIN_TRANSITION_S, trx.MAX_TRANSITION_S)
        self.spin_duration.setDecimals(2)
        self.spin_duration.setSingleStep(0.1)
        self.spin_duration.setSuffix(" s")
        self.spin_duration.setKeyboardTracking(False)
        self.spin_duration.setStyleSheet(_INPUT_STYLE)
        self.spin_duration.setValue(float(tr.get("duration", trx.DEFAULT_TRANSITION_S)))
        self.spin_duration.valueChanged.connect(self._on_duration_changed)
        layout.addLayout(self._row("Durée", self.spin_duration))

        self.combo_easing = QComboBox()
        self.combo_easing.setStyleSheet(_INPUT_STYLE)
        for key, text in trx.EASINGS.items():
            self.combo_easing.addItem(text, key)
        self.combo_easing.setCurrentIndex(max(0, self.combo_easing.findData(tr.get("easing", "linear"))))
        self.combo_easing.currentIndexChanged.connect(self._on_easing_changed)
        layout.addLayout(self._row("Progression", self.combo_easing))

        if info and info.params:
            pseudo = {"params": tr.setdefault("params", info.defaults()), "keyframes": {}, "interp": {}}
            for pdef in info.params:
                layout.addWidget(_ParamRow(panel, pseudo, pdef, animatable=False))

    def _row(self, text: str, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #E0D0F0; font-size: 11px;")
        lbl.setFixedWidth(100)
        row.addWidget(lbl)
        row.addWidget(widget, stretch=1)
        return row

    def _on_type_changed(self, index: int):
        trx.set_transition_type(self.tr, self.combo_type.itemData(index))
        self.panel.notify_changed(structure=True)

    def _on_duration_changed(self, value: float):
        self.tr["duration"] = float(value)
        self.panel.notify_changed(structure=False)

    def _on_easing_changed(self, index: int):
        self.tr["easing"] = self.combo_easing.itemData(index)
        self.panel.notify_changed(structure=False)

    def sync_display(self):
        """La durée a pu être limitée par la timeline (clips trop courts) ou étirée à la souris."""
        if not self.spin_duration.hasFocus():
            self.spin_duration.blockSignals(True)
            self.spin_duration.setValue(float(self.tr.get("duration", 0.0)))
            self.spin_duration.blockSignals(False)


class EffectControlsPanel(QFrame):
    """Inspecteur de la pile d'effets du clip sélectionné, ou d'une transition."""

    effects_changed = pyqtSignal()
    structure_changed = pyqtSignal()  # effet ajouté, supprimé, déplacé, activé...
    seek_requested = pyqtSignal(float)  # temps de timeline
    preset_saved = pyqtSignal()
    transition_changed = pyqtSignal(object)
    transition_removed = pyqtSignal(object)
    audio_action = pyqtSignal(str, object)  # (action, clip) : détacher, rattacher, normaliser...

    def __init__(self, parent=None):
        super().__init__(parent)
        self._clip: dict | None = None
        self._transition: dict | None = None
        self._transition_card: _TransitionCard | None = None
        self._timeline_time = 0.0
        self._cards: list = []
        self._can_detach = lambda clip: False  # fourni par l'éditeur (dépend des pistes)
        self._collapsed: set[str] = set()
        self.setAcceptDrops(True)
        self._init_ui()
        self._rebuild()

    def _init_ui(self):
        self.setObjectName("effectControls")
        self.setStyleSheet("#effectControls { background-color: #2D1B4E; border-radius: 8px; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        title = QLabel("Options d'effet")
        title.setStyleSheet("color: #E0B0FF; font-weight: bold; font-size: 14px;")
        layout.addWidget(title)

        self.lbl_clip = QLabel()
        self.lbl_clip.setStyleSheet("color: white; font-size: 11px;")
        self.lbl_clip.setWordWrap(True)
        layout.addWidget(self.lbl_clip)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)
        self.btn_add = QToolButton()
        self.btn_add.setText("＋ Effet")
        self.btn_add.setToolTip("Ajouter un effet au clip")
        self.btn_add.setStyleSheet(_TOOL_STYLE)
        self.btn_add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_add.setMenu(self._build_add_menu())
        toolbar.addWidget(self.btn_add)

        self.btn_presets = QToolButton()
        self.btn_presets.setText("⭐ Préréglages")
        self.btn_presets.setStyleSheet(_TOOL_STYLE)
        self.btn_presets.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.presets_menu = QMenu(self)
        self.presets_menu.aboutToShow.connect(self._fill_presets_menu)
        self.btn_presets.setMenu(self.presets_menu)
        toolbar.addWidget(self.btn_presets)
        toolbar.addStretch()

        self.btn_copy = self._tool("⎘", "Copier les effets du clip (Ctrl+Maj+C)", self.copy_effects)
        self.btn_paste = self._tool("📋", "Coller les effets (Ctrl+Maj+V)", self.paste_effects)
        self.btn_clear = self._tool("🗑", "Supprimer tous les effets du clip", self.clear_effects)
        for b in (self.btn_copy, self.btn_paste, self.btn_clear):
            toolbar.addWidget(b)
        layout.addLayout(toolbar)

        self.lbl_time = QLabel()
        self.lbl_time.setStyleSheet("color: #F1C40F; font-family: monospace; font-size: 11px;")
        layout.addWidget(self.lbl_time)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(6)
        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, stretch=1)

    def _tool(self, text: str, tip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setStyleSheet(_TOOL_STYLE)
        btn.clicked.connect(slot)
        return btn

    def _build_add_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for domain in ("video", "audio"):
            if domain == "audio":
                menu.addSeparator()
            for category, effects in effects_by_category(domain):
                sub = menu.addMenu(category)
                sub.setToolTipsVisible(True)
                for info in effects:
                    act = sub.addAction(f"{info.icon}  {info.name}")
                    act.setToolTip(info.description)
                    act.triggered.connect(lambda _=False, eid=info.id: self.add_effect(eid))
        return menu

    def set_detach_check(self, predicate):
        """`predicate(clip)` : le son de ce clip peut-il être séparé (vidéo sur piste vidéo) ?"""
        self._can_detach = predicate

    def _fill_presets_menu(self):
        self.presets_menu.clear()
        has_clip = self._clip is not None
        for name, builtin in fx.list_presets():
            act = self.presets_menu.addAction(("" if builtin else "👤 ") + name)
            act.setEnabled(has_clip)
            act.triggered.connect(lambda _=False, n=name: self.add_preset(n))
        self.presets_menu.addSeparator()
        save = self.presets_menu.addAction("Enregistrer la pile comme préréglage…")
        save.setEnabled(has_clip and bool(self._effects()))
        save.triggered.connect(self._save_preset)

    # Accès à la pile du clip

    def clip(self) -> dict | None:
        return self._clip

    def _effects(self) -> list[dict]:
        if self._clip is None:
            return []
        return self._clip.setdefault("effects", [])

    def media_time(self) -> float:
        if self._clip is None:
            return 0.0
        return fx.clip_media_time(self._clip, self._timeline_time)[0]

    def seek_media_time(self, media_time: float):
        if self._clip is None:
            return
        t = float(self._clip["start_time"]) + media_time - float(self._clip.get("in_point", 0.0))
        self.seek_requested.emit(max(0.0, t))

    def is_collapsed(self, uid: str) -> bool:
        return uid in self._collapsed

    def toggle_collapsed(self, uid: str):
        self._collapsed ^= {uid}
        self._rebuild()

    # API publique

    def set_clip(self, clip: dict | None):
        if clip is self._clip and (clip is None or self._transition is None):
            return
        self._clip = clip
        if clip is not None:
            self._transition = None
            clip["effects"] = fx.normalize_effects(clip.get("effects"))
        self._rebuild()

    def transition(self) -> dict | None:
        return self._transition

    def set_transition(self, tr: dict | None):
        if tr is self._transition:
            return
        self._transition = tr
        if tr is not None:
            self._clip = None
        self._rebuild()

    def set_playhead(self, timeline_time: float):
        if abs(timeline_time - self._timeline_time) < 1e-4:
            return
        self._timeline_time = timeline_time
        self._update_time_label()
        for card in self._cards:
            card.refresh()

    def add_effect(self, effect_id: str) -> bool:
        info = get_effect_info(effect_id)
        if self._clip is None or info is None:
            return False
        if info.is_audio and fx.is_adjustment_clip(self._clip):
            QMessageBox.information(
                self, "PyCut", "Un effet audio s'applique au son d'un clip, pas à un calque d'effets."
            )
            return False
        self._effects().append(fx.new_instance(effect_id))
        self.notify_changed(structure=True)
        return True

    def add_preset(self, name: str) -> bool:
        if self._clip is None:
            return False
        self._effects().extend(fx.preset_effects(name))
        self.notify_changed(structure=True)
        return True

    def copy_single_effect(self, instance: dict):
        fx.EFFECTS_CLIPBOARD.copy([instance])
        self._update_buttons()

    def copy_effects(self):
        if self._effects():
            fx.EFFECTS_CLIPBOARD.copy(self._effects())
            self._update_buttons()

    def paste_effects(self):
        if self._clip is not None and fx.EFFECTS_CLIPBOARD.has_content():
            self._effects().extend(fx.EFFECTS_CLIPBOARD.paste())
            self.notify_changed(structure=True)

    def clear_effects(self):
        if not self._effects():
            return
        reply = QMessageBox.question(self, "Supprimer les effets", "Supprimer tous les effets de ce clip ?")
        if reply == QMessageBox.StandardButton.Yes:
            self._effects().clear()
            self.notify_changed(structure=True)

    def refresh(self):
        """La pile a été modifiée ailleurs (timeline, menu contextuel)."""
        if self._transition is not None:
            if self._transition_card is not None:
                self._transition_card.sync_display()
            return
        self._rebuild()

    # Opérations sur une carte

    def move_effect(self, instance: dict, delta: int):
        effects = self._effects()
        i = effects.index(instance)
        j = i + delta
        if 0 <= j < len(effects):
            effects[i], effects[j] = effects[j], effects[i]
            self.notify_changed(structure=True)

    def duplicate_effect(self, instance: dict):
        effects = self._effects()
        effects.insert(effects.index(instance) + 1, fx.clone_instance(instance))
        self.notify_changed(structure=True)

    def reset_effect(self, instance: dict):
        info = get_effect_info(instance["effect_id"])
        if info:
            instance["params"] = info.defaults()
            instance["keyframes"] = {}
            instance["interp"] = {}
            self.notify_changed(structure=True)

    def remove_effect(self, instance: dict):
        self._effects().remove(instance)
        self._collapsed.discard(instance["uid"])
        self.notify_changed(structure=True)

    def notify_changed(self, structure: bool):
        if structure:
            self._rebuild()
        if self._transition is not None:
            self.transition_changed.emit(self._transition)
            if self._transition_card is not None:
                self._transition_card.sync_display()
        else:
            self.effects_changed.emit()
        if structure:
            self.structure_changed.emit()

    # Construction de l'interface

    def _update_time_label(self):
        if self._clip is None:
            self.lbl_time.setText("")
            return
        local = fx.clip_media_time(self._clip, self._timeline_time)[1]
        self.lbl_time.setText(
            f"⏱ {_fmt_time(local)} / {_fmt_time(float(self._clip.get('duration', 0.0)))} dans le clip"
        )

    def _update_buttons(self):
        has_clip = self._clip is not None
        has_fx = bool(self._effects())
        self.btn_add.setEnabled(has_clip)
        self.btn_presets.setEnabled(has_clip)
        self.btn_copy.setEnabled(has_fx)
        self.btn_clear.setEnabled(has_fx)
        self.btn_paste.setEnabled(has_clip and fx.EFFECTS_CLIPBOARD.has_content())

    def _rebuild(self):
        scroll_value = self.scroll.verticalScrollBar().value()
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        self._transition_card = None
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().hide()  # masqué tout de suite, détruit au prochain tour de boucle
                item.widget().deleteLater()

        if self._transition is not None:
            self.lbl_clip.setText("<b>Transition</b>")
            self._transition_card = _TransitionCard(self, self._transition)
            self.cards_layout.addWidget(self._transition_card)
            hint = None
        elif self._clip is None:
            self.lbl_clip.setText("<i>Aucun clip sélectionné</i>")
            hint = QLabel(
                "Sélectionnez un clip ou un calque d'effets dans la timeline pour régler ses effets."
            )
        else:
            kind = "Calque d'effets" if fx.is_adjustment_clip(self._clip) else "Clip"
            self.lbl_clip.setText(f"<b>{kind}</b> : {self._clip.get('name', '')}")
            if not fx.is_adjustment_clip(self._clip) and clip_can_sound(self._clip):
                audio_card = _AudioCard(self, self._clip, self._can_detach(self._clip))
                self._cards.append(audio_card)
                self.cards_layout.addWidget(audio_card)
            effects = self._effects()
            for i, inst in enumerate(effects):
                card = _EffectCard(self, inst, i, len(effects))
                self._cards.append(card)
                self.cards_layout.addWidget(card)
            hint = None if effects else QLabel(
                "Aucun effet.\nGlissez un effet ici, sur le clip dans la timeline, "
                "ou utilisez « ＋ Effet »."
            )
        if hint is not None:
            hint.setWordWrap(True)
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint.setStyleSheet(
                "color: #8E7AA8; border: 2px dashed #3A1F5D; border-radius: 6px; padding: 18px;"
            )
            self.cards_layout.addWidget(hint)
        self.cards_layout.addStretch()

        self._update_time_label()
        self._update_buttons()
        self.scroll.verticalScrollBar().setValue(scroll_value)

    def _save_preset(self):
        effects = self._effects()
        if not effects:
            return
        name, ok = QInputDialog.getText(self, "Enregistrer un préréglage", "Nom du préréglage :")
        name = name.strip()
        if not ok or not name:
            return
        if name in fx.BUILTIN_PRESETS:
            QMessageBox.warning(self, "PyCut", "Ce nom est réservé à un préréglage intégré.")
            return
        fx.save_user_preset(name, effects)
        self.preset_saved.emit()

    # Glisser-déposer depuis la bibliothèque

    def _accepts(self, mime) -> bool:
        return self._clip is not None and (
            mime.hasFormat(EFFECT_MIME) or mime.hasFormat(PRESET_MIME)
        )

    def dragEnterEvent(self, event):
        if self._accepts(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        mime = event.mimeData()
        if not self._accepts(mime):
            event.ignore()
            return
        if mime.hasFormat(EFFECT_MIME):
            self.add_effect(bytes(mime.data(EFFECT_MIME)).decode("utf-8"))
        else:
            self.add_preset(bytes(mime.data(PRESET_MIME)).decode("utf-8"))
        event.acceptProposedAction()
