import threading
from collections import deque

import av
import numpy as np
from PyQt6.QtCore import QIODevice
from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices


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
    """Sortie audio PCM : décodage dans un thread, lecture en pull, et horloge audio."""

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

        # Sans périphérique de sortie : pas de sink, l'horloge murale pilote la lecture
        self._sink: QAudioSink | None = None
        self._driven_externally = False  # tests : _read appelé par un faux périphérique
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
        self._buffered = 0  # octets en attente
        self._consumed = 0  # octets réels lus par la carte son depuis le dernier seek
        self._base = 0.0  # temps média du premier octet après seek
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
        if self._sink_started:  # vide le tampon matériel pour ne pas réentendre l'ancien son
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
            self.seek(pos, force=True)  # repositionne exactement au point de pause

    def _restart_sink(self):
        if self._sink is None:
            return
        self._sink.stop()
        self._sink.start(self._device)

    def clock_position(self) -> float | None:
        """Temps média entendu, ou None si l'audio ne doit pas piloter l'horloge."""
        with self._cond:
            if not self._playing or not self._has_source:
                return None
            if self._sink is None and not self._driven_externally:
                return None
            if self._eof and self._buffered == 0:
                return None
            played = self._consumed / (self.SAMPLE_RATE * self.FRAME_BYTES)
            return self._base + max(0.0, played - self.OUTPUT_LATENCY_SEC)

    # --------------------------------------------- lecture (thread audio Qt)
    def _available(self) -> int:
        return self._buffered

    def _read(self, maxlen: int) -> bytes:
        maxlen -= maxlen % self.FRAME_BYTES
        if maxlen <= 0:
            return b""
        with self._cond:
            if not self._playing or self._buffered == 0:
                return bytes(maxlen)  # silence, non compté dans l'horloge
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
        it = None
        discard = 0
        first = False
        gen = -1
        target = 0.0

        while True:
            with self._cond:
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

            try:
                if req is not None:
                    target = req
                    if tb > 0:
                        container.seek(
                            int(target / tb), stream=stream, backward=True,
                            any_frame=False,
                        )
                    else:
                        container.seek(int(target * av.time_base))
                    resampler = av.AudioResampler(
                        format="s16", layout="stereo", rate=rate
                    )
                    it = container.decode(stream)
                    first = True
                    discard = 0

                frame = next(it)
                if first:
                    first = False
                    if frame.pts is not None and tb > 0:
                        discard = max(0, int(round((target - frame.pts * tb) * rate)))
                pcm_parts = []
                for r_frame in resampler.resample(frame):
                    arr = r_frame.to_ndarray()
                    pcm = np.frombuffer(arr.tobytes(), dtype=np.int16)
                    pcm = pcm[: (pcm.size // self.CHANNELS) * self.CHANNELS]
                    pcm = pcm.reshape(-1, self.CHANNELS)
                    if discard > 0:
                        cut = min(discard, len(pcm))
                        pcm = pcm[cut:]
                        discard -= cut
                    if len(pcm):
                        pcm_parts.append(pcm.tobytes())
            except StopIteration:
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