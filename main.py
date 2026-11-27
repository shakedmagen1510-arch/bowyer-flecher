import sys

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arrow_dimensions import ArrowDimensionsWindow
from target_dimensions import TargetDimensionsWindow


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bowyer & Fletcher")

        self.arrow_window = ArrowDimensionsWindow()
        self.target_window = TargetDimensionsWindow()

        arrow_button = QPushButton("Arrow Dimensions")
        arrow_button.clicked.connect(self.arrow_window.show)

        target_button = QPushButton("Target Dimensions")
        target_button.clicked.connect(self.target_window.show)

        layout = QVBoxLayout()
        layout.addWidget(arrow_button)
        layout.addWidget(target_button)

        central_widget = QWidget()
        central_widget.setLayout(layout)
        self.setCentralWidget(central_widget)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
