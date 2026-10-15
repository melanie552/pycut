"""
Couche d'accès aux données pour les projets (CRUD).

La vue (home_view.py) ne doit jamais appeler sqlite3 directement :
elle passe uniquement par ces fonctions. Ça isole le SQL et permet
de changer de mécanisme de stockage plus tard sans toucher à l'UI.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .database import get_connection


@dataclass
class Project:
    id: Optional[int]
    name: str
    file_path: str
    thumbnail_path: Optional[str]
    duration: Optional[float]
    created_at: str
    updated_at: str


def create_project(
    name: str,
    file_path: str,
    thumbnail_path: Optional[str] = None,
    duration: Optional[float] = None,
) -> Project:
    """Enregistre un nouveau projet dans le registre (à appeler à la création d'un projet)."""
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO projects (name, file_path, thumbnail_path, duration, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (name, file_path, thumbnail_path, duration, now, now),
        )
        conn.commit()
        return Project(cursor.lastrowid, name, file_path, thumbnail_path, duration, now, now)


def update_project(
    project_id: int,
    thumbnail_path: Optional[str] = None,
    duration: Optional[float] = None,
) -> None:
    """À appeler à chaque sauvegarde du projet, pour rafraîchir 'dernière modification'."""
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """UPDATE projects
               SET updated_at = ?,
                   thumbnail_path = COALESCE(?, thumbnail_path),
                   duration = COALESCE(?, duration)
               WHERE id = ?""",
            (now, thumbnail_path, duration, project_id),
        )
        conn.commit()


def list_recent_projects(limit: int = 20) -> list[Project]:
    """Projets triés par date de modification décroissante, pour l'écran d'accueil."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [Project(**dict(row)) for row in rows]


def delete_project(project_id: int, delete_files: bool = False) -> list[str]:
    """Retire un projet du registre.

    Si delete_files=True, supprime aussi du disque le fichier projet (.pycut)
    et la miniature (.jpg). Retourne la liste des fichiers qui n'ont pas pu
    être supprimés (fichier verrouillé, droits, ...) ; liste vide si tout s'est bien passé.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT file_path, thumbnail_path FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()

    failed: list[str] = []
    if delete_files and row:
        for path in (row["file_path"], row["thumbnail_path"]):
            if not path:
                continue
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                failed.append(path)
    return failed


def get_project_by_path(file_path: str) -> Optional[Project]:
    """Utile pour vérifier si un fichier .pycut ouvert existe déjà dans le registre."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM projects WHERE file_path = ?", (file_path,)
        ).fetchone()
        return Project(**dict(row)) if row else None