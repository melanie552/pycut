import threading
import traceback
from fractions import Fraction
from collections import deque

import av
import numpy as np
from PyQt6.QtCore import QIODevice
from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices


def _build_atempo_filters(speed: float) -> list[str]:
    """Construit la liste des paramètres `atempo` (chaque filtre accepte [0.5, 2.0])."""
    factors: list[float] = []
    rem = float(speed)
    while rem < 0.5:
        factors.append(0.5)
        rem /= 0.5
    while rem > 2.0:
        factors.append(2.0)
        rem /= 2.0
    if abs(rem - 1.0) > 1e-6:
        factors.append(rem)
    return [f"atempo={f:.6f}" for f in factors]


def _make_atempo_graph(
    speed: float, sample_rate: int, layout: str = "stereo", fmt: str = "s16"
) -> av.filter.Graph | None:
    """Crée un graphe de filtres `atempo` PyAV pour `speed`, ou None si vitesse ~= 1.0."""
    specs = _build_atempo_filters(speed)
    if not specs:
        return None

    graph = av.filter.Graph()
    abuffer = graph.add_abuffer(
        sample_rate=sample_rate,
        format=fmt,
        layout=layout,
        time_base=Fraction(1, sample_rate),
    )
    prev = abuffer
    for spec in specs:
        name, val = spec.split("=", 1)
        filt = graph.add(name, val)
        prev.link_to(filt)
        prev = filt

    abuffersink = graph.add("abuffersink")
    prev.link_to(abuffersink)
    graph.configure()
    return graph, abuffer, abuffersink


def _pitch_resample(pcm: np.ndarray, speed: float) -> np.ndarray:
    """Repli si `atempo` est indisponible : changement de vitesse par ré-échantillonnage."""
    n = len(pcm)
    if n < 2 or abs(speed - 1.0) < 1e-6:
        return pcm
    idx = np.arange(0, n - 1, speed)
    i0 = idx.astype(np.int64)
    frac = (idx - i0)[:, None]
    out = pcm[i0] * (1.0 - frac) + pcm[np.minimum(i0 + 1, n - 1)] * frac
    return out.astype(np.int16)


class _PcmDevice(QIODevice):
    """QIODevice en mode « pull » : la carte son vient chercher le PCM (thread audio Qt)."""

    def __init__(self, engine: "AudioMixerStream"):
        super().__init__()
        self._engine = engine

    def readData(self, maxlen):
        return self._engine._read(int(maxlen))

    def writeData(self, data):
        return 0

    def bytesAvailable(self):
        return self._engine._available() + super().bytesAvailable()

    def isSequential(self):
        return True


class AudioMixerStream:
    """Sortie audio PCM : décodage dans un thread, lecture en pull, tempo et horloge audio."""

    SAMPLE_RATE = 44100
    CHANNELS = 2
    FRAME_BYTES = CHANNELS * 2  # int16 stéréo
    SINK_BUFFER_SEC = 0.10
    OUTPUT_LATENCY_SEC = 0.08  # retard estimé entre lecture du PCM et son audible
    PREFILL_SEC = 1.0

    def __init__(self, parent=None):
        fmt = QAudioFormat()
        fmt.setSampleRate(self.SAMPLE_RATE)
        fmt.setChannelCount(self.CHANNELS)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)

        self._sink: QAudioSink | None = None
        self._driven_externally = False
        out_dev = QMediaDevices.defaultAudioOutput()
        if not out_dev.isNull():
            self._sink = QAudioSink(out_dev, fmt, parent)
            self._sink.setBufferSize(
                int(self.SAMPLE_RATE * self.FRAME_BYTES * self.SINK_BUFFER_SEC)
            )
        self._device = _PcmDevice(self)
        self._device.open(QIODevice.OpenModeFlag.ReadOnly)
        self._sink_started = False

        self._cond = threading.Condition()
        self._chunks: deque[bytes] = deque()
        self._buffered = 0
        self._consumed = 0
        self._base = 0.0
        self._speed = 1.0
        self._gen = 0
        self._eof = False
        self._has_source = False
        self._playing = False
        self._seek_req: float | None = None
        self._target = -1.0
        self._path: str | None = None
        self._container = None
        self._stream = None
        self._stop = False
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------- source
    def load_source(self, file_path: str | None, seek_sec: float = 0.0):
        if not file_path:
            self._close_source()
            return
        if self._path != file_path or self._container is None:
            self._close_source()
            try:
                container = av.open(file_path)
            except Exception:
                return
            stream = next((s for s in container.streams.audio), None)
            if stream is None:
                container.close()
                self._path = file_path
                return
            self._container = container
            self._stream = stream
            self._path = file_path
            self._has_source = True
            self._stop = False
            self._thread = threading.Thread(
                target=self._run, args=(container, stream), daemon=True
            )
            self._thread.start()
        self.seek(seek_sec, force=True)

    def _close_source(self):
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
        with self._cond:
            self._has_source = False
            self._reset_buffer(0.0)
            self._seek_req = None

    def _reset_buffer(self, base: float):
        self._gen += 1
        self._chunks.clear()
        self._buffered = 0
        self._consumed = 0
        self._base = base
        self._target = base
        self._eof = False

    # --------------------------------------------------------- contrôle
    def set_speed(self, speed: float, at: float | None = None):
        """Change la vitesse de lecture audio (ex. 0.25, 0.5, 1.0, 1.5, 2.0, 5.0)."""
        speed = max(0.05, float(speed))
        with self._cond:
            if abs(speed - self._speed) < 1e-6:
                return
            current_media_pos = (
                float(at) if at is not None else self._clock_position_unlocked()
            )
            reset_pos = (
                current_media_pos
                if current_media_pos is not None
                else max(0.0, self._target)
            )
            self._speed = speed
            self._reset_buffer(reset_pos)
            self._seek_req = reset_pos
            self._cond.notify_all()

    def seek(self, seconds: float, force: bool = False):
        target = max(0.0, float(seconds))
        with self._cond:
            if (
                not force
                and abs(target - self._target) < 0.001
                and self._consumed == 0
            ):
                return
            self._reset_buffer(target)
            self._seek_req = target
            self._cond.notify_all()
        if self._sink_started:
            self._restart_sink()

    def play(self):
        with self._cond:
            self._playing = True
            self._cond.notify_all()
        if self._has_source and self._sink is not None and not self._sink_started:
            self._sink.start(self._device)
            self._sink_started = True

    def pause(self):
        pos = self.clock_position()
        with self._cond:
            self._playing = False
        if self._sink_started and self._sink is not None:
            self._sink.stop()
            self._sink_started = False
        if pos is not None and self._has_source:
            self.seek(pos, force=True)

    def _restart_sink(self):
        if self._sink is None:
            return
        self._sink.stop()
        self._sink.start(self._device)

    def _clock_position_unlocked(self) -> float | None:
        if not self._playing or not self._has_source:
            return None
        if self._sink is None and not self._driven_externally:
            return None
        if self._eof and self._buffered == 0:
            return None
        if self._buffered == 0 and not self._eof:
            return None
        if self._consumed == 0:  # l'audio n'a pas encore démarré : ne pilote pas l'horloge
            return None
        played_pcm_sec = self._consumed / (self.SAMPLE_RATE * self.FRAME_BYTES)
        media_elapsed = max(0.0, played_pcm_sec - self.OUTPUT_LATENCY_SEC) * self._speed
        return self._base + media_elapsed

    def clock_position(self) -> float | None:
        """Temps média entendu, ou None si l'audio ne doit pas piloter l'horloge."""
        with self._cond:
            return self._clock_position_unlocked()

    # --------------------------------------------- lecture (thread audio Qt)
    def _available(self) -> int:
        return self._buffered

    def _read(self, maxlen: int) -> bytes:
        maxlen -= maxlen % self.FRAME_BYTES
        if maxlen <= 0:
            return b""
        with self._cond:
            if not self._playing or self._buffered == 0:
                return bytes(maxlen)
            out = bytearray()
            while self._chunks and len(out) < maxlen:
                chunk = self._chunks.popleft()
                need = maxlen - len(out)
                if len(chunk) > need:
                    self._chunks.appendleft(chunk[need:])
                    chunk = chunk[:need]
                out += chunk
            self._buffered -= len(out)
            self._consumed += len(out)
            self._cond.notify_all()
        if len(out) < maxlen:
            out += bytes(maxlen - len(out))
        return bytes(out)

    # ------------------------------------------------------------ thread
    def _run(self, container, stream):
        rate = self.SAMPLE_RATE
        tb = float(stream.time_base) if stream.time_base is not None else 0.0
        resampler = None
        use_fallback = False
        tempo_graph = None
        tempo_in = None
        tempo_out = None
        active_speed = 1.0
        it = None
        discard = 0
        first = False
        gen = -1
        target = 0.0

        while True:
            with self._cond:
                current_speed = self._speed
                while not self._stop:
                    if self._seek_req is not None:
                        break
                    limit = self.PREFILL_SEC if self._playing else 0.3
                    if (
                        it is not None
                        and not self._eof
                        and self._buffered < limit * rate * self.FRAME_BYTES
                    ):
                        break
                    self._cond.wait(0.03)
                if self._stop:
                    return
                req = self._seek_req
                self._seek_req = None
                gen = self._gen
                current_speed = self._speed

            try:
                if req is not None or abs(current_speed - active_speed) > 1e-6:
                    if req is not None:
                        target = req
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
                        first = True
                        discard = 0

                    resampler = av.AudioResampler(
                        format="s16", layout="stereo", rate=rate
                    )
                    use_fallback = False
                    try:
                        built = _make_atempo_graph(
                            current_speed, rate, layout="stereo", fmt="s16"
                        )
                    except Exception:
                        traceback.print_exc()
                        built = None
                        use_fallback = abs(current_speed - 1.0) > 1e-6
                    if built is not None:
                        tempo_graph, tempo_in, tempo_out = built
                    else:
                        tempo_graph = tempo_in = tempo_out = None
                    active_speed = current_speed

                frame = next(it)
                if first:
                    first = False
                    if frame.pts is not None and tb > 0:
                        raw_discard = max(0.0, (target - frame.pts * tb))
                        discard = int(round(raw_discard / max(current_speed, 1e-6) * rate))

                resampled_frames = resampler.resample(frame)
                filtered_frames: list[av.AudioFrame] = []

                if tempo_graph is not None and tempo_in is not None and tempo_out is not None:
                    try:
                        for rf in resampled_frames:
                            tempo_in.push(rf)
                            while True:
                                try:
                                    filtered_frames.append(tempo_out.pull())
                                except (av.error.BlockingIOError, av.error.EOFError):
                                    break
                    except Exception:
                        traceback.print_exc()
                        tempo_graph = tempo_in = tempo_out = None
                        use_fallback = True
                        filtered_frames = list(resampled_frames)
                else:
                    filtered_frames.extend(resampled_frames)

                pcm_parts = []
                for out_frame in filtered_frames:
                    arr = out_frame.to_ndarray()
                    pcm = np.frombuffer(arr.tobytes(), dtype=np.int16)
                    pcm = pcm[: (pcm.size // self.CHANNELS) * self.CHANNELS]
                    pcm = pcm.reshape(-1, self.CHANNELS)
                    if use_fallback:
                        pcm = _pitch_resample(pcm, current_speed)
                    if discard > 0:
                        cut = min(discard, len(pcm))
                        pcm = pcm[cut:]
                        discard -= cut
                    if len(pcm):
                        pcm_parts.append(pcm.tobytes())
            except StopIteration:
                if tempo_graph is not None and tempo_in is not None and tempo_out is not None:
                    try:
                        tempo_in.push(None)
                        flush_parts = []
                        while True:
                            try:
                                f = tempo_out.pull()
                                arr = f.to_ndarray()
                                pcm = np.frombuffer(arr.tobytes(), dtype=np.int16)
                                pcm = pcm[: (pcm.size // self.CHANNELS) * self.CHANNELS]
                                pcm = pcm.reshape(-1, self.CHANNELS)
                                if len(pcm):
                                    flush_parts.append(pcm.tobytes())
                            except (av.error.BlockingIOError, av.error.EOFError):
                                break
                        if flush_parts:
                            with self._cond:
                                if gen == self._gen:
                                    for part in flush_parts:
                                        self._chunks.append(part)
                                        self._buffered += len(part)
                    except Exception:
                        pass
                with self._cond:
                    if gen == self._gen:
                        self._eof = True
                it = None
                continue
            except av.error.FFmpegError:
                continue
            except Exception:
                it = None
                continue

            if not pcm_parts:
                continue
            with self._cond:
                if gen != self._gen:
                    continue
                for part in pcm_parts:
                    self._chunks.append(part)
                    self._buffered += len(part)

    def release(self):
        self.pause()
        self._close_source()
        if self._sink is not None:
            self._sink.stop()
        self._device.close()