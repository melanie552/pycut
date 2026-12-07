"""
Pile d'effets d'un clip : instances, images clés, résolution et rendu.

Une instance d'effet est un dict sérialisable en JSON (stocké dans le .pycut) :

    {
        "uid": "a1b2...",            identifiant unique de l'instance
        "effect_id": "blur",         effet du catalogue
        "enabled": True,             effet actif ou contourné
        "params": {"radius": 10.0},  valeurs fixes
        "keyframes": {"radius": [[t, v], ...]},   images clés (param animé)
        "interp": {"radius": "linear"},           linear | ease | hold
    }

Les temps des images clés sont exprimés en temps MÉDIA (in_point + temps
écoulé dans le clip) : quand on coupe un clip, chaque moitié garde ses
animations au bon endroit sans recalcul.

Un clip de la timeline porte sa pile dans clip["effects"]. Un calque
d'effets (piste "effect") est un clip sans média, avec kind="adjustment",
qui applique sa pile à tout ce qui est affiché en dessous.
"""

import copy
import json
import uuid
from bisect import bisect_right
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from src.processing.effects_catalog import (
    REFERENCE_HEIGHT,
    RenderContext,
    get_effect_info,
)

KEYFRAME_EPSILON = 1.0 / 60.0  # deux images clés plus proches sont confondues
INTERPOLATIONS = {"linear": "Linéaire", "ease": "Lissée", "hold": "Constante"}


class ResolvedEffect(NamedTuple):
    """Effet prêt à être rendu à un instant donné (hashable : comparable entre deux ticks)."""

    effect_id: str
    params: tuple[tuple[str, Any], ...]
    time: float
    duration: float


# Instances

def new_instance(effect_id: str, params: dict | None = None) -> dict:
    info = get_effect_info(effect_id)
    values = info.defaults() if info else {}
    if params:
        values.update(params)
    return {
        "uid": uuid.uuid4().hex,
        "effect_id": effect_id,
        "enabled": True,
        "params": values,
        "keyframes": {},
        "interp": {},
    }


def clone_instance(instance: dict) -> dict:
    dup = copy.deepcopy(instance)
    dup["uid"] = uuid.uuid4().hex
    return dup


def normalize_instance(raw: Any) -> dict | None:
    """Accepte l'ancien format (simple identifiant) et complète les champs manquants."""
    if isinstance(raw, str):
        return new_instance(raw) if get_effect_info(raw) else None
    if not isinstance(raw, dict) or not raw.get("effect_id"):
        return None
    inst = new_instance(raw["effect_id"])
    inst["uid"] = raw.get("uid") or inst["uid"]
    inst["enabled"] = bool(raw.get("enabled", True))
    info = get_effect_info(raw["effect_id"])
    for pid, value in (raw.get("params") or {}).items():
        pdef = info.param(pid) if info else None
        inst["params"][pid] = pdef.clamp(value) if pdef else value
    for pid, keys in (raw.get("keyframes") or {}).items():
        cleaned = sorted(
            [float(k[0]), k[1]] for k in keys if isinstance(k, (list, tuple)) and len(k) >= 2
        )
        if cleaned:
            inst["keyframes"][pid] = cleaned
    inst["interp"] = dict(raw.get("interp") or {})
    return inst


def normalize_effects(effects: Any) -> list[dict]:
    out = []
    for raw in effects or []:
        inst = normalize_instance(raw)
        if inst is not None:
            out.append(inst)
    return out


def is_adjustment_clip(clip: dict) -> bool:
    return clip.get("kind") == "adjustment" or "effect_id" in clip


def normalize_clip(clip: dict) -> dict:
    """Met un clip chargé d'un ancien projet au format courant (en place)."""
    legacy_effect = clip.pop("effect_id", None)
    if legacy_effect is not None:
        clip["kind"] = "adjustment"
        if not clip.get("effects"):
            clip["effects"] = [legacy_effect]
    clip["effects"] = normalize_effects(clip.get("effects"))
    return clip


# Images clés

def is_animated(instance: dict, param_id: str) -> bool:
    return bool(instance.get("keyframes", {}).get(param_id))


def _ease(x: float) -> float:
    return x * x * (3.0 - 2.0 * x)


def value_at(instance: dict, param_id: str, media_time: float) -> Any:
    keys = instance.get("keyframes", {}).get(param_id)
    if not keys:
        return instance.get("params", {}).get(param_id)
    if media_time <= keys[0][0]:
        return keys[0][1]
    if media_time >= keys[-1][0]:
        return keys[-1][1]
    idx = bisect_right([k[0] for k in keys], media_time)
    (t0, v0), (t1, v1) = keys[idx - 1][:2], keys[idx][:2]
    mode = instance.get("interp", {}).get(param_id, "linear")
    if mode == "hold" or not isinstance(v0, (int, float)) or isinstance(v0, bool):
        return v0
    x = (media_time - t0) / max(1e-9, t1 - t0)
    if mode == "ease":
        x = _ease(x)
    value = v0 + (v1 - v0) * x
    return int(round(value)) if isinstance(v0, int) and isinstance(v1, int) else value


def keyframe_index_at(instance: dict, param_id: str, media_time: float) -> int:
    for i, k in enumerate(instance.get("keyframes", {}).get(param_id, [])):
        if abs(k[0] - media_time) <= KEYFRAME_EPSILON:
            return i
    return -1


def set_keyframe(instance: dict, param_id: str, media_time: float, value: Any):
    keys = instance.setdefault("keyframes", {}).setdefault(param_id, [])
    idx = keyframe_index_at(instance, param_id, media_time)
    if idx >= 0:
        keys[idx][1] = value
    else:
        keys.append([round(float(media_time), 4), value])
        keys.sort(key=lambda k: k[0])


def remove_keyframe(instance: dict, param_id: str, media_time: float) -> bool:
    keys = instance.get("keyframes", {}).get(param_id)
    idx = keyframe_index_at(instance, param_id, media_time)
    if idx < 0 or not keys:
        return False
    removed = keys.pop(idx)
    if not keys:
        # Dernière image clé supprimée : le paramètre redevient fixe à cette valeur
        instance["keyframes"].pop(param_id, None)
        instance["params"][param_id] = removed[1]
    return True


def set_animated(instance: dict, param_id: str, animated: bool, media_time: float):
    """Active le chronomètre (première image clé à `media_time`) ou fige le paramètre."""
    if animated:
        if not is_animated(instance, param_id):
            set_keyframe(instance, param_id, media_time, instance["params"].get(param_id))
    else:
        current = value_at(instance, param_id, media_time)
        instance.get("keyframes", {}).pop(param_id, None)
        instance["params"][param_id] = current


def keyframe_times(instance: dict, param_id: str | None = None) -> list[float]:
    kf = instance.get("keyframes", {})
    ids = [param_id] if param_id else list(kf)
    return sorted({k[0] for pid in ids for k in kf.get(pid, [])})


def stack_keyframe_times(effects: list[dict]) -> list[float]:
    return sorted({t for inst in effects for t in keyframe_times(inst)})


# Résolution et rendu

def clip_media_time(clip: dict, timeline_time: float) -> tuple[float, float]:
    """Renvoie (temps média, temps écoulé dans le clip) pour un temps de timeline."""
    duration = float(clip.get("duration", 0.0))
    local = min(max(0.0, timeline_time - float(clip.get("start_time", 0.0))), duration)
    return float(clip.get("in_point", 0.0)) + local, local


def resolve(
    effects: list[dict], media_time: float, local_time: float, duration: float
) -> list[ResolvedEffect]:
    out: list[ResolvedEffect] = []
    for inst in effects or []:
        if not inst.get("enabled", True):
            continue
        info = get_effect_info(inst.get("effect_id", ""))
        if info is None or info.render is None:
            continue
        params = tuple(
            (p.id, p.clamp(value_at(inst, p.id, media_time))) for p in info.params
        )
        # Le temps n'entre dans la clé que si le rendu en dépend : en pause,
        # une pile inchangée n'est ainsi jamais recalculée.
        t = round(local_time, 3) if info.time_dependent else -1.0
        d = round(duration, 3) if info.time_dependent else -1.0
        out.append(ResolvedEffect(info.id, params, t, d))
    return out


def resolve_clip(clip: dict, timeline_time: float) -> list[ResolvedEffect]:
    media_t, local_t = clip_media_time(clip, timeline_time)
    return resolve(clip.get("effects") or [], media_t, local_t, float(clip.get("duration", 0.0)))


def adjustment_stack(clips: list[dict], timeline_time: float) -> list[ResolvedEffect]:
    """Effets des calques actifs à `timeline_time`, du calque le plus bas au plus haut."""
    active = [
        c for c in clips
        if is_adjustment_clip(c)
        and float(c["start_time"]) <= timeline_time < float(c["start_time"]) + float(c["duration"])
    ]
    active.sort(key=lambda c: int(c.get("track_index", 0)), reverse=True)
    out: list[ResolvedEffect] = []
    for clip in active:
        out.extend(resolve_clip(clip, timeline_time))
    return out


def render(frame: np.ndarray, resolved: list[ResolvedEffect]) -> np.ndarray:
    """Applique une pile résolue à une image BGR uint8."""
    if not resolved:
        return frame
    scale = frame.shape[0] / REFERENCE_HEIGHT
    for eff in resolved:
        info = get_effect_info(eff.effect_id)
        if info is None or info.render is None:
            continue
        ctx = RenderContext(max(0.0, eff.time), max(0.0, eff.duration), scale)
        try:
            frame = info.render(frame, dict(eff.params), ctx)
        except Exception as exc:  # un effet défaillant ne doit pas casser la lecture
            print(f"[effects] {eff.effect_id} : {exc}")
    return frame


# Presse-papiers d'effets (copier / coller entre clips)

class _EffectsClipboard:
    def __init__(self):
        self._effects: list[dict] = []

    def copy(self, effects: list[dict]):
        self._effects = copy.deepcopy(effects)

    def has_content(self) -> bool:
        return bool(self._effects)

    def paste(self) -> list[dict]:
        return [clone_instance(e) for e in self._effects]


EFFECTS_CLIPBOARD = _EffectsClipboard()


# Préréglages

PRESETS_FILE = Path.home() / "PyCut" / "presets" / "effets.json"

BUILTIN_PRESETS: dict[str, list[tuple[str, dict]]] = {
    "Cinématique": [
        ("white_balance", {"temperature": 18.0, "tint": -6.0}),
        ("brightness_contrast", {"brightness": -4.0, "contrast": 22.0}),
        ("hue_saturation", {"saturation": 85.0}),
        ("vignette", {"amount": 40.0, "size": 55.0, "softness": 60.0}),
        ("letterbox", {"ratio": "2.39"}),
    ],
    "Vintage": [
        ("sepia", {"amount": 55.0}),
        ("brightness_contrast", {"brightness": 6.0, "contrast": -12.0}),
        ("grain", {"amount": 30.0}),
        ("vignette", {"amount": 60.0, "size": 45.0, "softness": 70.0}),
    ],
    "Noir et blanc contrasté": [
        ("grayscale", {"amount": 100.0}),
        ("brightness_contrast", {"contrast": 45.0}),
        ("grain", {"amount": 12.0}),
    ],
    "Rêve": [
        ("glow", {"threshold": 150, "radius": 40.0, "intensity": 70.0}),
        ("hue_saturation", {"saturation": 120.0, "lightness": 8.0}),
        ("blur", {"radius": 1.5}),
    ],
    "Couleurs froides": [
        ("white_balance", {"temperature": -35.0}),
        ("hue_saturation", {"saturation": 90.0}),
    ],
    "Fondu au noir (1 s)": [
        ("fade", {"fade_in": 1.0, "fade_out": 1.0, "color": "black"}),
    ],
    "Son - Voix off claire": [
        ("audio_highpass", {"freq": 80.0}),
        ("audio_eq3", {"bass": -2.0, "treble": 3.0}),
        ("audio_deesser", {"intensity": 40.0}),
        ("audio_compressor", {"threshold": -20.0, "ratio": 3.0, "makeup": 4.0}),
        ("audio_limiter", {"ceiling": -1.0}),
    ],
    "Son - Voix radio": [
        ("audio_highpass", {"freq": 300.0, "steep": True}),
        ("audio_lowpass", {"freq": 3400.0, "steep": True}),
        ("audio_compressor", {"threshold": -24.0, "ratio": 6.0, "makeup": 6.0}),
        ("audio_saturation", {"drive": 8.0, "mode": "tube", "mix": 40.0, "output": -3.0}),
    ],
    "Son - Téléphone": [
        ("audio_bandpass", {"center": 1500.0, "width": 1.5}),
        ("audio_saturation", {"drive": 10.0, "mode": "hard", "mix": 30.0, "output": -3.0}),
        ("audio_mono", {"amount": 100.0}),
    ],
    "Son - Mégaphone": [
        ("audio_bandpass", {"center": 2000.0, "width": 1.2}),
        ("audio_saturation", {"drive": 24.0, "mode": "hard", "mix": 80.0, "output": -8.0}),
        ("audio_mono", {"amount": 100.0}),
    ],
    "Son - Grande salle": [
        ("audio_reverb", {"size": 80.0, "decay": 70.0, "damping": 40.0, "mix": 35.0}),
    ],
    "Son - Sous l'eau": [
        ("audio_lowpass", {"freq": 450.0, "steep": True}),
        ("audio_chorus", {"speed": 0.3, "depth": 80.0, "mix": 60.0}),
    ],
    "Son - Voix grave": [("audio_pitch", {"semitones": -4})],
    "Son - Voix aiguë": [("audio_pitch", {"semitones": 5})],
    "Son - Musique de fond": [
        ("audio_eq3", {"mid": -3.0, "mid_freq": 1500.0}),
        ("audio_gain", {"gain": -12.0}),
        ("audio_fade", {"fade_in": 2.0, "fade_out": 3.0}),
    ],
}


def _load_user_presets() -> dict[str, list[dict]]:
    try:
        data = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
        return {str(k): v for k, v in data.items() if isinstance(v, list)}
    except (OSError, ValueError):
        return {}


def list_presets() -> list[tuple[str, bool]]:
    """Liste (nom, intégré ?) des préréglages, intégrés d'abord."""
    user = sorted(_load_user_presets())
    return [(n, True) for n in BUILTIN_PRESETS] + [(n, False) for n in user if n not in BUILTIN_PRESETS]


def preset_effects(name: str) -> list[dict]:
    """Nouvelles instances (uid neufs) du préréglage `name`."""
    if name in BUILTIN_PRESETS:
        return [new_instance(eid, params) for eid, params in BUILTIN_PRESETS[name]]
    return [clone_instance(e) for e in normalize_effects(_load_user_presets().get(name))]


def save_user_preset(name: str, effects: list[dict]):
    presets = _load_user_presets()
    presets[name] = copy.deepcopy(effects)
    PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PRESETS_FILE.write_text(json.dumps(presets, indent=2, ensure_ascii=False), encoding="utf-8")


def delete_user_preset(name: str) -> bool:
    presets = _load_user_presets()
    if name not in presets:
        return False
    del presets[name]
    PRESETS_FILE.write_text(json.dumps(presets, indent=2, ensure_ascii=False), encoding="utf-8")
    return True
