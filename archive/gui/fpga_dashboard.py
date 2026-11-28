"""Interactive RISC-V DOT4 FPGA dashboard for Arty A7 USB-UART.

Protocol:
  Request  = A5 + four signed INT8 input bytes + four signed INT8 weight bytes.
  Response = 5A + status (00=success) + signed 32-bit LE result.
"""

import sys
import time
from datetime import datetime

import serial
from serial.tools import list_ports
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QPushButton, QSpinBox, QTextEdit,
    QVBoxLayout, QWidget, QScrollArea,
)

BAUD_RATE = 115200
SOFTWARE_SIM_CYCLES = 171
DOT4_SIM_CYCLES = 5


class FPGARequest(QThread):
    finished_data = Signal(object)

    def __init__(self, port, inputs, weights):
        super().__init__()
        self.port = port
        self.inputs = list(inputs)
        self.weights = list(weights)

    def run(self):
        packet = bytes([0xA5] + [v & 0xFF for v in self.inputs + self.weights])
        started = time.perf_counter()
        try:
            # Open the COM port only for the transaction; close it automatically.
            with serial.Serial(self.port, BAUD_RATE, timeout=3, write_timeout=2) as ser:
                time.sleep(0.15)
                ser.reset_input_buffer()
                ser.write(packet)
                ser.flush()
                response = ser.read(6)
            elapsed_ms = (time.perf_counter() - started) * 1000
            if len(response) != 6:
                raise RuntimeError(
                    f"UART timeout: received {len(response)} of 6 response bytes. "
                    "Check FPGA programming, COM port and USB cable."
                )
            if response[0] != 0x5A:
                raise RuntimeError(f"Unexpected response header 0x{response[0]:02X}; expected 0x5A.")
            if response[1] != 0:
                raise RuntimeError(f"FPGA reported a CPU error (status 0x{response[1]:02X}).")
            result = int.from_bytes(response[2:6], byteorder="little", signed=True)
            self.finished_data.emit({
                "ok": True, "port": self.port, "packet": packet.hex(" ").upper(),
                "response": response.hex(" ").upper(), "result": result,
                "elapsed_ms": elapsed_ms,
            })
        except (serial.SerialException, OSError, RuntimeError) as exc:
            self.finished_data.emit({
                "ok": False, "port": self.port, "packet": packet.hex(" ").upper(),
                "error": str(exc),
            })


class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RISC-V AI Processor | Arty A7 DOT4 Dashboard")
        self.resize(1030, 760)
        self.setMinimumSize(800, 620)
        self.worker = None
        self.active_expected = None
        self.active_inputs = None
        self.active_weights = None
        self.inputs = []
        self.weights = []
        self._build_ui()
        self._apply_style()
        self.refresh_ports()
        self.load_example_70()

    def _card(self, title):
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        return frame, layout

    def _build_ui(self):
        scroll_root = QWidget()
        main = QVBoxLayout(scroll_root)
        main.setContentsMargins(22, 22, 22, 22)
        main.setSpacing(15)

        title = QLabel("RISC-V AI Processor")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Arty A7-35T  •  RV32I subset + custom signed INT8 DOT4  •  USB-UART live hardware")
        subtitle.setObjectName("muted")
        main.addWidget(title)
        main.addWidget(subtitle)

        connection, conn_layout = self._card("1  FPGA communication")
        conn_row = QHBoxLayout()
        self.port_box = QComboBox()
        self.port_box.setMinimumWidth(165)
        refresh = QPushButton("Refresh ports")
        refresh.clicked.connect(self.refresh_ports)
        self.port_status = QLabel("Not tested")
        self.port_status.setObjectName("status")
        conn_row.addWidget(QLabel("Serial port:"))
        conn_row.addWidget(self.port_box)
        conn_row.addWidget(refresh)
        conn_row.addSpacing(16)
        conn_row.addWidget(QLabel("115200 baud · 8N1"))
        conn_row.addStretch()
        conn_row.addWidget(self.port_status)
        conn_layout.addLayout(conn_row)
        main.addWidget(connection)

        inputs_card, inp_layout = self._card("2  Enter four signed INT8 input values and weights")
        grid = QGridLayout()
        grid.setHorizontalSpacing(15)
        grid.setVerticalSpacing(12)
        grid.addWidget(QLabel("LANE"), 0, 0)
        grid.addWidget(QLabel("INPUT A"), 0, 1)
        grid.addWidget(QLabel("WEIGHT B"), 0, 2)
        grid.addWidget(QLabel("MULTIPLICATION"), 0, 3)
        self.lane_labels = []
        for row in range(4):
            a = QSpinBox()
            b = QSpinBox()
            for spin in (a, b):
                spin.setRange(-128, 127)
                spin.setAlignment(Qt.AlignCenter)
                spin.valueChanged.connect(self.update_expected)
            self.inputs.append(a)
            self.weights.append(b)
            product = QLabel()
            product.setObjectName("product")
            self.lane_labels.append(product)
            grid.addWidget(QLabel(f"Lane {row + 1}"), row + 1, 0)
            grid.addWidget(a, row + 1, 1)
            grid.addWidget(b, row + 1, 2)
            grid.addWidget(product, row + 1, 3)
        inp_layout.addLayout(grid)
        example_row = QHBoxLayout()
        for label, callback in (
            ("Example: 70", self.load_example_70),
            ("Example: −70", self.load_example_negative),
            ("Boundary test: 387", self.load_example_boundary),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(callback)
            example_row.addWidget(btn)
        example_row.addStretch()
        inp_layout.addLayout(example_row)
        main.addWidget(inputs_card)

        results_row = QHBoxLayout()
        results_row.setSpacing(15)
        expected_card, exp_layout = self._card("Expected result · Python")
        self.expected_value = QLabel("70")
        self.expected_value.setObjectName("bigNumber")
        exp_layout.addWidget(self.expected_value)
        results_row.addWidget(expected_card, 1)

        fpga_card, fpga_layout = self._card("Actual result · FPGA UART")
        self.fpga_value = QLabel("Not run")
        self.fpga_value.setObjectName("bigNumber")
        fpga_layout.addWidget(self.fpga_value)
        results_row.addWidget(fpga_card, 1)
        main.addLayout(results_row)

        action_card, action_layout = self._card("3  Execute and verify on real FPGA")
        action_row = QHBoxLayout()
        self.run_button = QPushButton("▶  Run DOT4 on FPGA")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self.run_on_fpga)
        self.verify_label = QLabel("AWAITING TEST")
        self.verify_label.setObjectName("verifyIdle")
        action_row.addWidget(self.run_button)
        action_row.addWidget(self.verify_label)
        action_row.addStretch()
        action_layout.addLayout(action_row)
        self.detail_label = QLabel("Enter values, choose COM5, and run. Python verifies the received hardware result independently.")
        self.detail_label.setWordWrap(True)
        self.detail_label.setObjectName("muted")
        action_layout.addWidget(self.detail_label)
        main.addWidget(action_card)

        bench_card, bench_layout = self._card("4  Verified simulation benchmark (not live hardware timing)")
        comparison = QLabel(
            "RV32I repeated-addition software: 171 simulated cycles    |    "
            "DOT4 accelerated program: 5 simulated cycles"
        )
        comparison.setWordWrap(True)
        bench_layout.addWidget(comparison)
        ratio = QLabel(f"{SOFTWARE_SIM_CYCLES / DOT4_SIM_CYCLES:.1f}×  whole-program cycle-count ratio")
        ratio.setObjectName("accent")
        bench_layout.addWidget(ratio)
        note = QLabel("The software baseline uses repeated addition. The ratio is from prior simulation, not measured FPGA runtime.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        bench_layout.addWidget(note)
        main.addWidget(bench_card)

        log_card, log_layout = self._card("5  UART transaction log")
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(125)
        self.log.setMaximumHeight(180)
        self.log.setPlaceholderText("Commands and responses will appear here")
        log_layout.addWidget(self.log)
        main.addWidget(log_card)

        main.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(scroll_root)
        self.setCentralWidget(scroll)

    def _apply_style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #0E1524; color: #E8F0F9; font-size: 13px; }
            QLabel#pageTitle { font-size: 29px; font-weight: 750; color: #F8FBFF; }
            QLabel#muted { color: #9BAFC9; }
            QLabel#cardTitle { font-size: 15px; font-weight: 700; color: #E9F4FF; }
            QFrame#card { background: #172338; border: 1px solid #2A3B53; border-radius: 12px; }
            QFrame#card QLabel { background: transparent; }
            QSpinBox, QComboBox, QTextEdit { background: #0D1A2C; border: 1px solid #3A506E;
                border-radius: 7px; padding: 8px; color: #F6FAFE; }
            QSpinBox { font-size: 16px; font-weight: 650; }
            QPushButton { background: #263852; color: #F4F8FE; border: 1px solid #3D526F;
                border-radius: 8px; padding: 10px 16px; font-weight: 650; }
            QPushButton:hover { background: #314867; }
            QPushButton:disabled { background: #1B283A; color: #697D96; }
            QPushButton#primary { background: #158B72; border-color: #21A387; font-size: 14px; }
            QPushButton#primary:hover { background: #1AA487; }
            QLabel#bigNumber { font-size: 36px; font-weight: 750; color: #56E1B6; }
            QLabel#product { color: #B9CDE7; }
            QLabel#accent { color: #56E1B6; font-size: 20px; font-weight: 750; }
            QLabel#verifyIdle { color: #A3B4CB; font-size: 16px; font-weight: 700; }
            QLabel#verifyPass { color: #53E1AD; font-size: 18px; font-weight: 750; }
            QLabel#verifyFail { color: #FF9C9C; font-size: 18px; font-weight: 750; }
            QLabel#status { color: #9BB2C9; }
        """)

    def _log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log.append(f"[{timestamp}] {message}")

    def refresh_ports(self):
        previous = self.port_box.currentText() or "COM5"
        ports = [p.device for p in list_ports.comports()]
        self.port_box.clear()
        self.port_box.addItems(ports)
        if "COM5" not in ports:
            self.port_box.addItem("COM5")
        index = self.port_box.findText(previous)
        if index < 0:
            index = self.port_box.findText("COM5")
        self.port_box.setCurrentIndex(index if index >= 0 else 0)
        self.port_status.setText("Port listed · not connected")

    def set_values(self, a, b):
        for spin, value in zip(self.inputs, a):
            spin.setValue(value)
        for spin, value in zip(self.weights, b):
            spin.setValue(value)
        self.update_expected()

    def load_example_70(self):
        self.set_values([1, 2, 3, 4], [5, 6, 7, 8])

    def load_example_negative(self):
        self.set_values([-1, 2, -3, 4], [5, -6, 7, -8])

    def load_example_boundary(self):
        self.set_values([-1, 1, 127, -128], [-2, 3, 2, -1])

    def update_expected(self):
        a = [spin.value() for spin in self.inputs]
        b = [spin.value() for spin in self.weights]
        total = sum(x*y for x, y in zip(a, b))
        self.expected_value.setText(str(total))
        for label, x, y in zip(self.lane_labels, a, b):
            label.setText(f"{x} × {y} = {x*y}")
        if self.worker is None or not self.worker.isRunning():
            self.verify_label.setText("AWAITING TEST")
            self.verify_label.setObjectName("verifyIdle")
            self.verify_label.style().unpolish(self.verify_label)
            self.verify_label.style().polish(self.verify_label)
            self.fpga_value.setText("Not run")

    def run_on_fpga(self):
        port = self.port_box.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Missing serial port", "Select a COM port first.")
            return
        a = [spin.value() for spin in self.inputs]
        b = [spin.value() for spin in self.weights]
        self.active_expected = sum(x*y for x, y in zip(a, b))
        self.active_inputs = a
        self.active_weights = b
        self.run_button.setEnabled(False)
        self.port_box.setEnabled(False)
        for spin in self.inputs + self.weights:
            spin.setEnabled(False)
        self.verify_label.setText("WORKING…")
        self.verify_label.setObjectName("verifyIdle")
        self.detail_label.setText("Sending command and waiting for FPGA UART response…")
        self.fpga_value.setText("Reading…")
        self.port_status.setText(f"Contacting {port}")
        self._log(f"Request to {port}: A={a}, B={b}")
        self.worker = FPGARequest(port, a, b)
        self.worker.finished_data.connect(self.on_response)
        self.worker.finished.connect(self.finish_request)
        self.worker.start()

    def on_response(self, data):
        self._log(f"TX: {data['packet']}")
        if not data["ok"]:
            self.fpga_value.setText("Error")
            self.verify_label.setText("COMMUNICATION ERROR")
            self.verify_label.setObjectName("verifyFail")
            self.detail_label.setText(data["error"])
            self.port_status.setText("Communication failed")
            self._log(f"ERROR: {data['error']}")
        else:
            actual = data["result"]
            expected = self.active_expected
            matches = actual == expected
            self.fpga_value.setText(str(actual))
            self.verify_label.setText("PASS · VERIFIED" if matches else "FAIL · MISMATCH")
            self.verify_label.setObjectName("verifyPass" if matches else "verifyFail")
            self.port_status.setText(f"Response received from {data['port']}")
            self.detail_label.setText(
                f"Python expected {expected}; FPGA returned {actual}. "
                f"Total serial transaction including PC/USB overhead: {data['elapsed_ms']:.1f} ms "
                "(not CPU execution time)."
            )
            self._log(f"RX: {data['response']} · FPGA={actual} · Python={expected} · {'PASS' if matches else 'FAIL'}")
        self.verify_label.style().unpolish(self.verify_label)
        self.verify_label.style().polish(self.verify_label)

    def finish_request(self):
        self.run_button.setEnabled(True)
        self.port_box.setEnabled(True)
        for spin in self.inputs + self.weights:
            spin.setEnabled(True)
        # Release references only after the QThread exits.
        self.worker.deleteLater()
        self.worker = None

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "FPGA request active", "Please let the current UART request complete before closing.")
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    window = Dashboard()
    window.show()
    sys.exit(app.exec())
