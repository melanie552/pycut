"""
Catalogue des effets disponibles dans PyCut.

Chaque effet est décrit (nom, icône, texte d'aide) pour l'interface, et
appliqué par apply_effect() avec OpenCV sous le même identifiant.
"""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class EffectInfo:
    id: str
    name: str
    icon: str
    description: str


AVAILABLE_EFFECTS: list[EffectInfo] = [
    EffectInfo("grayscale", "Noir & blanc", "⚫", "Convertit l'image en niveaux de gris."),
    EffectInfo("blur", "Flou gaussien", "🌫️", "Floute l'image (intensité réglable)."),
    EffectInfo("edges", "Détection de contours", "✏️", "Ne garde que les contours des formes."),
    EffectInfo("threshold", "Seuillage", "◐", "Image en noir et blanc pur selon un seuil de luminosité."),
]


def apply_effect(effect_id: str, frame: np.ndarray) -> np.ndarray:
    """frame : image BGR (uint8). Retourne une image BGR."""
    if effect_id == "grayscale":
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    if effect_id == "blur":
        return cv2.GaussianBlur(frame, (15, 15), 0)
    if effect_id == "edges":
        e = cv2.Canny(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 100, 200)
        return cv2.cvtColor(e, cv2.COLOR_GRAY2BGR)
    if effect_id == "threshold":
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        _, t = cv2.threshold(g, 127, 255, cv2.THRESH_BINARY)
        return cv2.cvtColor(t, cv2.COLOR_GRAY2BGR)
    return frame