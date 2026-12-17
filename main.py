import locale
import sys
from PyQt6.QtWidgets import QApplication
from src.ui.main_window import MainWindow
from src.ui.styles import apply_dark_purple_theme
from src.data import init_db

def main():
  app = QApplication(sys.argv)

  # Qt applique la langue du système, y compris aux nombres (virgule décimale
  # en français). Les options des filtres FFmpeg (vitesse, effets audio) seraient
  # alors mal lues : on garde le point décimal.
  locale.setlocale(locale.LC_NUMERIC, "C")

  # Initialisation de la base de données locale (créée si absente)
  init_db()

  # Application du thème graphique
  apply_dark_purple_theme(app)

  # Lancement de la fenêtre principale
  window = MainWindow()
  window.show()

  sys.exit(app.exec())


if __name__ == "__main__":
  main()