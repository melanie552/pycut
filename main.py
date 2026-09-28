import sys
from PyQt6.QtWidgets import QApplication
from src.ui.main_window import MainWindow
from src.ui.styles import apply_dark_purple_theme


def main():
  app = QApplication(sys.argv)

  # Application du thème graphique
  apply_dark_purple_theme(app)

  # Lancement de la fenêtre principale
  window = MainWindow()
  window.show()

  sys.exit(app.exec())


if __name__ == "__main__":
  main()