"""
Catalogue des effets disponibles dans PyCut.

Pour l'instant, simple description (nom, icône, texte d'aide) utilisée par
l'interface. Les fonctions OpenCV qui appliquent réellement chaque effet
viendront s'ajouter ici, sous le même identifiant.
"""

from dataclasses import dataclass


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