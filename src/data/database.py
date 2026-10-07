"""
Gestion de la connexion à la base de données SQLite locale de PyCut.

Cette base ne stocke QUE le registre des projets (métadonnées pour
l'écran d'accueil : nom, chemin, miniature, dates). Le contenu détaillé
d'un projet (timeline, clips, effets) reste dans son propre fichier
.pycut (JSON), référencé ici par son chemin.
"""

import sqlite3
from pathlib import Path
from contextlib import contextmanager

# Dossier de config utilisateur (pas dans le dossier d'install de l'app,
# pour que la base survive aux mises à jour du logiciel)
DB_DIR = Path.home() / ".pycut"
DB_PATH = DB_DIR / "projects.db"


def init_db() -> None:
    """Crée le dossier et la table si besoin. À appeler une fois au démarrage (main.py)."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                file_path TEXT NOT NULL UNIQUE,
                thumbnail_path TEXT,
                duration REAL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


@contextmanager
def get_connection():
    """Context manager : ouvre une connexion SQLite et la referme proprement.

    row_factory = sqlite3.Row permet d'accéder aux colonnes par nom
    (row["name"]) et de les convertir facilement en dict.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()