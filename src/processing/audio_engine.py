"""
Moteur audio de la timeline : décodage, mixage des pistes et effets.

Le même moteur sert à la lecture (bloc par bloc, en temps réel) et à
l'export (rendu complet), ce que l'on entend est donc ce qui est exporté.

Réglages audio stockés dans le projet (JSON) :

    clip["audio"] = {                volume et balance propres au clip
        "params": {"volume": 0.0, "pan": 0.0},     dB, -100 (gauche) .. 100 (droite)
        "keyframes": {...}, "interp": {...},       mêmes images clés que les effets
        "muted": False,                            son du clip coupé
    }
    clip["audio_detached"] = True    le son d'une vidéo a été séparé sur une piste audio
    clip["effects"]                  les effets audio de la pile s'appliquent au son

    track["muted"], track["solo"], track["volume"] (dB)

Les fichiers sont décodés une seule fois en PCM 16 bits stéréo 44,1 kHz dans
~/PyCut/cache/audio, puis lus par np.memmap (le système garde en mémoire ce
qui sert). Le décodage se fait en tâche de fond. Tant qu'un fichier n'est pas
prêt, la lecture le traite comme du silence (l'export, lui, attend).
"""

import copy
import hashlib
import json
import os
import threading
import traceback
from collections import deque
from fractions import Fraction
from pathlib import Path
from typing import Callable

import av
import numpy as np

from src.playback.image_decoder import is_image
from src.playback.media_info import has_audio
from src.processing.audio_effects import VOLUME_MIN_DB, balance_gains, db_to_gain
from src.processing.effect_stack import is_adjustment_clip, value_at
from src.processing.effect_types import AudioContext, ParamDef
from src.processing.effects_catalog import get_effect_info
from src.processing import transitions as trx

SAMPLE_RATE = 44100
CHANNELS = 2
PEAKS_PER_SECOND = 100
CACHE_DIR = Path.home() / "PyCut" / "cache" / "audio"
PREROLL_S = 0.25  # amorce des filtres après un saut (écho, compresseur)

# Réglages propres à chaque clip (affichés en tête du panneau, animables)
# Jusqu'à +40 dB : au-delà de 0 dBFS le mixage écrête, ce qui permet de faire saturer le son
VOLUME_MAX_DB = 40.0
CLIP_VOLUME = ParamDef("volume", "Volume", "float", 0.0, VOLUME_MIN_DB, VOLUME_MAX_DB, 0.5, 1, " dB")
CLIP_PAN = ParamDef("pan", "Balance", "float", 0.0, -100.0, 100.0, 1, 0)
CLIP_AUDIO_PARAMS = (CLIP_VOLUME, CLIP_PAN)
TRACK_VOLUME = ParamDef("volume", "Volume de la piste", "float", 0.0, VOLUME_MIN_DB, VOLUME_MAX_DB, 0.5, 1, " dB")


# Réglages audio d'un clip

def default_clip_audio() -> dict:
    return {
        "params": {p.id: p.default for p in CLIP_AUDIO_PARAMS},
        "keyframes": {},
        "interp": {},
        "muted": False,
    }


def clip_audio(clip: dict) -> dict:
    """Réglages audio du clip, créés et complétés au besoin (en place)."""
    audio = clip.get("audio")
    if not isinstance(audio, dict):
        audio = default_clip_audio()
        clip["audio"] = audio
    defaults = default_clip_audio()
    for key, value in defaults.items():
        audio.setdefault(key, value)
    for p in CLIP_AUDIO_PARAMS:
        audio["params"][p.id] = p.clamp(audio["params"].get(p.id, p.default))
    return audio


def is_media_clip(clip: dict) -> bool:
    return bool(clip.get("file_path")) and not is_adjustment_clip(clip)


def clip_can_sound(clip: dict) -> bool:
    """Le clip porte-t-il du son (quel que soit son réglage) ?"""
    return is_media_clip(clip) and not is_image(clip["file_path"]) and has_audio(clip["file_path"])


def is_clip_audible(clip: dict) -> bool:
    if not clip_can_sound(clip) or clip.get("audio_detached"):
        return False
    audio = clip.get("audio")
    return not (isinstance(audio, dict) and audio.get("muted"))


MIN_PIECE_S = 0.05  # un reste de son plus court est abandonné


def link_group(clip: dict) -> str | None:
    """Groupe qui relie une vidéo à son son séparé.

    Il est recopié quand on coupe un clip : chaque morceau de la vidéo et
    chaque morceau du son restent ainsi reliés. Les projets plus anciens ne
    gardaient que `linked_to` (identifiant de la vidéo d'origine).
    """
    if clip.get("link_group"):
        return clip["link_group"]
    if clip.get("linked_to"):
        return clip["linked_to"]
    if clip.get("audio_detached"):
        return clip.get("id")
    return None


def media_range(clip: dict) -> tuple[float, float]:
    in_point = float(clip.get("in_point", 0.0))
    return in_point, in_point + float(clip["duration"])


def remaining_pieces(clip: dict, m0: float, m1: float) -> list[tuple[float, float, float]]:
    """Ce qui reste d'un clip une fois retirée la portion [m0, m1) de son média.

    Renvoie des (début sur la timeline, in_point, durée), dans l'ordre.
    """
    a0, a1 = media_range(clip)
    offset = float(clip["start_time"]) - a0  # temps timeline = temps média + offset
    pieces = []
    for p0, p1 in ((a0, min(a1, m0)), (max(a0, m1), a1)):
        if p1 - p0 >= MIN_PIECE_S:
            pieces.append((round(p0 + offset, 3), round(p0, 3), round(p1 - p0, 3)))
    return pieces


def audio_effects_of(clip: dict) -> list[dict]:
    out = []
    for inst in clip.get("effects") or []:
        if not isinstance(inst, dict) or not inst.get("enabled", True):
            continue
        info = get_effect_info(inst.get("effect_id", ""))
        if info is not None and info.is_audio:
            out.append(inst)
    return out


def track_is_audible(tracks: list[dict], index: int) -> bool:
    if not (0 <= index < len(tracks)):
        return True
    track = tracks[index]
    if track.get("type") == "effect" or track.get("muted"):
        return False
    if any(t.get("solo") for t in tracks if t.get("type") != "effect"):
        return bool(track.get("solo"))
    return True


# Cache des fichiers décodés

class AudioCache:
    """PCM décodé de chaque fichier, sur disque et lu par memmap, plus les crêtes pour la forme d'onde."""

    def __init__(self, directory: Path = CACHE_DIR):
        self._dir = directory
        self._lock = threading.Condition()
        self._pcm: dict[str, np.ndarray | None] = {}  # None : pas de son
        self._peaks: dict[str, np.ndarray] = {}
        self._queue: deque[str] = deque()
        self._busy: set[str] = set()
        self._failed: set[str] = set()
        self._listeners: list[Callable[[str], None]] = []
        self._thread: threading.Thread | None = None

    def add_listener(self, callback: Callable[[str], None]):
        """`callback(path)` est appelé (depuis le thread de décodage) quand un fichier est prêt."""
        self._listeners.append(callback)

    def is_ready(self, path: str) -> bool:
        with self._lock:
            return path in self._pcm

    def request(self, path: str):
        """Lance le décodage en tâche de fond (sans effet s'il est déjà fait ou en cours)."""
        if not path or is_image(path):
            return
        with self._lock:
            if path in self._pcm or path in self._busy or path in self._failed or path in self._queue:
                return
            self._queue.append(path)
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._worker, daemon=True)
                self._thread.start()
            self._lock.notify_all()

    def pcm(self, path: str, wait: bool = False) -> np.ndarray | None:
        """PCM int16 (n, 2) du fichier, ou None (pas de son, ou pas encore prêt si wait=False)."""
        with self._lock:
            if path in self._pcm:
                return self._pcm[path]
            if path in self._failed:
                return None
        if not wait:
            self.request(path)
            return None
        with self._lock:
            while path in self._busy:
                self._lock.wait(0.1)
            if path in self._pcm:
                return self._pcm[path]
            self._busy.add(path)
        self._load(path)
        with self._lock:
            return self._pcm.get(path)

    def peaks(self, path: str) -> np.ndarray | None:
        """Crêtes (0..1) par centième de seconde, pour dessiner la forme d'onde."""
        with self._lock:
            if path in self._peaks:
                return self._peaks[path]
        pcm = self.pcm(path)
        if pcm is None:
            return None
        hop = SAMPLE_RATE // PEAKS_PER_SECOND
        n = len(pcm) // hop
        if n <= 0:
            values = np.zeros(0, np.float32)
        else:
            block = np.abs(pcm[: n * hop].reshape(n, hop * CHANNELS).astype(np.int32))
            values = (block.max(axis=1) / 32768.0).astype(np.float32)
        with self._lock:
            self._peaks[path] = values
        return values

    def _worker(self):
        while True:
            with self._lock:
                if not self._queue:
                    self._thread = None
                    return
                path = self._queue.popleft()
                if path in self._pcm or path in self._busy:
                    continue
                self._busy.add(path)
            self._load(path)

    def _cache_file(self, path: str) -> Path:
        st = os.stat(path)
        key = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{SAMPLE_RATE}"
        return self._dir / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".pcm")

    def _load(self, path: str):
        result: np.ndarray | None = None
        failed = False
        try:
            if has_audio(path):
                target = self._cache_file(path)
                if not target.exists():
                    self._decode_to(path, target)
                if target.stat().st_size >= CHANNELS * 2:
                    result = np.memmap(target, dtype=np.int16, mode="r").reshape(-1, CHANNELS)
                else:
                    result = np.zeros((0, CHANNELS), np.int16)
        except Exception as exc:
            print(f"[audio] Décodage impossible de {path} : {exc}")
            failed = True
        with self._lock:
            self._busy.discard(path)
            if failed:
                self._failed.add(path)
            else:
                self._pcm[path] = result
            self._lock.notify_all()
        if not failed:
            try:
                self.peaks(path)  # calculées ici plutôt qu'au premier dessin (fichiers longs)
            except Exception:
                traceback.print_exc()
            for callback in list(self._listeners):
                try:
                    callback(path)
                except Exception:
                    traceback.print_exc()

    @staticmethod
    def _decode_to(path: str, target: Path):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(f".tmp{threading.get_ident()}")
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=SAMPLE_RATE)
        with av.open(path) as container, open(tmp, "wb") as out:
            stream = next(iter(container.streams.audio))
            stream.thread_type = "AUTO"
            for frame in container.decode(stream):
                for rf in resampler.resample(frame):
                    out.write(rf.to_ndarray().tobytes())
            for rf in resampler.resample(None):
                out.write(rf.to_ndarray().tobytes())
        os.replace(tmp, target)


AUDIO_CACHE = AudioCache()


def source_samples(pcm: np.ndarray | None, start: int, count: int) -> np.ndarray:
    """Échantillons [start, start+count) en float32, complétés par du silence hors du fichier."""
    out = np.zeros((count, CHANNELS), np.float32)
    if pcm is None or count <= 0:
        return out
    a, b = max(0, start), min(len(pcm), start + count)
    if b > a:
        out[a - start : b - start] = pcm[a:b].astype(np.float32) * (1.0 / 32768.0)
    return out


def clip_peak_db(clip: dict) -> float | None:
    """Crête du son source sur la portion utilisée par le clip (avant volume et effets)."""
    pcm = AUDIO_CACHE.pcm(clip.get("file_path", ""), wait=True)
    if pcm is None or not len(pcm):
        return None
    a = int(float(clip.get("in_point", 0.0)) * SAMPLE_RATE)
    b = a + int(float(clip["duration"]) * SAMPLE_RATE)
    part = pcm[max(0, a) : max(0, b)]
    if not len(part):
        return None
    peak = int(np.abs(part.astype(np.int32)).max())
    if peak <= 0:
        return None
    return 20.0 * np.log10(peak / 32768.0)


# Chaîne d'effets d'un clip

class _FilterSegment:
    """Effets FFmpeg consécutifs, réunis dans un graphe qui garde son état entre les blocs."""

    def __init__(self, specs: list[tuple[str, str]], rate: int):
        self.rate = rate
        self.fifo: deque[np.ndarray] = deque()
        self.fifo_len = 0
        self.pts = 0
        graph = av.filter.Graph()
        self.src = graph.add_abuffer(
            sample_rate=rate, format="flt", layout="stereo", time_base=Fraction(1, rate)
        )
        prev = self.src
        for name, args in specs + [("aformat", f"sample_fmts=flt:channel_layouts=stereo:sample_rates={rate}")]:
            node = graph.add(name, args)
            prev.link_to(node)
            prev = node
        self.sink = graph.add("abuffersink")
        prev.link_to(self.sink)
        graph.configure()
        self.graph = graph

    def process(self, pcm: np.ndarray) -> np.ndarray:
        n = len(pcm)
        frame = av.AudioFrame.from_ndarray(
            np.ascontiguousarray(pcm, dtype=np.float32).reshape(1, -1), format="flt", layout="stereo"
        )
        frame.sample_rate = self.rate
        frame.pts = self.pts
        frame.time_base = Fraction(1, self.rate)
        self.pts += n
        self.src.push(frame)
        while True:
            try:
                out = self.sink.pull()
            except (av.error.BlockingIOError, av.error.EOFError):
                break
            arr = np.asarray(out.to_ndarray(), dtype=np.float32).reshape(-1, CHANNELS)
            if len(arr):
                self.fifo.append(arr)
                self.fifo_len += len(arr)
        # Un filtre peut retenir quelques échantillons : la sortie est alors décalée d'autant
        result = np.zeros((n, CHANNELS), np.float32)
        take = min(n, self.fifo_len)
        pos = n - take
        while take > 0:
            chunk = self.fifo.popleft()
            if len(chunk) > take:
                self.fifo.appendleft(chunk[take:])
                chunk = chunk[:take]
            result[pos : pos + len(chunk)] = chunk
            pos += len(chunk)
            take -= len(chunk)
            self.fifo_len -= len(chunk)
        return result


def _effect_values(info, inst: dict, media_t: float) -> dict:
    return {p.id: p.clamp(value_at(inst, p.id, media_t)) for p in info.params}


def _chain_signature(effects: list[dict]) -> str:
    parts = []
    for inst in effects:
        info = get_effect_info(inst["effect_id"])
        if info.audio_filters is not None:
            parts.append((inst.get("uid"), inst["effect_id"], inst.get("params")))
        else:
            parts.append((inst.get("uid"), inst["effect_id"]))
    return json.dumps(parts, sort_keys=True, default=str)


class _ClipState:
    def __init__(self, clip: dict, effects: list[dict], rate: int):
        self.signature = _chain_signature(effects)
        self.next_t: float | None = None
        self.steps: list = []  # ("np", info, inst) ou ("ff", _FilterSegment)
        pending: list[tuple[str, str]] = []

        def flush():
            if pending:
                try:
                    self.steps.append(("ff", _FilterSegment(list(pending), rate)))
                except Exception as exc:
                    print(f"[audio] Filtres ignorés ({clip.get('name')}) : {exc}")
                pending.clear()

        for inst in effects:
            info = get_effect_info(inst["effect_id"])
            if info.audio_filters is not None:
                values = {p.id: p.clamp(inst.get("params", {}).get(p.id, p.default)) for p in info.params}
                try:
                    pending.extend(info.audio_filters(values))
                except Exception as exc:
                    print(f"[audio] {info.id} : {exc}")
            elif info.audio_process is not None:
                flush()
                self.steps.append(("np", info, inst))
        flush()

    def process(self, pcm: np.ndarray, clip: dict, local_t: float, rate: int) -> np.ndarray:
        if not self.steps:
            return pcm
        in_point = float(clip.get("in_point", 0.0))
        duration = float(clip.get("duration", 0.0))
        m0 = in_point + local_t
        m1 = m0 + len(pcm) / rate
        ctx = AudioContext(local_t, duration, rate)
        for step in self.steps:
            try:
                if step[0] == "ff":
                    pcm = step[1].process(pcm)
                else:
                    info, inst = step[1], step[2]
                    pcm = info.audio_process(
                        pcm, _effect_values(info, inst, m0), _effect_values(info, inst, m1), ctx
                    )
            except Exception as exc:
                print(f"[audio] effet ignoré : {exc}")
        return pcm


class _Source:
    """Clip audible et ce qu'il faut pour le mixer (bornes élargies par les transitions)."""

    def __init__(self, clip: dict, track_gain: float, fades: list[tuple[str, float, float, bool]]):
        self.clip = clip
        self.id = clip.get("id") or str(id(clip))
        self.start = float(clip["start_time"])
        self.end = self.start + float(clip["duration"])
        self.track_gain = track_gain
        self.fades = fades  # (sens "in"/"out", début, fin, lissé)
        self.begin = min([self.start] + [f[1] for f in fades if f[0] == "in"])
        self.finish = max([self.end] + [f[2] for f in fades if f[0] == "out"])
        self.effects = audio_effects_of(clip)
        self.audio = clip_audio(clip)


def build_sources(clips: list[dict], tracks: list[dict], transitions: list[dict]) -> list[_Source]:
    by_id = {c.get("id"): c for c in clips}
    fades: dict[str, list] = {}
    for tr in transitions or []:
        if not trx.is_valid(tr, by_id):
            continue
        win = trx.window(tr, by_id)
        if win is None:
            continue
        eased = tr.get("easing") == "ease"
        if tr.get("clip_a"):
            fades.setdefault(tr["clip_a"], []).append(("out", win[0], win[1], eased))
        if tr.get("clip_b"):
            fades.setdefault(tr["clip_b"], []).append(("in", win[0], win[1], eased))
    out = []
    for clip in clips:
        if not is_clip_audible(clip):
            continue
        idx = int(clip.get("track_index", 0))
        if not track_is_audible(tracks, idx):
            continue
        gain = 1.0
        if 0 <= idx < len(tracks):
            gain = db_to_gain(TRACK_VOLUME.clamp(tracks[idx].get("volume", 0.0)))
        if gain <= 0.0:
            continue
        out.append(_Source(clip, gain, fades.get(clip.get("id"), [])))
    return out


class AudioRenderer:
    """Mixe la timeline : render(t, n) renvoie n échantillons stéréo float32 à partir de t."""

    def __init__(self, rate: int = SAMPLE_RATE):
        self.rate = rate
        self._sources: list[_Source] = []
        self._states: dict[str, _ClipState] = {}
        self.end_time = 0.0

    def set_timeline(self, clips: list[dict], tracks: list[dict], transitions: list[dict] | None = None):
        """À appeler avec une copie des données (le rendu tourne dans un autre thread)."""
        sources = build_sources(clips, tracks, transitions or [])
        for s in sources:
            AUDIO_CACHE.request(s.clip["file_path"])
        self._sources = sources
        self.end_time = max((s.finish for s in sources), default=0.0)

    def reset(self):
        self._states.clear()

    def render(self, t0: float, n: int, wait: bool = False) -> np.ndarray:
        rate = self.rate
        mix = np.zeros((n, CHANNELS), np.float32)
        t1 = t0 + n / rate
        used: set[str] = set()
        for src in self._sources:
            a0, a1 = max(t0, src.begin), min(t1, src.finish)
            if a1 <= a0:
                continue
            i0 = int(round((a0 - t0) * rate))
            i1 = min(n, int(round((a1 - t0) * rate)))
            if i1 <= i0:
                continue
            pcm = AUDIO_CACHE.pcm(src.clip["file_path"], wait=wait)
            if pcm is None:
                continue
            used.add(src.id)
            block = self._render_source(src, pcm, t0 + i0 / rate, i1 - i0)
            mix[i0:i1] += block
        for key in list(self._states):
            if key not in used:
                del self._states[key]
        return mix

    def _render_source(self, src: _Source, pcm: np.ndarray, a0: float, m: int) -> np.ndarray:
        rate = self.rate
        clip = src.clip
        in_point = float(clip.get("in_point", 0.0))
        offset = in_point - src.start  # temps média = temps timeline + offset

        state = self._states.get(src.id)
        signature = _chain_signature(src.effects)
        if state is None or state.signature != signature or state.next_t is None or abs(state.next_t - a0) > 1.5 / rate:
            state = _ClipState(clip, src.effects, rate)
            self._states[src.id] = state
            pre_t = max(src.begin, a0 - PREROLL_S)
            pre_n = int(round((a0 - pre_t) * rate))
            if pre_n > 0 and state.steps:
                pre = source_samples(pcm, int(round((pre_t + offset) * rate)), pre_n)
                state.process(pre, clip, pre_t - src.start, rate)

        data = source_samples(pcm, int(round((a0 + offset) * rate)), m)
        data = state.process(data, clip, a0 - src.start, rate)
        state.next_t = a0 + m / rate

        # Volume et balance du clip (images clés possibles), en temps média
        audio = src.audio
        m0 = a0 + offset
        m1 = m0 + m / rate
        v0 = db_to_gain(CLIP_VOLUME.clamp(value_at(audio, "volume", m0)))
        v1 = db_to_gain(CLIP_VOLUME.clamp(value_at(audio, "volume", m1)))
        gain = np.linspace(v0, v1, m, dtype=np.float32) if v0 != v1 else np.full(m, v0, np.float32)
        gain *= src.track_gain

        times = a0 + np.arange(m, dtype=np.float64) / rate
        for direction, w0, w1, eased in src.fades:
            if w1 <= a0 or w0 >= a0 + m / rate:
                if direction == "out" and w1 <= a0:
                    gain[:] = 0.0  # au-delà du fondu de sortie
                elif direction == "in" and w0 >= a0 + m / rate:
                    gain[:] = 0.0
                continue
            p = np.clip((times - w0) / max(1e-6, w1 - w0), 0.0, 1.0)
            if eased:
                p = p * p * (3.0 - 2.0 * p)
            env = np.sin(p * np.pi / 2.0) if direction == "in" else np.cos(p * np.pi / 2.0)
            gain *= env.astype(np.float32)

        p0 = CLIP_PAN.clamp(value_at(audio, "pan", m0))
        p1 = CLIP_PAN.clamp(value_at(audio, "pan", m1))
        out = data * gain[:, None]
        if p0 or p1:
            left, right = balance_gains(np.linspace(p0, p1, m, dtype=np.float32))
            out[:, 0] *= left
            out[:, 1] *= right
        return out


def to_int16(pcm: np.ndarray) -> np.ndarray:
    return (np.clip(pcm, -1.0, 1.0) * 32767.0).astype(np.int16)


def snapshot_timeline(clips: list[dict], tracks: list[dict], transitions: list[dict] | None):
    return copy.deepcopy(list(clips)), copy.deepcopy(list(tracks)), copy.deepcopy(list(transitions or []))


def render_range(
    clips: list[dict],
    tracks: list[dict],
    transitions: list[dict] | None,
    start: float,
    duration: float,
    rate: int = SAMPLE_RATE,
    block: int = 8192,
    progress: Callable[[float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> np.ndarray | None:
    """Rendu complet (export) : PCM int16 (n, 2) de [start, start + duration), ou None si annulé."""
    renderer = AudioRenderer(rate)
    renderer.set_timeline(*snapshot_timeline(clips, tracks, transitions))
    total = max(0, int(round(duration * rate)))
    out = np.zeros((total, CHANNELS), np.int16)
    pos = 0
    while pos < total:
        if cancelled is not None and cancelled():
            return None
        n = min(block, total - pos)
        out[pos : pos + n] = to_int16(renderer.render(start + pos / rate, n, wait=True))
        pos += n
        if progress is not None:
            progress(pos / max(1, total))
    return out
