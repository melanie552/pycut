"""
Lecture d'images à un instant donné, sans passer par le lecteur.

Sert à l'export et à l'aperçu des transitions (le lecteur ne décode qu'une
source à la fois : l'autre clip d'une transition est lu ici avec OpenCV).
"""

import cv2
import numpy as np

from src.playback.image_decoder import is_image


def fit_frame(frame_bgr: np.ndarray, width: int, height: int) -> np.ndarray:
    """Redimensionne en gardant le ratio (bandes noires si besoin)."""
    h, w = frame_bgr.shape[:2]
    if (w, h) == (width, height):
        return frame_bgr
    scale = min(width / w, height / h)
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    resized = cv2.resize(frame_bgr, (nw, nh), interpolation=interp)
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    x, y = (width - nw) // 2, (height - nh) // 2
    canvas[y : y + nh, x : x + nw] = resized
    return canvas


class ClipReader:
    """Lit séquentiellement les frames d'une vidéo avec OpenCV (seek si saut)."""

    def __init__(self, path: str):
        self.cap = cv2.VideoCapture(path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.frame_count = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.last_idx = -1
        self.last_frame: np.ndarray | None = None

    def frame_at(self, media_sec: float) -> np.ndarray | None:
        target = max(0, int(round(media_sec * self.fps)))
        if self.frame_count > 0:
            target = min(target, self.frame_count - 1)  # au-delà de la fin : dernière image
        if target == self.last_idx and self.last_frame is not None:
            return self.last_frame
        if self.last_idx < 0 or target < self.last_idx or target - self.last_idx > 5:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, target)
            self.last_idx = target - 1
        frame = None
        while self.last_idx < target:
            ok, f = self.cap.read()
            if not ok:
                return self.last_frame  # fin du média : dernière image figée
            frame = f
            self.last_idx += 1
        if frame is not None:
            self.last_frame = frame
        return self.last_frame

    def release(self):
        self.cap.release()


class FrameSource:
    """Cache de lecteurs : un par (fichier, emplacement).

    L'emplacement ("main", "other") évite qu'un même fichier lu des deux côtés
    d'une transition (clip coupé en deux) ne fasse un seek à chaque image.
    """

    def __init__(self):
        self._readers: dict[tuple[str, str], ClipReader] = {}
        self._images: dict[str, np.ndarray | None] = {}

    def frame(self, path: str, media_sec: float, slot: str = "main") -> np.ndarray | None:
        if is_image(path):
            if path not in self._images:
                self._images[path] = cv2.imread(path, cv2.IMREAD_COLOR)
            return self._images[path]
        key = (path, slot)
        reader = self._readers.get(key)
        if reader is None:
            reader = self._readers[key] = ClipReader(path)
        return reader.frame_at(media_sec)

    def release(self):
        for r in self._readers.values():
            r.release()
        self._readers.clear()
        self._images.clear()
