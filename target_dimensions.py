from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class TargetDimensionsWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Target Dimensions")

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Target dimensions placeholder"))
        self.setLayout(layout)
