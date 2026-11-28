"""RISC-V DOT4 Studio — entry point.

A single-cycle RISC-V core with a 4-lane INT8 accelerator on FPGA (Digilent Arty A7-35T).

Install:  py -m pip install -r requirements.txt
Run:      py main.py
"""
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from dot4studio import theme
from dot4studio.main_window import MainWindow


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName('RISC-V DOT4 Studio')
    app.setStyle('Fusion')
    theme.MONO = theme.pick_mono()
    app.setFont(theme.font(13))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
