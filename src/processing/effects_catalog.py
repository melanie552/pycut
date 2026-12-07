"""
Catalogue des effets disponibles dans PyCut.

Chaque effet déclare ses paramètres (ParamDef) : l'interface génère ses
contrôles automatiquement (curseur, case à cocher, liste) et le moteur
(effect_stack.py) sait les animer par images clés.

Le rendu se fait avec OpenCV sur une image BGR uint8. Les tailles en pixels
(rayon de flou, taille des blocs...) sont exprimées pour une image de
référence de 1080 px de haut puis mises à l'échelle : l'aperçu (image réduite)
et l'export (pleine résolution) donnent donc le même résultat visuel.
"""

from dataclasses import dataclass, field
from typing import Any, Callable

import cv2
import numpy as np

REFERENCE_HEIGHT = 1080.0

CATEGORIES: list[str] = [
    "Couleur et lumière",
    "Flou et netteté",
    "Stylisation",
    "Transformation",
    "Fondus",
]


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

    def defaults(self) -> dict[str, Any]:
        return {p.id: p.default for p in self.params}

    def param(self, param_id: str) -> ParamDef | None:
        return next((p for p in self.params if p.id == param_id), None)


def _lut(values: np.ndarray) -> np.ndarray:
    return np.clip(values, 0, 255).astype(np.uint8)


_RAMP = np.arange(256, dtype=np.float32)


def _blend(original: np.ndarray, processed: np.ndarray, amount: float) -> np.ndarray:
    """Mélange l'effet avec l'image d'origine (amount en %)."""
    a = max(0.0, min(1.0, amount / 100.0))
    if a >= 1.0:
        return processed
    if a <= 0.0:
        return original
    return cv2.addWeighted(processed, a, original, 1.0 - a, 0)


def _gray3(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)


# Couleur et lumière

def _brightness_contrast(frame, p, ctx):
    b, c = float(p["brightness"]), float(p["contrast"])
    if b == 0 and c == 0:
        return frame
    c255 = c * 2.55
    factor = (259.0 * (c255 + 255.0)) / (255.0 * (259.0 - c255))
    return cv2.LUT(frame, _lut(factor * (_RAMP - 128.0) + 128.0 + b * 1.28))


def _exposure(frame, p, ctx):
    stops, gamma = float(p["exposure"]), float(p["gamma"])
    if stops == 0 and gamma == 1.0:
        return frame
    x = np.clip(_RAMP / 255.0 * (2.0 ** stops), 0.0, 1.0)
    return cv2.LUT(frame, _lut(255.0 * np.power(x, 1.0 / max(0.05, gamma))))


def _levels(frame, p, ctx):
    in_black, in_white = float(p["in_black"]), float(p["in_white"])
    out_black, out_white = float(p["out_black"]), float(p["out_white"])
    gamma = float(p["gamma"])
    span = max(1.0, in_white - in_black)
    x = np.clip((_RAMP - in_black) / span, 0.0, 1.0)
    x = np.power(x, 1.0 / max(0.05, gamma))
    return cv2.LUT(frame, _lut(out_black + x * (out_white - out_black)))


def _hue_saturation(frame, p, ctx):
    hue, sat, light = float(p["hue"]), float(p["saturation"]), float(p["lightness"])
    out = frame
    if hue != 0 or sat != 100:
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        h, s, v = cv2.split(hsv)
        if hue != 0:
            shift = int(round(hue / 2.0)) % 180
            h = ((h.astype(np.int16) + shift) % 180).astype(np.uint8)
        if sat != 100:
            s = cv2.LUT(s, _lut(_RAMP * sat / 100.0))
        out = cv2.cvtColor(cv2.merge([h, s, v]), cv2.COLOR_HSV2BGR)
    if light != 0:
        if light > 0:
            lut = _RAMP + (255.0 - _RAMP) * light / 100.0
        else:
            lut = _RAMP * (1.0 + light / 100.0)
        out = cv2.LUT(out, _lut(lut))
    return out


def _white_balance(frame, p, ctx):
    t, tint = float(p["temperature"]) / 100.0, float(p["tint"]) / 100.0
    if t == 0 and tint == 0:
        return frame
    b, g, r = cv2.split(frame)
    b = cv2.LUT(b, _lut(_RAMP * (1.0 - 0.25 * t)))
    r = cv2.LUT(r, _lut(_RAMP * (1.0 + 0.25 * t)))
    g = cv2.LUT(g, _lut(_RAMP * (1.0 - 0.20 * tint)))
    return cv2.merge([b, g, r])


def _grayscale(frame, p, ctx):
    return _blend(frame, _gray3(frame), float(p["amount"]))


_SEPIA = np.array(
    [[0.131, 0.534, 0.272], [0.168, 0.686, 0.349], [0.189, 0.769, 0.393]],
    dtype=np.float32,
)


def _sepia(frame, p, ctx):
    return _blend(frame, cv2.transform(frame, _SEPIA), float(p["amount"]))


def _invert(frame, p, ctx):
    return _blend(frame, cv2.bitwise_not(frame), float(p["amount"]))


# Flou et netteté

def _gaussian_blur(frame, p, ctx):
    sigma = float(p["radius"]) * ctx.scale / 2.0
    if sigma < 0.3:
        return frame
    return cv2.GaussianBlur(frame, (0, 0), sigmaX=sigma)


def _motion_blur(frame, p, ctx):
    length = int(round(float(p["length"]) * ctx.scale))
    if length < 2:
        return frame
    size = length | 1
    kernel = np.zeros((size, size), np.float32)
    c = size // 2
    angle = np.deg2rad(float(p["angle"]))
    dx, dy = np.cos(angle) * c, np.sin(angle) * c
    cv2.line(
        kernel,
        (int(round(c - dx)), int(round(c - dy))),
        (int(round(c + dx)), int(round(c + dy))),
        1.0,
        1,
    )
    total = kernel.sum()
    if total <= 0:
        return frame
    return cv2.filter2D(frame, -1, kernel / total)


def _sharpen(frame, p, ctx):
    amount = float(p["amount"]) / 100.0
    if amount <= 0:
        return frame
    blurred = cv2.GaussianBlur(frame, (0, 0), sigmaX=max(0.3, float(p["radius"]) * ctx.scale))
    return cv2.addWeighted(frame, 1.0 + amount, blurred, -amount, 0)


def _glow(frame, p, ctx):
    intensity = float(p["intensity"]) / 100.0
    if intensity <= 0:
        return frame
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, float(p["threshold"]), 255, cv2.THRESH_BINARY)
    bright = cv2.bitwise_and(frame, frame, mask=mask)
    sigma = max(0.5, float(p["radius"]) * ctx.scale / 2.0)
    halo = cv2.GaussianBlur(bright, (0, 0), sigmaX=sigma)
    return cv2.addWeighted(frame, 1.0, halo, intensity, 0)


# Stylisation

def _edges(frame, p, ctx):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, float(p["low"]), float(p["high"]))
    mode = p["mode"]
    if mode == "inverse":
        return cv2.cvtColor(cv2.bitwise_not(edges), cv2.COLOR_GRAY2BGR)
    if mode == "overlay":
        out = frame.copy()
        out[edges > 0] = (255, 255, 255)
        return out
    return cv2.cvtColor(edges, cv2.COLOR_GRAY2BGR)


def _threshold(frame, p, ctx):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, t = cv2.threshold(gray, float(p["level"]), 255, cv2.THRESH_BINARY)
    return cv2.cvtColor(t, cv2.COLOR_GRAY2BGR)


def _posterize(frame, p, ctx):
    levels = max(2, int(p["levels"]))
    step = 255.0 / (levels - 1)
    return cv2.LUT(frame, _lut(np.floor(_RAMP / 256.0 * levels) * step))


def _pixelate(frame, p, ctx):
    block = int(round(float(p["size"]) * ctx.scale))
    if block < 2:
        return frame
    h, w = frame.shape[:2]
    small = cv2.resize(
        frame, (max(1, w // block), max(1, h // block)), interpolation=cv2.INTER_AREA
    )
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


_VIGNETTE_CACHE: dict[tuple, np.ndarray] = {}


def _vignette(frame, p, ctx):
    amount = float(p["amount"]) / 100.0
    if amount <= 0:
        return frame
    h, w = frame.shape[:2]
    size, soft = float(p["size"]), float(p["softness"])
    key = (h, w, round(amount, 3), round(size, 2), round(soft, 2))
    mask = _VIGNETTE_CACHE.get(key)
    if mask is None:
        ys, xs = np.ogrid[-1.0:1.0:h * 1j, -1.0:1.0:w * 1j]
        dist = np.sqrt(xs * xs + ys * ys) / np.sqrt(2.0)
        inner = 0.15 + 0.85 * size / 100.0
        outer = inner + 0.05 + 0.9 * soft / 100.0
        tt = np.clip((dist - inner) / (outer - inner), 0.0, 1.0)
        mask = (1.0 - amount * tt * tt * (3.0 - 2.0 * tt)).astype(np.float32)
        if len(_VIGNETTE_CACHE) > 16:
            _VIGNETTE_CACHE.clear()
        _VIGNETTE_CACHE[key] = mask
    return cv2.multiply(frame, cv2.merge([mask, mask, mask]), dtype=cv2.CV_8U)


def _grain(frame, p, ctx):
    amount = float(p["amount"])
    if amount <= 0:
        return frame
    h, w = frame.shape[:2]
    cv2.setRNGSeed(int(ctx.time * 25.0) + 1)
    noise = np.empty((h, w), np.int16)
    cv2.randn(noise, 0, amount * 0.6)
    out = cv2.add(frame.astype(np.int16), cv2.merge([noise, noise, noise]))
    return np.clip(out, 0, 255).astype(np.uint8)


_EMBOSS = np.array([[-2, -1, 0], [-1, 1, 1], [0, 1, 2]], dtype=np.float32)


def _emboss(frame, p, ctx):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    relief = cv2.filter2D(gray, cv2.CV_16S, _EMBOSS)
    relief = np.clip(relief.astype(np.int32) + 128, 0, 255).astype(np.uint8)
    return _blend(frame, cv2.cvtColor(relief, cv2.COLOR_GRAY2BGR), float(p["amount"]))


def _letterbox(frame, p, ctx):
    ratio = float(p["ratio"])
    h, w = frame.shape[:2]
    out = frame.copy()
    if w / h < ratio:  # image plus haute que le format visé : bandes horizontales
        bar = int(round((h - w / ratio) / 2.0))
        if bar > 0:
            out[:bar] = 0
            out[h - bar:] = 0
    else:  # image plus large : bandes verticales
        bar = int(round((w - h * ratio) / 2.0))
        if bar > 0:
            out[:, :bar] = 0
            out[:, w - bar:] = 0
    return out


# Transformation

def _transform(frame, p, ctx):
    zoom = float(p["zoom"]) / 100.0
    rot = float(p["rotation"])
    px, py = float(p["pos_x"]), float(p["pos_y"])
    if zoom == 1.0 and rot == 0 and px == 0 and py == 0:
        return frame
    h, w = frame.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), -rot, max(0.01, zoom))
    m[0, 2] += px / 100.0 * w
    m[1, 2] += py / 100.0 * h
    return cv2.warpAffine(
        frame, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT
    )


def _flip(frame, p, ctx):
    hz, vt = bool(p["horizontal"]), bool(p["vertical"])
    if hz and vt:
        return cv2.flip(frame, -1)
    if hz:
        return cv2.flip(frame, 1)
    if vt:
        return cv2.flip(frame, 0)
    return frame


def _crop(frame, p, ctx):
    h, w = frame.shape[:2]
    left = int(w * float(p["left"]) / 100.0)
    right = int(w * float(p["right"]) / 100.0)
    top = int(h * float(p["top"]) / 100.0)
    bottom = int(h * float(p["bottom"]) / 100.0)
    if not (left or right or top or bottom):
        return frame
    out = frame.copy()
    if left:
        out[:, :left] = 0
    if right:
        out[:, w - right:] = 0
    if top:
        out[:top] = 0
    if bottom:
        out[h - bottom:] = 0
    return out


# Fondus

def _fade(frame, p, ctx):
    fade_in, fade_out = float(p["fade_in"]), float(p["fade_out"])
    factor = 1.0
    if fade_in > 0:
        factor = min(factor, ctx.time / fade_in)
    if fade_out > 0:
        factor = min(factor, (ctx.duration - ctx.time) / fade_out)
    factor = max(0.0, min(1.0, factor))
    if factor >= 1.0:
        return frame
    color = 255 if p["color"] == "white" else 0
    solid = np.full_like(frame, color)
    return cv2.addWeighted(frame, factor, solid, 1.0 - factor, 0)


def _opacity(frame, p, ctx):
    opacity = float(p["opacity"]) / 100.0
    if opacity >= 1.0:
        return frame
    return cv2.addWeighted(frame, opacity, np.zeros_like(frame), 1.0 - opacity, 0)


def _amount(default: float = 100.0, label: str = "Intensité") -> ParamDef:
    return ParamDef("amount", label, "float", default, 0, 100, 1, 0, " %")


AVAILABLE_EFFECTS: list[EffectInfo] = [
    EffectInfo(
        "brightness_contrast", "Luminosité et contraste", "☀", "Couleur et lumière",
        "Règle la luminosité générale et l'écart entre zones claires et sombres.",
        (
            ParamDef("brightness", "Luminosité", "float", 0.0, -100, 100),
            ParamDef("contrast", "Contraste", "float", 0.0, -100, 100),
        ),
        _brightness_contrast,
    ),
    EffectInfo(
        "exposure", "Exposition", "◑", "Couleur et lumière",
        "Corrige l'exposition (en diaphragmes) et le gamma des tons moyens.",
        (
            ParamDef("exposure", "Exposition", "float", 0.0, -3, 3, 0.05, 2, " IL"),
            ParamDef("gamma", "Gamma", "float", 1.0, 0.2, 3, 0.01, 2),
        ),
        _exposure,
    ),
    EffectInfo(
        "levels", "Niveaux", "▤", "Couleur et lumière",
        "Ajuste les points noir et blanc d'entrée et de sortie, et les tons moyens.",
        (
            ParamDef("in_black", "Noir en entrée", "int", 0, 0, 254),
            ParamDef("in_white", "Blanc en entrée", "int", 255, 1, 255),
            ParamDef("gamma", "Tons moyens", "float", 1.0, 0.1, 5, 0.01, 2),
            ParamDef("out_black", "Noir en sortie", "int", 0, 0, 255),
            ParamDef("out_white", "Blanc en sortie", "int", 255, 0, 255),
        ),
        _levels,
    ),
    EffectInfo(
        "hue_saturation", "Teinte et saturation", "🎨", "Couleur et lumière",
        "Fait tourner les teintes, renforce ou retire les couleurs, éclaircit ou assombrit.",
        (
            ParamDef("hue", "Teinte", "float", 0.0, -180, 180, 1, 0, " °"),
            ParamDef("saturation", "Saturation", "float", 100.0, 0, 300, 1, 0, " %"),
            ParamDef("lightness", "Clarté", "float", 0.0, -100, 100),
        ),
        _hue_saturation,
    ),
    EffectInfo(
        "white_balance", "Balance des blancs", "🌡", "Couleur et lumière",
        "Réchauffe ou refroidit l'image (température) et corrige la dominante vert/magenta.",
        (
            ParamDef("temperature", "Température", "float", 0.0, -100, 100),
            ParamDef("tint", "Teinte", "float", 0.0, -100, 100),
        ),
        _white_balance,
    ),
    EffectInfo(
        "grayscale", "Noir et blanc", "⚫", "Couleur et lumière",
        "Convertit l'image en niveaux de gris.",
        (_amount(),),
        _grayscale,
    ),
    EffectInfo(
        "sepia", "Sépia", "🟤", "Couleur et lumière",
        "Donne un ton brun ancien à l'image.",
        (_amount(),),
        _sepia,
    ),
    EffectInfo(
        "invert", "Négatif", "◐", "Couleur et lumière",
        "Inverse les couleurs de l'image.",
        (_amount(),),
        _invert,
    ),
    EffectInfo(
        "blur", "Flou gaussien", "🌫", "Flou et netteté",
        "Floute l'image de manière homogène.",
        (ParamDef("radius", "Rayon", "float", 10.0, 0, 100, 0.5, 1, " px"),),
        _gaussian_blur,
    ),
    EffectInfo(
        "motion_blur", "Flou directionnel", "💨", "Flou et netteté",
        "Simule un mouvement rapide dans une direction.",
        (
            ParamDef("length", "Longueur", "float", 20.0, 0, 150, 1, 0, " px"),
            ParamDef("angle", "Angle", "float", 0.0, -180, 180, 1, 0, " °"),
        ),
        _motion_blur,
    ),
    EffectInfo(
        "sharpen", "Netteté", "🔍", "Flou et netteté",
        "Accentue les détails (masque flou).",
        (
            ParamDef("amount", "Quantité", "float", 50.0, 0, 300, 1, 0, " %"),
            ParamDef("radius", "Rayon", "float", 1.5, 0.3, 10, 0.1, 1, " px"),
        ),
        _sharpen,
    ),
    EffectInfo(
        "glow", "Lueur", "✨", "Flou et netteté",
        "Fait rayonner les zones lumineuses de l'image.",
        (
            ParamDef("threshold", "Seuil", "int", 180, 0, 255),
            ParamDef("radius", "Rayon", "float", 25.0, 1, 100, 1, 0, " px"),
            ParamDef("intensity", "Intensité", "float", 60.0, 0, 200, 1, 0, " %"),
        ),
        _glow,
    ),
    EffectInfo(
        "vignette", "Vignettage", "⭕", "Stylisation",
        "Assombrit les bords de l'image.",
        (
            _amount(50.0),
            ParamDef("size", "Taille", "float", 50.0, 0, 100, 1, 0, " %"),
            ParamDef("softness", "Douceur", "float", 50.0, 0, 100, 1, 0, " %"),
        ),
        _vignette,
    ),
    EffectInfo(
        "grain", "Grain film", "🎞", "Stylisation",
        "Ajoute un grain argentique animé.",
        (ParamDef("amount", "Intensité", "float", 25.0, 0, 100),),
        _grain,
        time_dependent=True,
    ),
    EffectInfo(
        "letterbox", "Bandes cinéma", "🎬", "Stylisation",
        "Ajoute des bandes noires pour un format cinéma.",
        (
            ParamDef(
                "ratio", "Format", "choice", "2.39", choices=(
                    ("2.39", "Cinémascope 2.39:1"),
                    ("2.0", "Univisium 2:1"),
                    ("1.85", "Panoramique 1.85:1"),
                    ("1.333", "Télévision 4:3"),
                    ("1.0", "Carré 1:1"),
                ),
            ),
        ),
        _letterbox,
    ),
    EffectInfo(
        "posterize", "Postérisation", "▦", "Stylisation",
        "Réduit le nombre de couleurs pour un rendu en aplats.",
        (ParamDef("levels", "Niveaux", "int", 6, 2, 32),),
        _posterize,
    ),
    EffectInfo(
        "pixelate", "Pixelisation", "🟪", "Stylisation",
        "Découpe l'image en gros pixels (mosaïque).",
        (ParamDef("size", "Taille des blocs", "float", 16.0, 1, 150, 1, 0, " px"),),
        _pixelate,
    ),
    EffectInfo(
        "edges", "Détection de contours", "✏", "Stylisation",
        "Ne garde que les contours des formes.",
        (
            ParamDef("low", "Seuil bas", "int", 100, 0, 500),
            ParamDef("high", "Seuil haut", "int", 200, 0, 500),
            ParamDef(
                "mode", "Rendu", "choice", "mask", choices=(
                    ("mask", "Blanc sur noir"),
                    ("inverse", "Noir sur blanc"),
                    ("overlay", "Sur l'image"),
                ),
            ),
        ),
        _edges,
    ),
    EffectInfo(
        "threshold", "Seuillage", "◧", "Stylisation",
        "Image en noir et blanc pur selon un seuil de luminosité.",
        (ParamDef("level", "Seuil", "int", 127, 0, 255),),
        _threshold,
    ),
    EffectInfo(
        "emboss", "Relief", "🗿", "Stylisation",
        "Donne un effet gravé en relief.",
        (_amount(),),
        _emboss,
    ),
    EffectInfo(
        "transform", "Transformation", "⤢", "Transformation",
        "Déplace, met à l'échelle et fait pivoter l'image.",
        (
            ParamDef("pos_x", "Position X", "float", 0.0, -100, 100, 0.5, 1, " %"),
            ParamDef("pos_y", "Position Y", "float", 0.0, -100, 100, 0.5, 1, " %"),
            ParamDef("zoom", "Échelle", "float", 100.0, 10, 400, 1, 0, " %"),
            ParamDef("rotation", "Rotation", "float", 0.0, -360, 360, 1, 0, " °"),
        ),
        _transform,
    ),
    EffectInfo(
        "flip", "Miroir", "⇋", "Transformation",
        "Retourne l'image horizontalement et/ou verticalement.",
        (
            ParamDef("horizontal", "Horizontal", "bool", True),
            ParamDef("vertical", "Vertical", "bool", False),
        ),
        _flip,
    ),
    EffectInfo(
        "crop", "Recadrage", "⬚", "Transformation",
        "Masque les bords de l'image.",
        (
            ParamDef("left", "Gauche", "float", 0.0, 0, 50, 0.5, 1, " %"),
            ParamDef("right", "Droite", "float", 0.0, 0, 50, 0.5, 1, " %"),
            ParamDef("top", "Haut", "float", 0.0, 0, 50, 0.5, 1, " %"),
            ParamDef("bottom", "Bas", "float", 0.0, 0, 50, 0.5, 1, " %"),
        ),
        _crop,
    ),
    EffectInfo(
        "fade", "Fondu entrant / sortant", "🌓", "Fondus",
        "Fait apparaître et disparaître le clip depuis une couleur unie.",
        (
            ParamDef("fade_in", "Durée d'entrée", "float", 1.0, 0, 10, 0.05, 2, " s"),
            ParamDef("fade_out", "Durée de sortie", "float", 1.0, 0, 10, 0.05, 2, " s"),
            ParamDef(
                "color", "Couleur", "choice", "black",
                choices=(("black", "Noir"), ("white", "Blanc")),
            ),
        ),
        _fade,
        time_dependent=True,
    ),
    EffectInfo(
        "opacity", "Opacité", "◌", "Fondus",
        "Rend l'image plus ou moins transparente sur fond noir (à animer pour un fondu libre).",
        (ParamDef("opacity", "Opacité", "float", 100.0, 0, 100, 1, 0, " %"),),
        _opacity,
    ),
]

_BY_ID: dict[str, EffectInfo] = {e.id: e for e in AVAILABLE_EFFECTS}


def get_effect_info(effect_id: str) -> EffectInfo | None:
    return _BY_ID.get(effect_id)


def effects_by_category() -> list[tuple[str, list[EffectInfo]]]:
    return [
        (cat, [e for e in AVAILABLE_EFFECTS if e.category == cat]) for cat in CATEGORIES
    ]


def apply_effect(
    effect_id: str,
    frame: np.ndarray,
    params: dict | None = None,
    ctx: RenderContext | None = None,
) -> np.ndarray:
    """frame : image BGR (uint8). Retourne une image BGR.

    Sans `params`, les valeurs par défaut de l'effet sont utilisées.
    """
    info = _BY_ID.get(effect_id)
    if info is None or info.render is None:
        return frame
    values = info.defaults()
    if params:
        values.update(params)
    if ctx is None:
        ctx = RenderContext(0.0, 0.0, frame.shape[0] / REFERENCE_HEIGHT)
    return info.render(frame, values, ctx)
