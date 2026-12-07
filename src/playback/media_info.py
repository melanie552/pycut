import cv2

from src.playback.image_decoder import DEFAULT_IMAGE_DURATION_S, is_image

_CACHE: dict[str, float] = {}


def get_media_duration(file_path: str) -> float:
    """Durée d'un média en secondes via OpenCV (durée par défaut pour une image)."""
    if is_image(file_path):
        return DEFAULT_IMAGE_DURATION_S
    if file_path in _CACHE:
        return _CACHE[file_path]
    cap = cv2.VideoCapture(file_path)
    duration = 5.0
    if cap.isOpened():
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if fps and fps > 0 and frame_count > 0:
            duration = round(frame_count / fps, 3)
    cap.release()
    _CACHE[file_path] = duration
    return duration
