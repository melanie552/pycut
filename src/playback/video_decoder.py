import threading
import time
from collections import deque

import av
import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage


class VideoDecoder(QObject):
    """Décodeur vidéo PyAV dans un thread dédié, avec file de frames pré-décodées.

    - Le thread UI ne décode jamais : il récupère la frame voulue via `get_frame(t)`.
    - Les frames sont réduites (swscale) à `max_width` avant conversion en QImage.
    - `frame_ready` est émis quand une image fixe (lecture en pause) est disponible.
    """

    frame_ready = pyqtSignal()

    PREFETCH_FRAMES = 8

    def __init__(self, box: tuple[int, int] = (1920, 1080), parent=None):
        super().__init__(parent)
        self._box = box  # taille d'affichage visée (pixels réels), l'image est décodée à cette taille
        self._container: av.container.input.InputContainer | None = None
        self._stream: av.video.stream.VideoStream | None = None
        self._path: str | None = None
        self._duration: float = 0.0
        self._fps: float = 30.0

        self._cond = threading.Condition()
        self._frames: deque[tuple[float, QImage]] = deque()
        self._thread: threading.Thread | None = None
        self._stop = False
        self._gen = 0
        self._seek_req: float | None = None
        self._playing = False
        self._clock_hint = 0.0
        self._last_shown_pts = -1.0
        self._fast = False  # repli sur un redimensionnement plus rapide si le CPU ne suit pas

    # ------------------------------------------------------------------ infos
    @property
    def path(self) -> str | None:
        return self._path

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def fps(self) -> float:
        return self._fps

    # --------------------------------------------------------------- ouverture
    def open(self, file_path: str):
        if self._path == file_path and self._container is not None:
            return
        self.close()
        container = av.open(file_path)
        video_stream = next(
            (s for s in container.streams.video if s.type == "video"), None
        )
        if video_stream is None:
            container.close()
            raise ValueError(f"Aucun flux vidéo trouvé dans {file_path}")

        video_stream.thread_type = "AUTO"
        self._container = container
        self._stream = video_stream
        self._path = file_path

        if container.duration is not None:
            self._duration = float(container.duration) / float(av.time_base)
        elif video_stream.duration is not None and video_stream.time_base is not None:
            self._duration = float(video_stream.duration * video_stream.time_base)
        else:
            self._duration = 0.0

        rate = video_stream.average_rate or video_stream.guessed_rate
        self._fps = float(rate) if rate and rate > 0 else 30.0

        self._stop = False
        self._playing = False
        self._seek_req = 0.0
        self._gen += 1
        self._frames.clear()
        self._last_shown_pts = -1.0
        self._thread = threading.Thread(
            target=self._run, args=(container, video_stream), daemon=True
        )
        self._thread.start()

    # ---------------------------------------------------------------- contrôle
    def seek(self, seconds: float):
        """Demande asynchrone : la frame cible arrivera via `frame_ready`/`get_frame`."""
        if self._container is None:
            return
        with self._cond:
            self._gen += 1
            self._frames.clear()
            self._seek_req = max(0.0, float(seconds))
            self._clock_hint = self._seek_req
            self._last_shown_pts = -1.0
            self._cond.notify_all()

    def set_target_size(self, width: int, height: int):
        """Taille d'affichage réelle : le redimensionnement de qualité se fait dans le thread."""
        width, height = max(64, int(width)), max(64, int(height))
        if (width, height) == self._box:
            return
        self._box = (width, height)

    def set_playing(self, playing: bool):
        with self._cond:
            self._playing = playing
            self._cond.notify_all()

    def set_clock_hint(self, seconds: float):
        """Temps courant de lecture : permet au thread de sauter les frames en retard."""
        self._clock_hint = seconds

    def get_frame(self, seconds: float) -> QImage | None:
        """Retourne une QImage *nouvelle* pour `seconds`, ou None si inchangée/indisponible."""
        period = 1.0 / max(1.0, self._fps)
        with self._cond:
            frames = self._frames
            dropped = False
            while len(frames) >= 2 and frames[1][0] <= seconds + 1e-4:
                frames.popleft()
                dropped = True
            if not frames:
                return None
            pts, img = frames[0]
            # Une image ne s'affiche qu'à son heure (au lieu d'une image d'avance),
            # sinon l'image précède le son.
            if pts > seconds + 0.25 * period:
                return None
            if pts == self._last_shown_pts:
                if dropped:
                    self._cond.notify_all()
                return None
            self._last_shown_pts = pts
            self._cond.notify_all()
            return img

    # ------------------------------------------------------------------ thread
    def _target_size(self, w: int, h: int) -> tuple[int, int]:
        bw, bh = self._box
        scale = min(bw / w, bh / h)
        if scale >= 1.0:  # jamais d'agrandissement côté décodeur
            scale = 1.0
        if self._fast and self._playing:
            scale *= 0.5  # en retard : on décode plus petit pour rattraper
        nw, nh = max(2, int(round(w * scale))), max(2, int(round(h * scale)))
        return nw - (nw % 2), nh - (nh % 2)

    def _to_qimage(self, frame: av.VideoFrame):
        w, h = self._target_size(frame.width, frame.height)
        # Lecture : bicubique (rapide). Image fixe : Lanczos (netteté maximale).
        interp = ("BILINEAR" if self._fast else "BICUBIC") if self._playing else "LANCZOS"
        rgb = frame.reformat(width=w, height=h, format="rgb24", interpolation=interp)
        arr = np.ascontiguousarray(rgb.to_ndarray())
        img = QImage(arr.data, w, h, arr.strides[0], QImage.Format.Format_RGB888)
        img._buf = arr  # garde le tampon vivant : pas de copie supplémentaire
        return img

    def _wants_work(self) -> bool:
        limit = self.PREFETCH_FRAMES if self._playing else 1
        return len(self._frames) < limit

    def _run(self, container, stream):
        period = 1.0 / max(1.0, self._fps)
        tb = float(stream.time_base) if stream.time_base is not None else 0.0
        it = None
        decoded_pts = -1.0
        target = 0.0
        skipping = False
        gen = -1
        last_pts = 0.0
        last_emit = 0.0

        while True:
            with self._cond:
                while not self._stop:
                    if self._seek_req is not None:
                        break
                    if it is not None and self._wants_work():
                        break
                    self._cond.wait(0.05)
                if self._stop:
                    return
                req = self._seek_req
                self._seek_req = None
                gen = self._gen

            try:
                if req is not None:
                    target = req
                    forward_ok = (
                        it is not None and 0.0 <= target - decoded_pts < 1.5
                    )
                    if not forward_ok:
                        if tb > 0:
                            container.seek(
                                int(target / tb),
                                stream=stream,
                                backward=True,
                                any_frame=False,
                            )
                        else:
                            container.seek(int(target * av.time_base))
                        it = container.decode(stream)
                        decoded_pts = -1.0
                    skipping = True

                frame = next(it)
            except StopIteration:
                it = None
                continue
            except av.error.FFmpegError:
                continue
            except Exception:
                it = None
                continue

            if frame.pts is not None and tb > 0:
                pts = float(frame.pts * tb)
            else:
                pts = last_pts + period
            last_pts = pts
            decoded_pts = pts

            if skipping:
                if pts < target - 0.5 * period:
                    continue
                skipping = False
            elif pts < self._clock_hint - 2 * period:
                # En retard : on saute des frames, mais on en affiche au moins une toutes les 40 ms
                self._fast = True
                if time.monotonic() - last_emit < 0.04:
                    continue
            elif self._fast and pts > self._clock_hint + 4 * period:
                self._fast = False  # largement en avance : on remonte en qualité

            try:
                img = self._to_qimage(frame)
            except Exception:
                continue
            last_emit = time.monotonic()
            with self._cond:
                if gen != self._gen:
                    continue
                self._frames.append((pts, img))
                still = not self._playing
            if still:
                self.frame_ready.emit()

    # ---------------------------------------------------------------- fermeture
    def close(self):
        thread = self._thread
        with self._cond:
            self._stop = True
            self._cond.notify_all()
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None
        if self._container is not None:
            try:
                self._container.close()
            except Exception:
                pass
        self._container = None
        self._stream = None
        self._path = None
        self._duration = 0.0
        self._frames.clear()
        self._seek_req = None
        self._last_shown_pts = -1.0