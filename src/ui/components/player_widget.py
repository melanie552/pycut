from pathlib import Path
from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QImage, QPainter
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
    QComboBox
)
import os
import time

import cv2
import numpy as np

from src.processing.effect_stack import render as render_effects
from src.processing.frame_source import FrameSource, fit_frame
from src.processing.transitions import TransitionFrame, blend
from src.playback.audio_mixer_stream import AudioMixerStream
from src.playback.image_decoder import ImageDecoder, is_image, load_qimage
from src.playback.master_clock import MasterClock
from src.playback.media_info import probe
from src.ui.components.audio_meter import AudioLevelMeter, MonitorVolume
from src.playback.video_decoder import VideoDecoder
from src.ui.components.hold_button import HoldButton

_HERE = Path(__file__).resolve()


def _find_icons_dir() -> Path:
    for cand in (
        _HERE.parents[4] / "images",
        _HERE.parents[3] / "images",
        _HERE.parents[3] / "assets" / "icons",
    ):
        if cand.is_dir():
            return cand
    return _HERE.parents[4] / "images"


ICONS_DIR = _find_icons_dir()
_FALLBACK_GLYPHS = {
    "play.png": "▶",
    "pause.png": "⏸",
    "avance-rapide.png": "⏩",
    "retour-rapide.png": "⏪",
    "avance-frame.png": "⏭",
    "retour-frame.png": "⏮",
}


class VideoSurface(QWidget):
    """Affiche directement la QImage décodée (sans QPixmap ni copie de mise à l'échelle)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image: QImage | None = None
        self._overlay: QImage | None = None  # image affichée PAR-DESSUS la vidéo
        self._smooth = True
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def set_overlay(self, image: QImage | None):
        self._overlay = image
        self.update()

    def set_image(self, image: QImage | None, smooth: bool = False):
        self._image = image
        self._smooth = smooth
        self.update()

    def has_image(self) -> bool:
        return self._image is not None

    def paintEvent(self, event):
        image = self._overlay if self._overlay is not None else self._image
        smooth = True if self._overlay is not None else self._smooth
        if image is None or image.isNull():
            return
        iw, ih = image.width(), image.height()
        ww, wh = self.width(), self.height()
        if iw <= 0 or ih <= 0 or ww <= 0 or wh <= 0:
            return
        scale = min(ww / iw, wh / ih)
        w, h = int(iw * scale), int(ih * scale)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)
        painter.drawImage(
            self.rect().adjusted((ww - w) // 2, (wh - h) // 2, -(ww - w + 1) // 2, -(wh - h + 1) // 2),
            image,
        )
        painter.end()


class PlayerWidget(QWidget):
    """Lecteur contrôlé par horloge maître (MasterClock + décodeur vidéo/image + AudioMixerStream)."""

    # Émet (position_ms, duration_ms) ou (-1, 0) lors d'un tick d'horloge maître
    playback_tick = pyqtSignal(int, int)
    play_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.video_path: str | None = None
        self._duration_ms: int = 0
        self._in_black_screen: bool = False
        self._scrubbing_slider: bool = False
        self._overlay_path: str | None = None
        self._audio_only = False  # aperçu d'un fichier son (pas d'image)

        self.clock = MasterClock()
        self.video_decoder = VideoDecoder(parent=self)
        self.image_decoder = ImageDecoder(parent=self)
        self.decoder = self.video_decoder  # décodeur actif (vidéo ou image)
        self.audio_stream = AudioMixerStream(self)
        self.clock.attach_audio(self.audio_stream)
        self._last_slider_ms = -1
        self._last_label_sec = -1

        self._tick_timer = QTimer(self)
        self._tick_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._tick_timer.setInterval(8)  # sondage léger : n'affiche que les nouvelles frames
        self._tick_timer.timeout.connect(self._on_tick)
        
        self._effects: list = []  # pile résolue appliquée à l'image principale
        self._overlay_effects: list = []  # pile résolue appliquée au calque image
        self._post_effects: list = []  # calques d'effets, appliqués après la transition
        self._transition: TransitionFrame | None = None
        self._frame_source = FrameSource()  # lit l'autre clip d'une transition
        self._fx_bypass = False
        self._raw_image: QImage | None = None  # dernière image décodée, avant effets
        self._raw_smooth = False
        self._overlay_raw: QImage | None = None
        self._fx_dirty = False
        self._last_fx_render = 0.0
        self._overlay_dirty = False
        self._last_overlay_render = 0.0

        self._init_ui()
        self._connect_signals()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Conteneur noir pour garantir un écran noir net sans résidu de frame
        self.video_container = QWidget()
        self.video_container.setStyleSheet(
            "background-color: #000000; border-radius: 8px;"
        )
        video_layout = QVBoxLayout(self.video_container)
        video_layout.setContentsMargins(0, 0, 0, 0)

        self.video_surface = VideoSurface()
        video_layout.addWidget(self.video_surface)

        layout.addWidget(self.video_container, stretch=4)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.setStyleSheet("""
            QSlider::groove:horizontal {
                height: 6px;
                background: #3A1F5D;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #9B59B6;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #E0B0FF;
                width: 14px;
                margin-top: -4px;
                margin-bottom: -4px;
                border-radius: 7px;
            }
        """)
        layout.addWidget(self.slider)

        controls_layout = QHBoxLayout()

        self.btn_import = QPushButton("📁 Importer Média")
        self.btn_import.setStyleSheet(
            "background-color: #5D2A80; color: white; padding: 6px 12px;"
            " border-radius: 4px;"
        )

        self.btn_play = self._make_icon_button("play.png")
        self.btn_fast_forward = self._make_hold_button("avance-rapide.png")
        self.btn_rewind = self._make_hold_button("retour-rapide.png")
        self.btn_frame_forward = self._make_icon_button("avance-frame.png")
        self.btn_frame_backward = self._make_icon_button("retour-frame.png")

        self.lbl_time = QLabel("00:00 / 00:00")
        self.lbl_time.setStyleSheet("color: #E0B0FF; font-weight: bold;")

        self.combo_speed = QComboBox()
        self._speed_values = [0.25, 0.5, 1.0, 1.5, 2.0, 5.0]
        for sp in self._speed_values:
            label = f"{sp:g}x"
            self.combo_speed.addItem(label, sp)
        self.combo_speed.setCurrentIndex(2)  # 1x par défaut
        self.combo_speed.setToolTip("Vitesse de lecture")
        self.combo_speed.setStyleSheet(
            "background-color: #3A1F5D; color: #E0B0FF; border-radius: 4px;"
            " padding: 4px 8px; font-weight: bold;"
        )
        controls_layout.addWidget(self.combo_speed)

        controls_layout.addWidget(self.btn_import)
        controls_layout.addWidget(self.btn_frame_backward)
        controls_layout.addWidget(self.btn_rewind)
        controls_layout.addWidget(self.btn_play)
        controls_layout.addWidget(self.btn_fast_forward)
        controls_layout.addWidget(self.btn_frame_forward)
        controls_layout.addWidget(self.lbl_time)
        controls_layout.addStretch()

        self.monitor_volume = MonitorVolume()
        self.monitor_volume.volume_changed.connect(self.audio_stream.set_volume)
        self.monitor_volume.mute_toggled.connect(self.audio_stream.set_muted)
        self.monitor_volume.latency_changed.connect(self.audio_stream.set_device_latency)
        self.audio_stream.set_device_latency(self.monitor_volume.latency_ms() / 1000.0)
        controls_layout.addWidget(self.monitor_volume)
        self.level_meter = AudioLevelMeter(self.audio_stream.levels)
        controls_layout.addWidget(self.level_meter)

        self.btn_fx = QPushButton("fx")
        self.btn_fx.setCheckable(True)
        self.btn_fx.setChecked(True)
        self.btn_fx.setFixedSize(36, 30)
        self.btn_fx.setToolTip("Afficher / contourner les effets dans l'aperçu")
        self.btn_fx.setStyleSheet(
            "QPushButton { background-color: #3A1F5D; color: #7E6A99; border-radius: 4px;"
            " font-weight: bold; font-style: italic; }"
            " QPushButton:checked { background-color: #9B59B6; color: white; }"
        )
        self.btn_fx.toggled.connect(self.set_effects_bypassed_from_button)
        controls_layout.addWidget(self.btn_fx)

        layout.addLayout(controls_layout)

    def _apply_icon(self, btn: QPushButton, icon_name: str):
        path = ICONS_DIR / icon_name
        if path.exists():
            btn.setIcon(QIcon(str(path)))
            btn.setText("")
        else:
            btn.setIcon(QIcon())
            btn.setText(_FALLBACK_GLYPHS.get(icon_name, "?"))

    def _make_icon_button(self, icon_name: str) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(30, 30)
        btn.setIconSize(QSize(18, 18))
        btn.setStyleSheet(
            "background-color: #3A1F5D; color: #E0B0FF; border-radius: 4px;"
            " border: none;"
        )
        self._apply_icon(btn, icon_name)
        return btn

    def _make_hold_button(self, icon_name: str) -> HoldButton:
        btn = HoldButton()
        btn.setFixedSize(30, 30)
        btn.setIconSize(QSize(18, 18))
        btn.setStyleSheet(
            "background-color: #3A1F5D; color: #E0B0FF; border-radius: 4px;"
            " border: none;"
        )
        self._apply_icon(btn, icon_name)
        return btn

    def _connect_signals(self):
        self.btn_import.clicked.connect(self.open_file)
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_fast_forward.held.connect(self.fast_forward_hold)
        self.btn_rewind.held.connect(self.rewind_hold)
        self.btn_frame_forward.clicked.connect(self.frame_forward)
        self.btn_frame_backward.clicked.connect(self.frame_backward)

        self.slider.sliderPressed.connect(self._on_slider_pressed)
        self.slider.sliderReleased.connect(self._on_slider_released)
        self.slider.sliderMoved.connect(self.set_position)
        self.decoder.frame_ready.connect(self._on_still_frame)
        self.image_decoder.frame_ready.connect(self._on_still_frame)
        self.combo_speed.currentIndexChanged.connect(self._on_speed_combo_changed)

    def _on_speed_combo_changed(self, index: int):
        speed = self.combo_speed.itemData(index)
        if speed is not None:
            self.set_playback_speed(float(speed))

    def set_playback_speed(self, speed: float):
        speed = float(speed)
        if speed <= 0:
            return
        self.clock.set_speed(speed)
        self.audio_stream.set_speed(speed, at=self.clock.current_time())
        if self.is_playing() and not self._in_black_screen:
            self.audio_stream.play()

    def set_effects(
        self,
        effects: list,
        overlay_effects: list | None = None,
        post_effects: list | None = None,
        transition: TransitionFrame | None = None,
    ):
        """Ce qu'il faut appliquer à l'image affichée.

        effects : pile du clip affiché ; transition : mélange avec l'autre clip ;
        post_effects : calques d'effets (après la transition) ; overlay_effects :
        pile complète du calque image éventuel.
        """
        effects = list(effects or [])
        overlay_effects = list(overlay_effects or [])
        post_effects = list(post_effects or [])
        base_changed = (
            effects != self._effects
            or post_effects != self._post_effects
            or transition != self._transition
        )
        overlay_changed = overlay_effects != self._overlay_effects
        if not base_changed and not overlay_changed:
            return
        self._effects = effects
        self._post_effects = post_effects
        self._transition = transition
        self._overlay_effects = overlay_effects
        if overlay_changed:
            if self.clock.is_running and time.monotonic() - self._last_overlay_render < 1 / 30:
                self._overlay_dirty = True
            else:
                self._refresh_overlay()
        if base_changed:
            if self.clock.is_running:
                self._fx_dirty = True  # réappliqué au prochain tick (limité à ~30 i/s)
            else:
                self._refresh_display()

    def set_effects_bypassed_from_button(self, checked: bool):
        self._fx_bypass = not checked
        self._refresh_overlay()
        self._refresh_display()

    def _refresh_display(self):
        """Réapplique les effets sur la dernière image décodée (réglage modifié en pause)."""
        self._fx_dirty = False
        if self._in_black_screen or self._raw_image is None:
            return
        self._display_image(self._raw_image, self._raw_smooth)

    def _preview_size(self) -> tuple[int, int]:
        ratio = self.video_surface.devicePixelRatioF() or 1.0
        return (
            max(64, int(self.video_surface.width() * ratio)),
            max(64, int(self.video_surface.height() * ratio)),
        )

    def _compose(self, frame: np.ndarray, stack: list, post: list, transition) -> np.ndarray:
        bypass = self._fx_bypass
        if not bypass:
            frame = render_effects(frame, stack)
        if transition is not None:
            other = None
            if transition.other_path:
                other = self._frame_source.frame(transition.other_path, transition.other_time, "other")
            h, w = frame.shape[:2]
            if other is None:
                other = np.zeros_like(frame)
            else:
                other = fit_frame(other, w, h)
                if not bypass:
                    other = render_effects(other, list(transition.other_effects))
            a, b = (frame, other) if transition.driver_is_a else (other, frame)
            frame = blend(transition.type, a, b, transition.progress, dict(transition.params))
        if not bypass:
            frame = render_effects(frame, post)
        return frame

    def _apply_effects(self, image: QImage, stack: list, post: list | None = None, transition=None) -> QImage:
        # L'aperçu travaille à la taille d'affichage : les effets sont définis
        # relativement à la hauteur de l'image, le rendu reste identique à l'export.
        max_w, max_h = self._preview_size()
        if image.width() > max_w or image.height() > max_h:
            image = image.scaled(
                max_w, max_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        img = image.convertToFormat(QImage.Format.Format_RGB888)
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        arr = np.frombuffer(img.constBits().asstring(h * bpl), np.uint8).reshape(h, bpl)[:, : w * 3]
        frame = cv2.cvtColor(arr.reshape(h, w, 3), cv2.COLOR_RGB2BGR)
        frame = self._compose(frame, stack, post, transition)
        rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        return QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()

    def _refresh_overlay(self):
        self._overlay_dirty = False
        self._last_overlay_render = time.monotonic()
        if self._overlay_raw is None:
            self.video_surface.set_overlay(None)
            return
        image = self._overlay_raw
        if self._overlay_effects and not self._fx_bypass:
            image = self._apply_effects(image, self._overlay_effects)
        self.video_surface.set_overlay(image)

    def set_overlay_image(self, path: str | None):
        """Affiche une image par-dessus la vidéo SANS toucher à la lecture (horloge, audio, décodeur).

        Les frames vidéo continuent d'être décodées en dessous ; `None` retire le calque.
        """
        if path == self._overlay_path:
            return
        if path is None:
            self._overlay_path = None
            self._overlay_raw = None
            self.video_surface.set_overlay(None)
            return
        try:
            image = load_qimage(path)
        except Exception as exc:
            print(f"[PlayerWidget] Calque image illisible {path} : {exc}")
            self._overlay_path = None
            self._overlay_raw = None
            self.video_surface.set_overlay(None)
            return
        self._overlay_path = path
        self._overlay_raw = image
        self._refresh_overlay()

    def _display_image(self, image: QImage | None, smooth: bool = False):
        self._raw_image = image
        self._raw_smooth = smooth
        needs_fx = (self._effects or self._post_effects) and not self._fx_bypass
        if image is not None and (needs_fx or self._transition is not None):
            image = self._apply_effects(image, self._effects, self._post_effects, self._transition)
            self._last_fx_render = time.monotonic()
        self.video_surface.set_image(image, smooth)

    def _on_still_frame(self):
        """Image fixe décodée (pause / scrub) : affichage immédiat."""
        if self._in_black_screen or self.clock.is_running:
            return
        img = self.decoder.get_frame(self.clock.current_time())
        if img is not None:
            self._display_image(img, smooth=True)

    def _select_decoder(self, file_path: str) -> bool:
        """Active le décodeur adapté au fichier. Renvoie True si c'est une image."""
        img = is_image(file_path)
        target = self.image_decoder if img else self.video_decoder
        if target is not self.decoder:
            self.decoder.set_playing(False)
            self.decoder = target
        return img

    def open_file(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner un média",
            "",
            "Médias (*.mp4 *.avi *.mov *.mkv *.mp3 *.wav *.ogg *.flac *.m4a *.aac *.opus)",
        )
        if file_name:
            self.load_video(file_name, seek_ms=0, auto_play=True)

    def show_black_screen(self, keep_playing: bool = False, keep_audio: bool = False):
        """Affiche un écran noir net. Le son de la timeline continue si `keep_audio`."""
        self._in_black_screen = True
        self._audio_only = False
        self.set_overlay_image(None)
        self._display_image(None)
        self.decoder.set_playing(False)
        if not (keep_playing and keep_audio):
            self.audio_stream.pause()

        if keep_playing:
            if keep_audio:
                self.audio_stream.set_speed(self.clock.speed, at=self.clock.current_time())
                self.audio_stream.play()
            self.clock.start()
            self._tick_timer.start()
            self._apply_icon(self.btn_play, "pause.png")
        else:
            self.clock.pause()
            self._tick_timer.stop()
            self._apply_icon(self.btn_play, "play.png")

    def play_gap(self, timeline_time: float, keep_playing: bool):
        """Aucune image à `timeline_time` : écran noir, mais le son de la timeline continue.

        L'horloge porte alors directement le temps de la timeline (décalage nul).
        """
        continuous = keep_playing and self.is_playing() and self.audio_stream.mode == "timeline"
        if not continuous:
            self.audio_stream.pause()
        self.audio_stream.use_timeline()
        self.audio_stream.set_offset(0.0)
        if continuous:
            self.clock.seek_silent(timeline_time)
            self.audio_stream.continue_at(timeline_time)
        else:
            self.clock.seek(timeline_time)
        self.show_black_screen(keep_playing=keep_playing, keep_audio=keep_playing)

    def _audio_placeholder(self, file_path: str) -> QImage:
        """Image affichée pendant l'aperçu d'un fichier son."""
        image = QImage(1280, 720, QImage.Format.Format_RGB888)
        image.fill(QColor("#120822"))
        painter = QPainter(image)
        painter.setPen(QColor("#9B59B6"))
        painter.setFont(QFont("Sans", 120))
        painter.drawText(image.rect().adjusted(0, -80, 0, -80), Qt.AlignmentFlag.AlignCenter, "♪")
        painter.setPen(QColor("#E0B0FF"))
        painter.setFont(QFont("Sans", 28, QFont.Weight.Bold))
        painter.drawText(image.rect().adjusted(40, 200, -40, 0), Qt.AlignmentFlag.AlignCenter, os.path.basename(file_path))
        painter.end()
        return image

    def load_video(
        self,
        file_path: str,
        seek_ms: int = 0,
        auto_play: bool = True,
        duration_ms: int | None = None,
        timeline_offset: float | None = None,
    ):
        """Charge ou réutilise la source (vidéo, image ou son), positionne à `seek_ms`.

        `duration_ms` n'est utilisé que pour les images (durée du clip sur la timeline).
        `timeline_offset` (début du clip - in_point) indique que le clip vient de la
        timeline : le son joué est alors celui de toute la timeline. Sans lui, on
        écoute le fichier seul (aperçu).
        """
        seek_sec = max(0.0, seek_ms / 1000.0)
        info = probe(file_path)
        audio_only = not is_image(file_path) and not info.has_video
        if audio_only and timeline_offset is not None:
            # Un son seul n'a pas d'image : écran noir, la timeline continue de jouer
            self.play_gap(timeline_offset + seek_sec, keep_playing=auto_play)
            return

        continuous = (
            timeline_offset is not None
            and auto_play
            and self.is_playing()
            and self.audio_stream.mode == "timeline"
        )
        self._in_black_screen = False
        self.clock.pause()
        if not continuous:
            self.audio_stream.pause()
        if timeline_offset is None:
            self.audio_stream.set_preview(file_path)
            self.audio_stream.set_offset(0.0)
        else:
            self.audio_stream.use_timeline()
            self.audio_stream.set_offset(timeline_offset)

        if audio_only:
            self._load_audio_only(file_path, info.duration, seek_sec, auto_play)
            return
        self._audio_only = False
        is_img = self._select_decoder(file_path)
        if is_img:
            self.set_overlay_image(None)  # une image pilote seule : pas de calque

        self.btn_play.setEnabled(True)
        self.btn_rewind.setEnabled(True)
        self.btn_fast_forward.setEnabled(True)
        self.btn_frame_forward.setEnabled(True)
        self.btn_frame_backward.setEnabled(True)

        # Une image est toujours rouverte : sa durée dépend du clip sur la timeline
        same_source = (
            not is_img
            and self.video_path == file_path
            and self.decoder.path == file_path
        )
        if not same_source:
            try:
                if is_img:
                    self.decoder.open(
                        file_path,
                        duration=duration_ms / 1000.0 if duration_ms else None,
                    )
                else:
                    self.decoder.open(file_path)
            except Exception as exc:
                print(f"[PlayerWidget] Impossible d'ouvrir {file_path} : {exc}")
                self.show_black_screen()
                return
            self.video_path = file_path
            self._duration_ms = int(round(self.decoder.duration * 1000))
            self.slider.setRange(0, self._duration_ms)

        if continuous:
            # Changement de clip en pleine lecture : le son de la timeline ne s'interrompt pas
            self.clock.seek_silent(seek_sec)
            self.audio_stream.continue_at(seek_sec)
        else:
            self.clock.seek(seek_sec)  # recale aussi l'audio
        self.decoder.seek(seek_sec)
        self._update_time_label(int(round(seek_sec * 1000)), self._duration_ms)

        if auto_play:
            self._start_playback()
        else:
            self.decoder.set_playing(False)
            self._tick_timer.stop()
            self._apply_icon(self.btn_play, "play.png")

    def _load_audio_only(self, file_path: str, duration: float, seek_sec: float, auto_play: bool):
        """Aperçu d'un fichier son : image fixe, l'horloge suit le son."""
        self._audio_only = True
        self.set_overlay_image(None)
        self.decoder.set_playing(False)
        self.decoder = self.video_decoder
        self.video_decoder.close()
        self.video_path = file_path
        self._duration_ms = int(round(duration * 1000))
        self.slider.setRange(0, self._duration_ms)
        for btn in (self.btn_play, self.btn_rewind, self.btn_fast_forward, self.btn_frame_forward, self.btn_frame_backward):
            btn.setEnabled(True)
        self._display_image(self._audio_placeholder(file_path), smooth=True)
        self.clock.seek(seek_sec)
        self._update_time_label(int(round(seek_sec * 1000)), self._duration_ms)
        if auto_play:
            self._start_playback()
        else:
            self._tick_timer.stop()
            self._apply_icon(self.btn_play, "play.png")

    def set_duration_ms(self, duration_ms: int):
        """Met à jour la durée de l'image affichée (clip étiré sur la timeline)."""
        if self.decoder is not self.image_decoder or self.decoder.path is None:
            return
        self.decoder.duration = duration_ms / 1000.0
        self._duration_ms = int(duration_ms)
        self.slider.setRange(0, self._duration_ms)
        self._update_time_label(
            int(round(self.clock.current_time() * 1000)), self._duration_ms
        )

    def _start_playback(self):
        self.decoder.set_playing(True)
        if self.decoder is not self.image_decoder:
            self.audio_stream.play()
        self.audio_stream.set_speed(self.clock.speed, at=self.clock.current_time())
        self.audio_stream.play()
        self.clock.start()
        self._tick_timer.start()
        self._apply_icon(self.btn_play, "pause.png")
        
    def is_playing(self) -> bool:
        return self.clock.is_running

    def toggle_play(self):
        if self.is_playing():
            self.audio_stream.pause()
            self.clock.pause()
            self.decoder.set_playing(False)
            self._tick_timer.stop()
            self._apply_icon(self.btn_play, "play.png")
        else:
            self.play_requested.emit()

    def fast_forward_hold(self, active: bool):
        if active:
            pos_ms = int(round(self.clock.current_time() * 1000)) + 1500
            self.set_position(min(pos_ms, max(0, self._duration_ms)))

    def rewind_hold(self, active: bool):
        if active:
            pos_ms = int(round(self.clock.current_time() * 1000)) - 1500
            self.set_position(max(0, pos_ms))

    def frame_forward(self):
        step_ms = int(round(1000.0 / max(1.0, self.decoder.fps)))
        pos_ms = int(round(self.clock.current_time() * 1000)) + step_ms
        self.set_position(min(pos_ms, max(0, self._duration_ms)))

    def frame_backward(self):
        step_ms = int(round(1000.0 / max(1.0, self.decoder.fps)))
        pos_ms = int(round(self.clock.current_time() * 1000)) - step_ms
        self.set_position(max(0, pos_ms))

    def _on_slider_pressed(self):
        self._scrubbing_slider = True

    def _on_slider_released(self):
        self._scrubbing_slider = False
        self.set_position(self.slider.value())

    def set_position(self, position_ms: int):
        seek_sec = max(0.0, position_ms / 1000.0)
        self.clock.seek(seek_sec)
        if not self._scrubbing_slider:
            self.slider.setValue(int(round(seek_sec * 1000)))
        self._update_time_label(int(round(seek_sec * 1000)), self._duration_ms)

        if not self._in_black_screen and self.decoder.path is not None:
            self.decoder.seek(seek_sec)

    def pause_playback(self):
        if self.is_playing():
            self.toggle_play()

    def _on_tick(self):
        if not self.clock.is_running:
            self._tick_timer.stop()
            return

        now_t = self.clock.tick()

        if self._in_black_screen:
            self.playback_tick.emit(-1, 0)
            return

        pos_ms = int(round(now_t * 1000))

        if self._audio_only and self._duration_ms and pos_ms >= self._duration_ms:
            self.toggle_play()  # fin du fichier son
            self.set_position(self._duration_ms)
            return

        if self.decoder.path is not None:
            self.decoder.set_clock_hint(now_t)
            img = self.decoder.get_frame(now_t)
            if img is not None:
                self._fx_dirty = False
                self._display_image(img, smooth=False)
            elif self._fx_dirty and time.monotonic() - self._last_fx_render >= 1 / 30:
                # Image fixe (ou vidéo en attente) dont les effets animés ont changé
                self._refresh_display()
            if self._overlay_dirty and time.monotonic() - self._last_overlay_render >= 1 / 30:
                self._refresh_overlay()

        if not self._scrubbing_slider and abs(pos_ms - self._last_slider_ms) >= 40:
            self._last_slider_ms = pos_ms
            self.slider.setValue(pos_ms)
        self._update_time_label(pos_ms, self._duration_ms)

        self.playback_tick.emit(pos_ms, self._duration_ms)

    def _update_time_label(self, position_ms: int, duration_ms: int):
        pos_sec = max(0, position_ms // 1000)
        key = pos_sec * 100000 + duration_ms // 1000
        if key == self._last_label_sec:
            return
        self._last_label_sec = key
        dur_sec = max(0, duration_ms // 1000)
        pos_str = f"{pos_sec // 60:02d}:{pos_sec % 60:02d}"
        dur_str = f"{dur_sec // 60:02d}:{dur_sec % 60:02d}"
        self.lbl_time.setText(f"{pos_str} / {dur_str}")

    def stop_and_release(self):
        self._frame_source.release()
        self._tick_timer.stop()
        self.clock.pause()
        self.audio_stream.release()
        self.video_decoder.close()
        self.image_decoder.close()