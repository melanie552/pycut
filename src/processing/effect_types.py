"""
Types communs aux effets vidéo et audio (paramètres, description d'un effet).

Un effet vidéo fournit `render` (image BGR -> image BGR). Un effet audio
(domain="audio") fournit soit `audio_process` (traitement numpy, paramètres
animables), soit `audio_filters` (chaîne de filtres FFmpeg, paramètres fixes).
"""

from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np


@dataclass(frozen=True)
class ParamDef:
    id: str
    label: str
    kind: str = "float"  # float | int | bool | choice
    default: Any = 0.0
    minimum: float = 0.0
    maximum: float = 100.0
    step: float = 1.0
    decimals: int = 0
    suffix: str = ""
    choices: tuple[tuple[str, str], ...] = ()  # (valeur, libellé)

    @property
    def animatable(self) -> bool:
        return self.kind in ("float", "int")

    def clamp(self, value: Any) -> Any:
        if self.kind == "bool":
            return bool(value)
        if self.kind == "choice":
            valid = [c[0] for c in self.choices]
            return value if value in valid else self.default
        try:
            v = float(value)
        except (TypeError, ValueError):
            return self.default
        v = max(self.minimum, min(self.maximum, v))
        return int(round(v)) if self.kind == "int" else round(v, max(self.decimals, 3))


@dataclass(frozen=True)
class RenderContext:
    time: float  # secondes écoulées depuis le début du clip
    duration: float  # durée du clip sur la timeline
    scale: float  # hauteur de l'image / 1080


@dataclass(frozen=True)
class AudioContext:
    """Bloc audio à traiter : position dans le clip et fréquence d'échantillonnage."""

    time: float  # temps écoulé dans le clip au début du bloc (s)
    duration: float  # durée du clip sur la timeline (s)
    rate: int


@dataclass(frozen=True)
class EffectInfo:
    id: str
    name: str
    icon: str
    category: str
    description: str
    params: tuple[ParamDef, ...] = ()
    render: Callable[[np.ndarray, dict, RenderContext], np.ndarray] | None = field(
        default=None, compare=False, repr=False
    )
    time_dependent: bool = False  # rendu qui varie avec le temps (fondu, grain)
    domain: str = "video"  # video | audio
    # Audio, traitement numpy : (pcm float32 (n, 2), valeurs début, valeurs fin, ctx) -> pcm
    audio_process: Callable[[np.ndarray, dict, dict, AudioContext], np.ndarray] | None = field(
        default=None, compare=False, repr=False
    )
    # Audio, filtres FFmpeg : valeurs -> [(nom du filtre, options), ...]
    audio_filters: Callable[[dict], list[tuple[str, str]]] | None = field(
        default=None, compare=False, repr=False
    )

    @property
    def is_audio(self) -> bool:
        return self.domain == "audio"

    @property
    def animatable(self) -> bool:
        """Les filtres FFmpeg gardent un état interne : leurs réglages ne s'animent pas."""
        return self.audio_filters is None

    def defaults(self) -> dict[str, Any]:
        return {p.id: p.default for p in self.params}

    def param(self, param_id: str) -> ParamDef | None:
        return next((p for p in self.params if p.id == param_id), None)
