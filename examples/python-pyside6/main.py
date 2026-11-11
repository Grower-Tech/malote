import sys

from PySide6.QtWidgets import QApplication, QLabel

if "--version" in sys.argv:
    print("py-hello 0.1.0")
    sys.exit(0)

app = QApplication(sys.argv)
label = QLabel("<h2>Olá do malote</h2>Python + PySide6")
label.setWindowTitle("Olá do malote")
label.resize(480, 240)
label.show()
sys.exit(app.exec())
