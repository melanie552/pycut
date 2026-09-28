# PyCut - Logiciel de montage vidéo

Projet de montage vidéo développé en Python avec PyQt6, OpenCV et MoviePy.

## Configuration de l'environnement de développement

### 1. Prérequis système (Linux / Ubuntu)

Avant de commencer, installez les dépendances système requises (FFmpeg, bibliothèques vidéo et graphiques) :

```
sudo apt update && sudo apt install -y \
    python3-dev \
    python3-pip \
    python3-venv \
    ffmpeg \
    libavcodec-dev \
    libavformat-dev \
    libavutil-dev \
    libswscale-dev \
    libavdevice-dev \
    libgl1 \
    libglx-mesa0 \
    libglib2.0-0t64

```

### 2. Cloner le projet

```
git clone git@github.com:melanie552/pycut.git
cd pycut

```

### 3. Créer et activer l'environnement virtuel

```
# Création de l'environnement local .venv
python3 -m venv .venv

# Activation
source .venv/bin/activate

```

### 4. Installer les dépendances Python

```
pip install --upgrade pip
pip install -r requirements.txt

```

## Utilisation au quotidien

* **Activer l'environnement virtuel :** `source .venv/bin/activate`

* **Désactiver l'environnement virtuel :** `deactivate`