from fractions import Fraction

import av
import cv2
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

from src.processing.effect_stack import (
    adjustment_stack,
    is_adjustment_clip,
    normalize_clip,
    render as render_effects,
    resolve_clip,
)

SAMPLE_RATE = 44100
CHANNELS = 2
AUDIO_CHUNK = 1024


def _even(n: int) -> int:
    return max(2, int(n) // 2 * 2)


def _fit_frame(frame_bgr: np.ndarray, width: int, height: int) -> np.ndarray:
    """Redimensionne en gardant le ratio (bandes noires si besoin)."""
    h, w = frame_bgr.shape[:2]
    scale = min(width / w, height / h)
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    resized = cv2.resize(frame_bgr, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    x, y = (width - nw) // 2, (height - nh) // 2
    canvas[y : y + nh, x : x + nw] = resized
    return canvas


class _ClipReader:
    """Lit séquentiellement les frames d'un clip vidéo avec OpenCV."""

    def __init__(self, path: str):
        self.cap = cv2.VideoCapture(path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.last_idx = -1
        self.last_frame: np.ndarray | None = None

    def frame_at(self, media_sec: float) -> np.ndarray | None:
        target = max(0, int(round(media_sec * self.fps)))
        if target == self.last_idx and self.last_frame is not None:
            return self.last_frame
        if self.last_idx < 0 or target < self.last_idx or target - self.last_idx > 5:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, target)
            self.last_idx = target - 1
        frame = None
        while self.last_idx < target:
            ok, f = self.cap.read()
            if not ok:
                return self.last_frame
            frame = f
            self.last_idx += 1
        if frame is not None:
            self.last_frame = frame
        return self.last_frame

    def release(self):
        self.cap.release()


class ExportWorker(QThread):
    progress = pyqtSignal(int)      # 0..100
    finished_ok = pyqtSignal(str)   # chemin du fichier
    failed = pyqtSignal(str)

    def __init__(self, tracks, clips, total_duration, output_path, fps=30, parent=None):
        super().__init__(parent)
        self.tracks = tracks
        self.clips = [normalize_clip(dict(c)) for c in clips]
        self.total_duration = float(total_duration)
        self.output_path = str(output_path)
        self.fps = fps
        self._cancel = False

    def cancel(self):
        self._cancel = True

    # ------------------------------------------------------------ helpers
    def _is_video_clip(self, clip: dict) -> bool:
        if is_adjustment_clip(clip) or not clip.get("file_path"):
            return False
        idx = int(clip.get("track_index", 0))
        if 0 <= idx < len(self.tracks):
            return self.tracks[idx].get("type", "video") == "video"
        return True

    def _video_clip_at(self, t: float, video_clips: list[dict]) -> dict | None:
        # même règle que la lecture : la piste d'index le plus bas est au-dessus
        cands = [
            c for c in video_clips
            if c["start_time"] <= t < c["start_time"] + c["duration"]
        ]
        if not cands:
            return None
        cands.sort(key=lambda c: (c["track_index"], c["start_time"]))
        return cands[0]

    def _decode_clip_audio(self, clip: dict) -> np.ndarray | None:
        """PCM int16 stéréo 44.1 kHz du clip, déjà coupé sur [in_point, in_point+duration]."""
        try:
            container = av.open(clip["file_path"])
        except Exception:
            return None
        stream = next((s for s in container.streams.audio), None)
        if stream is None:
            container.close()
            return None

        in_point = float(clip.get("in_point", 0.0))
        need_end = in_point + float(clip["duration"])
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=SAMPLE_RATE)
        parts: list[np.ndarray] = []
        total = 0
        try:
            for frame in container.decode(stream):
                for rf in resampler.resample(frame):
                    pcm = np.frombuffer(rf.to_ndarray().tobytes(), dtype=np.int16)
                    pcm = pcm[: (pcm.size // CHANNELS) * CHANNELS].reshape(-1, CHANNELS)
                    parts.append(pcm)
                    total += len(pcm)
                if total / SAMPLE_RATE >= need_end:
                    break
        finally:
            container.close()
        if not parts:
            return None
        pcm = np.concatenate(parts)
        a = int(in_point * SAMPLE_RATE)
        b = int(need_end * SAMPLE_RATE)
        return pcm[a:b]

    def _mix_audio(self, n_samples: int) -> np.ndarray:
        mix = np.zeros((n_samples, CHANNELS), dtype=np.float32)
        for clip in self.clips:
            if self._cancel:
                break
            if is_adjustment_clip(clip) or not clip.get("file_path"):
                continue
            pcm = self._decode_clip_audio(clip)
            if pcm is None:
                continue
            start = int(float(clip["start_time"]) * SAMPLE_RATE)
            end = min(start + len(pcm), n_samples)
            if end > start:
                mix[start:end] += pcm[: end - start].astype(np.float32)
        return np.clip(mix, -32768, 32767).astype(np.int16)

    # ---------------------------------------------------------------- run
    def run(self):
        readers: dict[str, _ClipReader] = {}
        container = None
        try:
            video_clips = [c for c in self.clips if self._is_video_clip(c)]
            if not video_clips:
                self.failed.emit("Aucun clip vidéo à exporter.")
                return

            # Résolution = celle du premier clip vidéo (par ordre sur la timeline)
            first = min(video_clips, key=lambda c: c["start_time"])
            cap = cv2.VideoCapture(first["file_path"])
            width = _even(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
            height = _even(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)
            cap.release()

            fps = self.fps
            total_frames = int(round(self.total_duration * fps))
            n_samples = int(self.total_duration * SAMPLE_RATE)
            if total_frames <= 0:
                self.failed.emit("La timeline est vide.")
                return

            # Audio : mixé en amont (toutes les pistes)
            audio = self._mix_audio(n_samples)
            if self._cancel:
                self.failed.emit("Export annulé.")
                return

            container = av.open(self.output_path, "w")
            try:
                vstream = container.add_stream("libx264", rate=fps)
                vstream.options = {"crf": "20", "preset": "medium"}
            except Exception:
                vstream = container.add_stream("mpeg4", rate=fps)
            vstream.width, vstream.height = width, height
            vstream.pix_fmt = "yuv420p"

            astream = container.add_stream("aac", rate=SAMPLE_RATE)
            astream.layout = "stereo"

            audio_pos = 0  # échantillons déjà encodés

            def push_audio_until(sample_target: int):
                nonlocal audio_pos
                sample_target = min(sample_target, len(audio))
                while audio_pos < sample_target:
                    chunk = audio[audio_pos : audio_pos + AUDIO_CHUNK]
                    if len(chunk) < AUDIO_CHUNK:
                        pad = np.zeros((AUDIO_CHUNK - len(chunk), CHANNELS), np.int16)
                        chunk = np.vstack([chunk, pad])
                    af = av.AudioFrame.from_ndarray(
                        chunk.reshape(1, -1), format="s16", layout="stereo"
                    )
                    af.sample_rate = SAMPLE_RATE
                    af.pts = audio_pos
                    af.time_base = Fraction(1, SAMPLE_RATE)
                    for pkt in astream.encode(af):
                        container.mux(pkt)
                    audio_pos += AUDIO_CHUNK

            black = np.zeros((height, width, 3), dtype=np.uint8)

            for i in range(total_frames):
                if self._cancel:
                    self.failed.emit("Export annulé.")
                    return
                t = i / fps
                clip = self._video_clip_at(t, video_clips)
                img = black
                if clip is not None:
                    reader = readers.get(clip["file_path"])
                    if reader is None:
                        reader = readers[clip["file_path"]] = _ClipReader(clip["file_path"])
                    media_t = float(clip.get("in_point", 0.0)) + (t - float(clip["start_time"]))
                    f = reader.frame_at(media_t)
                    if f is not None:
                        # Effets du clip à sa résolution d'origine, puis mise au format de sortie
                        f = render_effects(f, resolve_clip(clip, t))
                        img = _fit_frame(f, width, height)

                # Calques d'effets : ils agissent sur l'image composée (bandes noires comprises)
                layers = adjustment_stack(self.clips, t)
                if layers:
                    img = render_effects(img, layers)

                vf = av.VideoFrame.from_ndarray(
                    cv2.cvtColor(img, cv2.COLOR_BGR2RGB), format="rgb24"
                )
                vf.pts = i
                vf.time_base = Fraction(1, fps)
                for pkt in vstream.encode(vf):
                    container.mux(pkt)

                push_audio_until(int((i + 1) / fps * SAMPLE_RATE))

                if i % 5 == 0:
                    self.progress.emit(int(i * 100 / total_frames))

            push_audio_until(len(audio))
            for pkt in vstream.encode():
                container.mux(pkt)
            for pkt in astream.encode():
                container.mux(pkt)
            container.close()
            container = None
            self.progress.emit(100)
            self.finished_ok.emit(self.output_path)

        except Exception as exc:
            self.failed.emit(f"Erreur pendant l'export : {exc}")
        finally:
            for r in readers.values():
                r.release()
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass