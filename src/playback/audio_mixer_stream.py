import json
import locale
import threading
import time
import traceback
from fractions import Fraction
from collections import deque

import av
import numpy as np
from PyQt6.QtCore import QIODevice
from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

from src.playback.media_info import probe
from src.processing.audio_engine import AudioRenderer, snapshot_timeline, to_int16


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
    """Sortie audio : mixage de la timeline dans un thread, lecture en pull, tempo et horloge audio.

    Deux sources possibles.
    - La timeline (set_timeline) : toutes les pistes audibles sont mixées avec
      leurs volumes et leurs effets, en temps de timeline.
    - Un fichier seul (set_preview), pour l'aperçu depuis le panneau des médias.

    Le lecteur, lui, compte le temps dans le média du clip affiché. Le décalage
    `offset` fait le lien : temps timeline = temps lecteur + offset. Changer de
    clip pendant la lecture ne fait que changer ce décalage, le son continue
    donc sans coupure d'un clip à l'autre.
    """

    SAMPLE_RATE = 44100
    CHANNELS = 2
    FRAME_BYTES = CHANNELS * 2  # int16 stéréo
    SINK_BUFFER_SEC = 0.10
    OUTPUT_LATENCY_SEC = 0.08  # retard estimé quand la sortie n'est pas mesurable
    DEVICE_LATENCY_SEC = 0.03  # retard par défaut du serveur son (PipeWire / PulseAudio)
    MIN_LATENCY_SEC = -0.2
    MAX_LATENCY_SEC = 0.6
    PREFILL_SEC = 0.45  # court : une modification de la timeline s'entend vite
    PAUSED_PREFILL_SEC = 0.25
    BLOCK = 2048
    CONTINUITY_TOLERANCE_S = 0.15

    def __init__(self, parent=None):
        # Les options des filtres FFmpeg s'écrivent avec un point décimal
        locale.setlocale(locale.LC_NUMERIC, "C")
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
        self._volume = 1.0
        self._muted = False

        self._cond = threading.Condition()
        self._chunks: deque[bytes] = deque()
        self._buffered = 0
        self._consumed = 0
        self._base = 0.0  # temps timeline du premier octet du tampon
        self._speed = 1.0
        self._gen = 0
        self._eof = False
        self._has_source = False
        self._playing = False
        self._seek_req: float | None = None
        self._target = -1.0
        self._offset = 0.0
        self._stop = False

        self._renderer = AudioRenderer(self.SAMPLE_RATE)
        self._mode = "none"  # none | preview | timeline
        self._preview_path: str | None = None
        self._timeline: tuple | None = None
        self._timeline_sig = ""

        self._peak = [0.0, 0.0]
        self._peak_time = 0.0
        self._tempo_pts = 0
        self._silence_bytes = 0  # silence fourni à la carte depuis son démarrage
        self._device_latency = self.DEVICE_LATENCY_SEC  # compensation réglable dans le lecteur

        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # Sources

    def set_timeline(self, clips: list[dict], tracks: list[dict], transitions: list[dict] | None = None):
        """Nouvel état de la timeline (copié). Pendant la lecture, il s'entend sous ~0,5 s."""
        snapshot = snapshot_timeline(clips, tracks, transitions)
        sig = json.dumps(snapshot, sort_keys=True, default=str)
        if sig == self._timeline_sig:
            return
        self._timeline_sig = sig
        self._timeline = snapshot
        if self._mode == "timeline":
            self._renderer.set_timeline(*snapshot)
            self._refresh_paused_buffer()

    def use_timeline(self) -> bool:
        """Passe en lecture de la timeline. Renvoie True si la source a changé."""
        if self._mode == "timeline":
            return False
        self._mode = "timeline"
        self._preview_path = None
        self._renderer.set_timeline(*(self._timeline or ([], [], [])))
        with self._cond:
            self._has_source = True
        return True

    def set_preview(self, file_path: str | None) -> bool:
        """Lit un fichier seul (aperçu). Renvoie True si la source a changé."""
        if not file_path:
            self._mode = "none"
            self._renderer.set_timeline([], [], [])
            with self._cond:
                self._has_source = False
            return True
        if self._mode == "preview" and self._preview_path == file_path:
            return False
        info = probe(file_path)
        clip = {
            "id": "preview",
            "name": "preview",
            "file_path": file_path,
            "track_index": 0,
            "start_time": 0.0,
            "duration": max(info.duration, 1.0),
            "in_point": 0.0,
        }
        self._renderer.set_timeline([clip], [{"type": "audio"}], [])
        self._mode = "preview"
        self._preview_path = file_path
        self._offset = 0.0
        with self._cond:
            self._has_source = info.has_audio
        return True

    def load_source(self, file_path: str | None, seek_sec: float = 0.0):
        """Compatibilité : aperçu d'un fichier, positionné à `seek_sec`."""
        self.set_preview(file_path)
        self.seek(seek_sec, force=True)

    @property
    def mode(self) -> str:
        return self._mode

    def set_offset(self, offset: float):
        """Décalage temps timeline - temps lecteur du clip affiché (sans toucher au son)."""
        with self._cond:
            self._offset = float(offset)

    def _refresh_paused_buffer(self):
        with self._cond:
            if self._playing:
                return
            target = self._target if self._target >= 0 else self._base
            self._reset_buffer(target)
            self._seek_req = target
            self._cond.notify_all()

    def _reset_buffer(self, base: float):
        self._gen += 1
        self._chunks.clear()
        self._buffered = 0
        self._consumed = 0
        self._base = base
        self._target = base
        self._eof = False

    # Contrôle

    def set_speed(self, speed: float, at: float | None = None):
        """Change la vitesse de lecture audio (ex. 0.25, 0.5, 1.0, 1.5, 2.0, 5.0)."""
        speed = max(0.05, float(speed))
        with self._cond:
            if abs(speed - self._speed) < 1e-6:
                return
            if at is not None:
                reset_pos = float(at) + self._offset
            else:
                reset_pos = self._timeline_position_unlocked()
                if reset_pos is None:
                    reset_pos = max(0.0, self._target)
            self._speed = speed
            self._reset_buffer(reset_pos)
            self._seek_req = reset_pos
            self._cond.notify_all()
        if self._sink_started:
            self._restart_sink()

    def seek(self, seconds: float, force: bool = False):
        """Positionne le son au temps lecteur `seconds` (converti en temps timeline)."""
        with self._cond:
            target = max(0.0, float(seconds) + self._offset)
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

    def continue_at(self, seconds: float):
        """Comme seek, sauf si le son en cours est déjà à cet endroit (changement de clip)."""
        with self._cond:
            target = float(seconds) + self._offset
            pos = self._timeline_position_unlocked()
            if pos is None and self._consumed == 0 and self._seek_req is not None:
                pos = self._target
        if pos is not None and abs(pos - target) <= self.CONTINUITY_TOLERANCE_S:
            return
        self.seek(seconds, force=True)

    def play(self):
        with self._cond:
            self._playing = True
            self._cond.notify_all()
        if self._has_source and self._sink is not None and not self._sink_started:
            self._start_sink()

    def pause(self):
        pos = self.clock_position()
        with self._cond:
            self._playing = False
        if self._sink_started and self._sink is not None:
            self._sink.stop()
            self._sink_started = False
        if pos is not None and self._has_source:
            self.seek(pos, force=True)

    def is_playing(self) -> bool:
        return self._playing and self._sink_started

    def _start_sink(self):
        """Démarre la carte son : son compteur de temps joué repart de zéro avec le tampon."""
        with self._cond:
            self._silence_bytes = 0
        self._sink.start(self._device)
        self._sink_started = True
        self._apply_volume()

    def _restart_sink(self):
        if self._sink is None:
            return
        self._sink.stop()
        self._start_sink()

    # Volume d'écoute (n'agit pas sur l'export)

    def set_volume(self, volume: float):
        self._volume = max(0.0, min(1.0, float(volume)))
        self._apply_volume()

    def set_muted(self, muted: bool):
        self._muted = bool(muted)
        self._apply_volume()

    def _apply_volume(self):
        if self._sink is not None:
            self._sink.setVolume(0.0 if self._muted else self._volume)

    def set_device_latency(self, seconds: float):
        """Retard entre la carte son et le son entendu (casque Bluetooth : 0,15 à 0,25 s).

        Plus il est grand, plus l'image est retardée pour rester calée sur le son.
        """
        with self._cond:
            self._device_latency = max(self.MIN_LATENCY_SEC, min(self.MAX_LATENCY_SEC, float(seconds)))

    def device_latency(self) -> float:
        return self._device_latency

    def levels(self) -> tuple[float, float]:
        """Crêtes récentes (0..1) des canaux gauche et droit, pour le vumètre."""
        age = time.monotonic() - self._peak_time
        if not self.is_playing() or age > 0.5:
            return 0.0, 0.0
        fall = max(0.0, 1.0 - age * 2.5)
        gain = 0.0 if self._muted else self._volume
        return self._peak[0] * fall * gain, self._peak[1] * fall * gain

    # Horloge

    def _timeline_position_unlocked(self) -> float | None:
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
        bytes_per_sec = self.SAMPLE_RATE * self.FRAME_BYTES
        delivered = self._consumed / bytes_per_sec
        if self._sink is not None and self._sink_started:
            # La carte prend le son par gros paquets (jusqu'à 0,2 s d'avance) : on se fie
            # à ce qu'elle a réellement joué, moins le silence fourni faute de données.
            processed = self._sink.processedUSecs() / 1e6 - self._silence_bytes / bytes_per_sec
            played = min(delivered, max(0.0, processed - self._device_latency))
        else:
            played = max(0.0, delivered - self.OUTPUT_LATENCY_SEC)
        return self._base + played * self._speed

    def _clock_position_unlocked(self) -> float | None:
        pos = self._timeline_position_unlocked()
        return None if pos is None else pos - self._offset

    def clock_position(self) -> float | None:
        """Temps lecteur entendu, ou None si l'audio ne doit pas piloter l'horloge."""
        with self._cond:
            return self._clock_position_unlocked()

    # Lecture (thread audio Qt)

    def _available(self) -> int:
        return self._buffered

    def _read(self, maxlen: int) -> bytes:
        maxlen -= maxlen % self.FRAME_BYTES
        if maxlen <= 0:
            return b""
        with self._cond:
            if not self._playing or self._buffered == 0:
                if self._sink_started:
                    self._silence_bytes += maxlen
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
            if len(out) < maxlen:
                self._silence_bytes += maxlen - len(out)
            self._cond.notify_all()
        if out:
            pcm = np.frombuffer(bytes(out), dtype=np.int16).reshape(-1, self.CHANNELS)
            peak = np.abs(pcm.astype(np.int32)).max(axis=0) / 32768.0
            self._peak = [float(peak[0]), float(peak[1])]
            self._peak_time = time.monotonic()
        if len(out) < maxlen:
            out += bytes(maxlen - len(out))
        return bytes(out)

    # Thread de mixage

    def _run(self):
        rate = self.SAMPLE_RATE
        use_fallback = False
        tempo_graph = tempo_in = tempo_out = None
        active_speed = None
        pos = 0.0
        ready = False
        gen = -1

        while True:
            with self._cond:
                while not self._stop:
                    if self._seek_req is not None:
                        break
                    limit = self.PREFILL_SEC if self._playing else self.PAUSED_PREFILL_SEC
                    if ready and self._has_source and self._buffered < limit * rate * self.FRAME_BYTES:
                        break
                    self._cond.wait(0.03)
                if self._stop:
                    return
                req = self._seek_req
                self._seek_req = None
                gen = self._gen
                current_speed = self._speed

            try:
                if req is not None or active_speed is None or abs(current_speed - active_speed) > 1e-6:
                    if req is not None:
                        pos = req
                        self._renderer.reset()
                    ready = True
                    use_fallback = False
                    try:
                        built = _make_atempo_graph(current_speed, rate, layout="stereo", fmt="s16")
                    except Exception:
                        traceback.print_exc()
                        built = None
                        use_fallback = abs(current_speed - 1.0) > 1e-6
                    if built is not None:
                        tempo_graph, tempo_in, tempo_out = built
                    else:
                        tempo_graph = tempo_in = tempo_out = None
                    active_speed = current_speed
                    self._tempo_pts = 0

                block = to_int16(self._renderer.render(pos, self.BLOCK))
                pos += self.BLOCK / rate
                parts = self._apply_tempo(block, tempo_in, tempo_out, use_fallback, current_speed)
            except Exception:
                traceback.print_exc()
                time.sleep(0.05)
                continue

            if not parts:
                continue
            with self._cond:
                if gen != self._gen:
                    continue
                for part in parts:
                    self._chunks.append(part)
                    self._buffered += len(part)

    def _apply_tempo(self, block, tempo_in, tempo_out, use_fallback, speed) -> list[bytes]:
        if tempo_in is None or tempo_out is None:
            if use_fallback:
                block = _pitch_resample(block, speed)
            return [block.tobytes()] if len(block) else []
        frame = av.AudioFrame.from_ndarray(block.reshape(1, -1), format="s16", layout="stereo")
        frame.sample_rate = self.SAMPLE_RATE
        frame.pts = self._tempo_pts
        frame.time_base = Fraction(1, self.SAMPLE_RATE)
        self._tempo_pts += len(block)
        tempo_in.push(frame)
        parts = []
        while True:
            try:
                out = tempo_out.pull()
            except (av.error.BlockingIOError, av.error.EOFError):
                break
            pcm = np.frombuffer(out.to_ndarray().tobytes(), dtype=np.int16)
            pcm = pcm[: (pcm.size // self.CHANNELS) * self.CHANNELS]
            if pcm.size:
                parts.append(pcm.tobytes())
        return parts

    def release(self):
        self.pause()
        with self._cond:
            self._stop = True
            self._cond.notify_all()
        self._thread.join(timeout=2.0)
        if self._sink is not None:
            self._sink.stop()
        self._device.close()
