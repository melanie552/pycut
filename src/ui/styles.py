from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

def apply_dark_purple_theme(app: QApplication):
    """Applique le thème violet sombre sur toute l'application"""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1A0C2E"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#25133E"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#2D1B4E"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#3A1F5D"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#FFFFFF"))
    app.setPalette(palette)