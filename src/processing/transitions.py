"""
Transitions entre deux clips d'une même piste.

Une transition est posée sur un point de montage (fin du clip A = début du
clip B) et stockée dans le projet sous forme de dict :

    {
        "id": "...",
        "type": "dissolve",
        "duration": 1.0,          secondes
        "clip_a": "id du clip A" ou None (apparition depuis le noir),
        "clip_b": "id du clip B" ou None (disparition vers le noir),
        "easing": "linear" | "ease",
        "params": {...},
    }

Avec deux clips, la transition est centrée sur la coupe : A continue au-delà
de sa fin et B commence avant son début. Si le média n'a pas assez de marge
(poignées), la première ou dernière image est figée, comme dans DaVinci
Resolve ou Premiere. Avec un seul clip, la transition se place entièrement
dans le clip, contre son bord.
"""

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, NamedTuple

import cv2
import numpy as np

from src.processing.effects_catalog import ParamDef

EDIT_POINT_TOLERANCE = 0.05  # écart max (s) entre fin de A et début de B
MIN_TRANSITION_S = 0.1
MAX_TRANSITION_S = 10.0
DEFAULT_TRANSITION_S = 1.0
EASINGS = {"linear": "Linéaire", "ease": "Lissée"}


@dataclass(frozen=True)
class TransitionInfo:
    id: str
    name: str
    icon: str
    description: str
    params: tuple[ParamDef, ...] = ()
    render: Callable[[np.ndarray, np.ndarray, float, dict], np.ndarray] | None = field(
        default=None, compare=False, repr=False
    )

    def defaults(self) -> dict[str, Any]:
        return {p.id: p.default for p in self.params}


_DIRECTION = ParamDef(
    "direction", "Direction", "choice", "left", choices=(
        ("left", "Depuis la gauche"),
        ("right", "Depuis la droite"),
        ("top", "Depuis le haut"),
        ("bottom", "Depuis le bas"),
    ),
)


def _dissolve(a, b, p, params):
    return cv2.addWeighted(a, 1.0 - p, b, p, 0)


def _dip(a, b, p, params):
    color = np.full_like(a, 255 if params["color"] == "white" else 0)
    if p < 0.5:
        return cv2.addWeighted(a, 1.0 - 2.0 * p, color, 2.0 * p, 0)
    return cv2.addWeighted(color, 2.0 - 2.0 * p, b, 2.0 * p - 1.0, 0)


def _axis_coord(h: int, w: int, direction: str) -> np.ndarray:
    """Coordonnée 0..1 dans le sens de progression de la transition."""
    if direction in ("left", "right"):
        c = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        c = np.repeat(c, h, axis=0)
    else:
        c = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        c = np.repeat(c, w, axis=1)
    return 1.0 - c if direction in ("right", "bottom") else c


def _mix_mask(a, b, mask_b):
    m = cv2.merge([mask_b, mask_b, mask_b])
    out = a.astype(np.float32) * (1.0 - m) + b.astype(np.float32) * m
    return np.clip(out, 0, 255).astype(np.uint8)


def _wipe(a, b, p, params):
    h, w = a.shape[:2]
    soft = max(1e-3, float(params["softness"]) / 100.0)
    edge = p * (1.0 + soft) - soft
    mask_b = np.clip((edge + soft - _axis_coord(h, w, params["direction"])) / soft, 0.0, 1.0)
    return _mix_mask(a, b, mask_b)


def _shift(img, dx: int, dy: int):
    h, w = img.shape[:2]
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)


def _offsets(direction: str, w: int, h: int, amount: float) -> tuple[int, int]:
    """Décalage d'une image qui arrive depuis `direction` (amount = 1 : hors champ)."""
    return {
        "left": (-int(w * amount), 0),
        "right": (int(w * amount), 0),
        "top": (0, -int(h * amount)),
        "bottom": (0, int(h * amount)),
    }[direction]


def _slide(a, b, p, params):
    h, w = a.shape[:2]
    dx, dy = _offsets(params["direction"], w, h, 1.0 - p)
    moved = _shift(b, dx, dy)
    mask = _shift(np.full((h, w), 255, np.uint8), dx, dy)
    out = a.copy()
    out[mask > 0] = moved[mask > 0]
    return out


def _push(a, b, p, params):
    h, w = a.shape[:2]
    bx, by = _offsets(params["direction"], w, h, 1.0 - p)
    ax, ay = _offsets(params["direction"], w, h, -p)
    return cv2.add(_shift(a, ax, ay), _shift(b, bx, by))


def _zoom(img, scale: float):
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), 0, scale)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


def _cross_zoom(a, b, p, params):
    strength = float(params["strength"]) / 100.0
    za = _zoom(a, 1.0 + strength * p)
    zb = _zoom(b, 1.0 + strength * (p - 1.0) * 0.5)
    return cv2.addWeighted(za, 1.0 - p, zb, p, 0)


def _iris(a, b, p, params):
    h, w = a.shape[:2]
    ys, xs = np.ogrid[0:h, 0:w]
    dist = np.sqrt((xs - w / 2.0) ** 2 + (ys - h / 2.0) ** 2).astype(np.float32)
    max_r = float(np.hypot(w / 2.0, h / 2.0))
    soft = max(1.0, float(params["softness"]) / 100.0 * max_r * 0.5)
    radius = p * (max_r + soft)
    mask_b = np.clip((radius - dist) / soft, 0.0, 1.0)
    return _mix_mask(a, b, mask_b)


def _blur_dissolve(a, b, p, params):
    sigma = np.sin(np.pi * p) * float(params["radius"]) * a.shape[0] / 1080.0 / 2.0
    if sigma >= 0.3:
        a = cv2.GaussianBlur(a, (0, 0), sigmaX=sigma)
        b = cv2.GaussianBlur(b, (0, 0), sigmaX=sigma)
    return cv2.addWeighted(a, 1.0 - p, b, p, 0)


TRANSITIONS: list[TransitionInfo] = [
    TransitionInfo(
        "dissolve", "Fondu enchaîné", "⧓",
        "Le clip A s'efface progressivement pendant que B apparaît.",
        (), _dissolve,
    ),
    TransitionInfo(
        "dip", "Fondu à la couleur", "◐",
        "A disparaît vers une couleur unie, puis B en ressort.",
        (ParamDef("color", "Couleur", "choice", "black", choices=(("black", "Noir"), ("white", "Blanc"))),),
        _dip,
    ),
    TransitionInfo(
        "wipe", "Volet", "▶",
        "B recouvre A en balayant l'image.",
        (_DIRECTION, ParamDef("softness", "Douceur du bord", "float", 10.0, 0, 100, 1, 0, " %")),
        _wipe,
    ),
    TransitionInfo(
        "slide", "Glissement", "⇥",
        "B glisse par-dessus A.",
        (_DIRECTION,),
        _slide,
    ),
    TransitionInfo(
        "push", "Poussée", "⇉",
        "B pousse A hors de l'image.",
        (_DIRECTION,),
        _push,
    ),
    TransitionInfo(
        "iris", "Iris", "◎",
        "B apparaît dans un cercle qui s'agrandit depuis le centre.",
        (ParamDef("softness", "Douceur du bord", "float", 15.0, 0, 100, 1, 0, " %"),),
        _iris,
    ),
    TransitionInfo(
        "cross_zoom", "Zoom croisé", "⊕",
        "A zoome vers l'avant en s'effaçant, B arrive en dézoomant.",
        (ParamDef("strength", "Intensité", "float", 50.0, 0, 200, 1, 0, " %"),),
        _cross_zoom,
    ),
    TransitionInfo(
        "blur", "Fondu flou", "🌫",
        "Fondu enchaîné qui passe par un flou.",
        (ParamDef("radius", "Flou maximal", "float", 30.0, 0, 100, 1, 0, " px"),),
        _blur_dissolve,
    ),
]

_BY_ID = {t.id: t for t in TRANSITIONS}


def get_transition_info(type_id: str) -> TransitionInfo | None:
    return _BY_ID.get(type_id)


def new_transition(
    type_id: str,
    clip_a: str | None,
    clip_b: str | None,
    duration: float = DEFAULT_TRANSITION_S,
) -> dict:
    info = get_transition_info(type_id) or TRANSITIONS[0]
    return {
        "id": uuid.uuid4().hex,
        "type": info.id,
        "duration": float(duration),
        "clip_a": clip_a,
        "clip_b": clip_b,
        "easing": "linear",
        "params": info.defaults(),
    }


def set_transition_type(tr: dict, type_id: str):
    """Change le type en gardant les paramètres communs (ex. direction)."""
    info = get_transition_info(type_id)
    if info is None:
        return
    params = info.defaults()
    for key in params:
        if key in tr.get("params", {}):
            params[key] = tr["params"][key]
    tr["type"] = type_id
    tr["params"] = params


def _end(clip: dict) -> float:
    return float(clip["start_time"]) + float(clip["duration"])


def max_duration(tr: dict, clips_by_id: dict[str, dict]) -> float:
    a, b = clips_by_id.get(tr.get("clip_a")), clips_by_id.get(tr.get("clip_b"))
    if a and b:  # chaque moitié tient dans son clip, avec de la marge
        limit = min(float(a["duration"]), float(b["duration"]))
    elif a or b:
        limit = float((a or b)["duration"])
    else:
        limit = MIN_TRANSITION_S
    return max(MIN_TRANSITION_S, min(MAX_TRANSITION_S, limit))


def cut_time(tr: dict, clips_by_id: dict[str, dict]) -> float | None:
    a, b = clips_by_id.get(tr.get("clip_a")), clips_by_id.get(tr.get("clip_b"))
    if a:
        return _end(a)
    if b:
        return float(b["start_time"])
    return None


def window(tr: dict, clips_by_id: dict[str, dict]) -> tuple[float, float] | None:
    """Intervalle de timeline [début, fin] couvert par la transition."""
    a, b = clips_by_id.get(tr.get("clip_a")), clips_by_id.get(tr.get("clip_b"))
    d = float(tr.get("duration", DEFAULT_TRANSITION_S))
    if a and b:
        cut = _end(a)
        return cut - d / 2.0, cut + d / 2.0
    if a:
        return _end(a) - d, _end(a)
    if b:
        start = float(b["start_time"])
        return start, start + d
    return None


def is_valid(tr: dict, clips_by_id: dict[str, dict]) -> bool:
    a, b = clips_by_id.get(tr.get("clip_a")), clips_by_id.get(tr.get("clip_b"))
    if tr.get("clip_a") and a is None or tr.get("clip_b") and b is None:
        return False
    if a is None and b is None:
        return False
    if a and b:
        return (
            int(a["track_index"]) == int(b["track_index"])
            and abs(_end(a) - float(b["start_time"])) <= EDIT_POINT_TOLERANCE
        )
    return True


def track_of(tr: dict, clips_by_id: dict[str, dict]) -> int | None:
    clip = clips_by_id.get(tr.get("clip_a")) or clips_by_id.get(tr.get("clip_b"))
    return int(clip["track_index"]) if clip else None


class TransitionFrame(NamedTuple):
    """Ce qu'il faut au lecteur pour composer une image de transition (hashable)."""

    type: str
    progress: float
    params: tuple[tuple[str, Any], ...]
    other_path: str | None  # None : noir
    other_time: float  # temps média de l'autre clip
    other_effects: tuple  # pile résolue de l'autre clip
    driver_is_a: bool


class ActiveTransition(NamedTuple):
    transition: dict
    progress: float  # 0 = tout A, 1 = tout B (lissage appliqué)
    other: dict | None  # l'autre clip (None = noir)
    driver_is_a: bool  # le clip affiché par le lecteur est-il A ?


def find_active(
    transitions: list[dict], clips_by_id: dict[str, dict], clip: dict, t: float
) -> ActiveTransition | None:
    """Transition en cours à `t` qui concerne `clip` (le clip affiché)."""
    cid = clip.get("id")
    for tr in transitions:
        if cid not in (tr.get("clip_a"), tr.get("clip_b")):
            continue
        win = window(tr, clips_by_id)
        if win is None or not (win[0] <= t < win[1]):
            continue
        p = (t - win[0]) / max(1e-6, win[1] - win[0])
        p = max(0.0, min(1.0, p))
        if tr.get("easing") == "ease":
            p = p * p * (3.0 - 2.0 * p)
        driver_is_a = tr.get("clip_a") == cid
        other_id = tr.get("clip_b") if driver_is_a else tr.get("clip_a")
        return ActiveTransition(tr, p, clips_by_id.get(other_id), driver_is_a)
    return None


def clip_source_time(clip: dict, t: float) -> float:
    """Temps média d'un clip à `t`, y compris hors de ses bornes (poignées)."""
    return max(0.0, float(clip.get("in_point", 0.0)) + t - float(clip["start_time"]))


def blend(type_id: str, a: np.ndarray, b: np.ndarray, progress: float, params: dict) -> np.ndarray:
    info = get_transition_info(type_id)
    if info is None or info.render is None:
        return b if progress >= 0.5 else a
    values = info.defaults()
    values.update(params or {})
    try:
        return info.render(a, b, max(0.0, min(1.0, progress)), values)
    except Exception as exc:
        print(f"[transitions] {type_id} : {exc}")
        return b if progress >= 0.5 else a
