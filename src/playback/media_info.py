import os
from typing import NamedTuple

import av
import cv2

from src.playback.image_decoder import DEFAULT_IMAGE_DURATION_S, is_image

AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus"}

_CACHE: dict[str, float] = {}
_PROBES: dict[str, "MediaProbe"] = {}


class MediaProbe(NamedTuple):
    has_video: bool
    has_audio: bool
    duration: float


def is_audio_file(path: str) -> bool:
    return os.path.splitext(path or "")[1].lower() in AUDIO_EXTENSIONS


def probe(file_path: str) -> MediaProbe:
    """Flux présents (image, son) et durée d'un média, sans décoder (résultat mis en cache)."""
    if not file_path:
        return MediaProbe(False, False, 0.0)
    if is_image(file_path):
        return MediaProbe(True, False, DEFAULT_IMAGE_DURATION_S)
    cached = _PROBES.get(file_path)
    if cached is not None:
        return cached
    result = MediaProbe(not is_audio_file(file_path), False, 0.0)
    try:
        with av.open(file_path) as container:
            has_video = any(
                s.type == "video" and not (s.disposition & av.stream.Disposition.attached_pic)
                for s in container.streams.video
            )
            audio = next(iter(container.streams.audio), None)
            duration = 0.0
            if container.duration is not None:
                duration = float(container.duration) / float(av.time_base)
            elif audio is not None and audio.duration is not None and audio.time_base:
                duration = float(audio.duration * audio.time_base)
            result = MediaProbe(has_video, audio is not None, round(duration, 3))
    except Exception:
        pass
    _PROBES[file_path] = result
    return result


def has_audio(file_path: str) -> bool:
    return probe(file_path).has_audio


def has_video(file_path: str) -> bool:
    return probe(file_path).has_video


def get_media_duration(file_path: str) -> float:
    """Durée d'un média en secondes (durée par défaut pour une image)."""
    if is_image(file_path):
        return DEFAULT_IMAGE_DURATION_S
    if file_path in _CACHE:
        return _CACHE[file_path]
    duration = 0.0
    if not is_audio_file(file_path):
        cap = cv2.VideoCapture(file_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            if fps and fps > 0 and frame_count > 0:
                duration = round(frame_count / fps, 3)
        cap.release()
    if duration <= 0:
        duration = probe(file_path).duration or 5.0
    _CACHE[file_path] = duration
    return duration
