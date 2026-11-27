from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


ARROW_MATERIALS = {}


class ArrowDimensionsWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Arrow Dimensions")

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Arrow dimensions placeholder"))
        self.setLayout(layout)
