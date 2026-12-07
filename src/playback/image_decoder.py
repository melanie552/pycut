import os

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage, QImageReader

DEFAULT_IMAGE_DURATION_S = 5.0
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}


def is_image(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXTENSIONS


def _load_with_pillow(path: str) -> QImage | None:
    """Repli si Qt ne sait pas lire le fichier (format ou plugin manquant)."""
    try:
        from PIL import Image

        img = Image.open(path).convert("RGBA")
        qimg = QImage(
            img.tobytes("raw", "RGBA"),
            img.width,
            img.height,
            QImage.Format.Format_RGBA8888,
        )
        return qimg.copy()  # détache l'image du buffer Python
    except Exception:
        return None


def load_qimage(path: str) -> QImage:
    """Charge une image (EXIF respecté, repli Pillow). Lève ValueError si illisible."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        qt_error = reader.errorString()
        image = _load_with_pillow(path)
        if image is None:
            raise ValueError(f"Image illisible : {path} ({qt_error})")
    return image


class ImageDecoder(QObject):
    """Même interface que VideoDecoder, pour une image fixe."""

    frame_ready = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path: str | None = None
        self.duration: float = DEFAULT_IMAGE_DURATION_S
        self.fps: float = 25.0
        self._image: QImage | None = None
        self._dirty = False  # True = l'image n'a pas encore été affichée

    def open(self, file_path: str, duration: float | None = None):
        image = load_qimage(file_path)
        self._image = image
        self.path = file_path
        self.duration = duration or DEFAULT_IMAGE_DURATION_S
        self._dirty = True

    def seek(self, seconds: float):
        self._dirty = True
        self.frame_ready.emit()

    def get_frame(self, t: float) -> QImage | None:
        # Comme pour la vidéo : ne renvoie que les "nouvelles" frames,
        # sinon le widget se redessinerait pour rien toutes les 8 ms.
        if self._image is None or not self._dirty:
            return None
        self._dirty = False
        return self._image

    def set_playing(self, playing: bool):
        pass

    def set_clock_hint(self, t: float):
        pass

    def close(self):
        self._image = None
        self.path = None