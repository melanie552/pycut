"""
Lecture / écriture du fichier .pycut d'un projet (JSON), et génération
de la vignette de couverture à partir de la vidéo du projet.

La base SQLite (src/data) ne garde qu'un RÉSUMÉ pour l'écran d'accueil
(nom, chemin, miniature, dates). Le détail du montage (vidéo chargée,
médias importés, pistes, clips, effets) vit ici, dans ce fichier.
"""

import json
from pathlib import Path
from typing import Any

import cv2

PROJECTS_DIR = Path.home() / "PyCut" / "projects"


def default_project_data(name: str) -> dict[str, Any]:
    """Structure d'un projet, à enrichir au fil du dev (pistes, clips, effets...).

    video_path   : la vidéo actuellement chargée dans le lecteur (ou None)
    media_files  : tous les chemins importés dans le panneau de ressources
    """
    return {
        "name": name,
        "video_path": None,
        "media_files": [],
        "tracks": [],
        "clips": [],
        "transitions": [],
        "duration": 0.0,
    }


def project_file_path(name: str) -> Path:
    """Chemin par défaut d'un nouveau projet, à partir de son nom."""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    slug = "".join(c if c.isalnum() else "_" for c in name.strip()) or "projet"
    return PROJECTS_DIR / f"{slug}.pycut"


def thumbnail_file_path(project_path: str | Path) -> Path:
    """Chemin de la vignette associée à un projet, dérivé de son .pycut
    (ex: .../vacances.pycut -> .../vacances_thumb.jpg)."""
    project_path = Path(project_path)
    return project_path.with_name(f"{project_path.stem}_thumb.jpg")


def save_project_file(file_path: str | Path, data: dict[str, Any]) -> None:
    Path(file_path).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def load_project_file(file_path: str | Path) -> dict[str, Any]:
    return json.loads(Path(file_path).read_text(encoding="utf-8"))


def generate_thumbnail(video_path: str | Path, output_path: str | Path) -> bool:
    """Extrait la première frame d'une vidéo et l'enregistre comme image
    de couverture du projet. Renvoie True si ça a marché."""
    cap = cv2.VideoCapture(str(video_path))
    success, frame = cap.read()
    cap.release()
    if not success:
        return False
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), frame)
    return True