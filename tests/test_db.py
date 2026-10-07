"""
Script de test manuel pour la base SQLite du registre de projets.

À lancer directement (python test_db.py) pour vérifier que :
- la base se crée bien dans ~/.pycut/projects.db
- l'insertion fonctionne
- la lecture (list_recent_projects) renvoie bien les données

Une fois vérifié, lance main.py : la HomeView devrait afficher
ces projets factices dans "Projets récents".

Ce fichier est jetable : à supprimer une fois le bouton de
création/sauvegarde de projet réellement branché.
"""

import sys
from pathlib import Path

# Ajoute la racine du projet (dossier parent de tests/) au chemin de recherche
# des modules, pour que "src" soit trouvable peu importe d'où le script est lancé.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.data import init_db, create_project, list_recent_projects, delete_project
from src.data.database import DB_PATH

# Supprime la base existante pour repartir de zéro à chaque exécution du script
if DB_PATH.exists():
    DB_PATH.unlink()
    print(f"Base existante supprimée ({DB_PATH})")

init_db()

# Dossier de test portable : ~/Documents/PyCut sur Windows/Linux/Mac,
# fonctionne pour n'importe quel membre de l'équipe sans modification.
TEST_PROJECTS_DIR = Path.home() / "pycutproject" 

# Insère deux projets factices
p1 = create_project(
    name="Vacances Bretagne",
    file_path=str(TEST_PROJECTS_DIR / "vacances_bretagne.pycut"),
    thumbnail_path=str(TEST_PROJECTS_DIR / "canard.jpg"),
    duration=45.2,
)
p2 = create_project(
    name="Anniversaire soeur",
    file_path=str(TEST_PROJECTS_DIR / "anniversaire.pycut"),
    thumbnail_path=str(TEST_PROJECTS_DIR / "canardd.jpg"),
    duration=120.0,
)

print(f"Créé : {p1.name} (id={p1.id})")
print(f"Créé : {p2.name} (id={p2.id})")

print("\n--- Contenu du registre ---")
for projet in list_recent_projects():
    print(f"- {projet.name} | {projet.file_path} | maj: {projet.updated_at}")

# Décommente pour nettoyer après le test :
# delete_project(p1.id)
# delete_project(p2.id)