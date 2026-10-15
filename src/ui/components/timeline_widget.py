import os
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class TimelineTrackWidget(QFrame):
  """Représente une piste individuelle dans la timeline (ex: Vidéo 1, Vidéo 2)."""

  clip_added = pyqtSignal(str)

  def __init__(self, track_name: str, parent=None):
    super().__init__(parent)
    self.track_name = track_name
    self.setAcceptDrops(True)
    self.setMinimumHeight(60)
    self.setStyleSheet("""
            QFrame {
                background-color: #1A0C2E;
                border: 1px solid #3A1F5D;
                border-radius: 4px;
            }
        """)

    self.layout = QHBoxLayout(self)
    self.layout.setContentsMargins(8, 4, 8, 4)
    self.layout.setSpacing(8)

    # Label fixe du nom de la piste à gauche
    lbl_track = QLabel(self.track_name)
    lbl_track.setFixedWidth(60)
    lbl_track.setStyleSheet(
        "color: #9B59B6; font-weight: bold; border: none; background:"
        " transparent;"
    )
    self.layout.addWidget(lbl_track)

    self.layout.addStretch()

  def dragEnterEvent(self, event):
    if event.mimeData().hasText():
      event.acceptProposedAction()
    else:
      event.ignore()

  def dragMoveEvent(self, event):
    if event.mimeData().hasText():
      event.acceptProposedAction()
    else:
      event.ignore()

  def dropEvent(self, event):
    if event.mimeData().hasText():
      event.acceptProposedAction()
      file_path = event.mimeData().text()
      self.add_clip(file_path)

  def add_clip(self, file_path: str):
    """Crée un bloc visuel représentant le clip vidéo déposé sur la piste."""
    file_name = os.path.basename(file_path)

    clip_box = QFrame()
    clip_box.setFixedHeight(46)
    clip_box.setStyleSheet("""
            QFrame {
                background-color: #5D2A80;
                border: 1px solid #9B59B6;
                border-radius: 4px;
            }
            QFrame:hover {
                background-color: #7D3C98;
            }
        """)

    clip_layout = QHBoxLayout(clip_box)
    clip_layout.setContentsMargins(8, 2, 8, 2)

    lbl_clip = QLabel(f"🎬 {file_name}")
    lbl_clip.setStyleSheet(
        "color: white; font-size: 11px; border: none; background: transparent;"
    )
    clip_layout.addWidget(lbl_clip)

    # Insère le clip avant le stretch final de la piste
    self.layout.insertWidget(self.layout.count() - 1, clip_box)
    self.clip_added.emit(file_path)


class TimelineWidget(QFrame):
  """Conteneur principal de la Timeline multipistes."""

  def __init__(self, parent=None):
    super().__init__(parent)
    self._init_ui()

  def _init_ui(self):
    self.setStyleSheet(
        "background-color: #25133E; border-radius: 8px; padding: 8px;"
    )
    main_layout = QVBoxLayout(self)
    main_layout.setContentsMargins(6, 6, 6, 6)

    # Titre de la timeline
    lbl_title = QLabel("Timeline Multipistes")
    lbl_title.setStyleSheet(
        "color: #E0B0FF; font-weight: bold; font-size: 14px;"
    )
    main_layout.addWidget(lbl_title)

    # Zone défilable contenant les pistes
    scroll_area = QScrollArea()
    scroll_area.setWidgetResizable(True)
    scroll_area.setStyleSheet(
        "QScrollArea { border: none; background: transparent; }"
    )

    scroll_content = QWidget()
    scroll_content.setStyleSheet("background: transparent;")
    self.tracks_layout = QVBoxLayout(scroll_content)
    self.tracks_layout.setContentsMargins(0, 0, 0, 0)
    self.tracks_layout.setSpacing(6)

    # Instanciation des pistes vidéo/audio (V2, V1, A1)[cite: 4]
    self.track_v2 = TimelineTrackWidget("Vidéo 2")
    self.track_v1 = TimelineTrackWidget("Vidéo 1")
    self.track_a1 = TimelineTrackWidget("Audio 1")

    self.tracks_layout.addWidget(self.track_v2)
    self.tracks_layout.addWidget(self.track_v1)
    self.tracks_layout.addWidget(self.track_a1)
    self.tracks_layout.addStretch()

    scroll_area.setWidget(scroll_content)
    main_layout.addWidget(scroll_area)