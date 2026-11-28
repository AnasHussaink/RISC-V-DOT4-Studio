"""RISC-V DOT4 | Arty A7-35T hardware console.

REAL UART protocol used by the user's FPGA RTL:
  PC -> FPGA: A5 + A0 A1 A2 A3 + B0 B1 B2 B3 (8 signed INT8 bytes)
  FPGA -> PC: 5A + status + four little-endian signed result bytes

Only actual UART response data is presented as a hardware measurement.
PC, operands and instructions shown in the datapath are a command-side model,
NOT live register readback or a hardware trace.
Requires: pip install PySide6 pyserial
"""
from __future__ import annotations

import csv
import sys
import time
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QBrush
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QMainWindow, QMessageBox, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
    QSplitter, QSizePolicy, QAbstractItemView,
)

BAUD = 115200
DARK = '#0B111C'
PANEL = '#121D2C'
PANEL2 = '#172438'
LINE = '#25354B'
FG = '#DDE9F7'
MUTED = '#8FA6C0'
GREEN = '#41D7AB'
BLUE = '#51B8F6'
AMBER = '#F3BD70'
RED = '#FF737F'


def hex32(value: int) -> str:
    return f'0x{value & 0xFFFFFFFF:08X}'


def packed(values: list[int]) -> int:
    return sum((x & 0xFF) << (8 * i) for i, x in enumerate(values))


def checksum_dot4(a: list[int], b: list[int]) -> int:
    return sum(x*y for x, y in zip(a, b))


def packet_for(a: list[int], b: list[int]) -> bytes:
    return bytes([0xA5] + [v & 0xFF for v in a + b])


def text_label(text: str, name: str = '', size: int | None = None) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    if size:
        font = lab.font()
        font.setPointSize(size)
        lab.setFont(font)
    return lab


def section_header(title: str, sub: str = '') -> QWidget:
    root = QWidget()
    row = QHBoxLayout(root)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(text_label(title, 'sectionTitle'))
    if sub:
        row.addSpacing(9)
        row.addWidget(text_label(sub, 'mutedSmall'))
    row.addStretch()
    return root


def card() -> tuple[QFrame, QVBoxLayout]:
    panel = QFrame()
    panel.setObjectName('panel')
    col = QVBoxLayout(panel)
    col.setContentsMargins(18, 16, 18, 16)
    col.setSpacing(12)
    return panel, col


class UARTTransaction(QThread):
    result_ready = Signal(object)

    def __init__(self, port: str, inputs: list[int], weights: list[int]):
        super().__init__()
        self.port, self.inputs, self.weights = port, inputs[:], weights[:]

    def run(self):
        tx = packet_for(self.inputs, self.weights)
        payload = {'port': self.port, 'tx': tx.hex(' ').upper(), 'ok': False}
        start = time.perf_counter()
        try:
            # Each run opens then releases the FTDI UART port, just like the verified script.
            with serial.Serial(self.port, BAUD, timeout=2.5, write_timeout=2.0) as ser:
                time.sleep(0.15)
                ser.reset_input_buffer()
                ser.write(tx)
                ser.flush()
                rx = ser.read(6)
            payload['rx'] = rx.hex(' ').upper()
            payload['host_roundtrip_ms'] = (time.perf_counter()-start)*1000
            if len(rx) != 6:
                raise RuntimeError(f'UART timeout: received {len(rx)}/6 bytes. Check COM port, FPGA bitstream and USB.')
            if rx[0] != 0x5A:
                raise RuntimeError(f'Invalid response header 0x{rx[0]:02X}; expected 0x5A.')
            if rx[1] != 0:
                raise RuntimeError(f'FPGA reported CPU fault (status 0x{rx[1]:02X}).')
            payload['actual'] = int.from_bytes(rx[2:6], 'little', signed=True)
            payload['ok'] = True
        except (serial.SerialException, OSError, RuntimeError) as exc:
            payload['error'] = str(exc)
            payload['host_roundtrip_ms'] = (time.perf_counter()-start)*1000
        self.result_ready.emit(payload)


class Datapath(QWidget):
    """Interpretive software schematic, not a live internal FPGA trace."""
    def __init__(self):
        super().__init__()
        self.a = [1,2,3,4]
        self.b = [5,6,7,8]
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def update_values(self, a, b):
        self.a, self.b = list(a), list(b)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        height = self.height()
        # Four parallel multiply lanes feeding one reduction tree / summation.
        left, right = 8, w-8
        mid = max(4, int((right-left-26)/4))
        for i, (a, b) in enumerate(zip(self.a, self.b)):
            x = left + i*((right-left)/4)
            rw = max(48, (right-left)/4-8)
            p.setPen(QPen(QColor(LINE), 1))
            p.setBrush(QBrush(QColor('#101C2C')))
            p.drawRoundedRect(int(x), 23, int(rw), 103, 8, 8)
            p.setPen(QColor(MUTED))
            p.setFont(QFont('Consolas', 9))
            p.drawText(int(x)+8, 42, f'LANE {i}')
            p.setPen(QColor(FG))
            p.setFont(QFont('Consolas', 11, QFont.Bold))
            p.drawText(int(x)+8, 69, f'{a} × {b}')
            p.setPen(QColor(GREEN))
            p.drawText(int(x)+8, 102, f'{a*b:+d}')
            origin_x = int(x + rw/2)
            p.setPen(QPen(QColor(BLUE), 1.6))
            p.drawLine(origin_x, 126, origin_x, 147)
            p.drawLine(origin_x, 147, w//2, 147)
        p.setPen(QPen(QColor(BLUE), 1.6))
        p.drawLine(w//2, 147, w//2, 156)
        width = 184
        rect_x = w//2-width//2
        p.setPen(QPen(QColor('#2B856D'), 1.5))
        p.setBrush(QColor('#133329'))
        p.drawRoundedRect(rect_x, 156, width, 36, 8, 8)
        p.setPen(QColor(GREEN))
        p.setFont(QFont('Consolas', 10, QFont.Bold))
        p.drawText(rect_x, 156, width, 36, Qt.AlignCenter, f'Σ  =  {checksum_dot4(self.a, self.b):+d}')
        p.end()


class Console(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('RISC-V / DOT4 | FPGA Engineering Console')
        self.setMinimumSize(1050, 760)
        self.resize(1300, 850)
        self.worker: UARTTransaction | None = None
        self.active: dict | None = None
        self.rows: list[dict] = []
        self.spins_a: list[QSpinBox] = []
        self.spins_b: list[QSpinBox] = []
        self.lane_products: list[QLabel] = []
        self._construct()
        self._style()
        self.refresh_ports()
        self.use_example([1,2,3,4], [5,6,7,8])

    def _construct(self):
        root = QWidget()
        main = QVBoxLayout(root)
        main.setContentsMargins(20, 16, 20, 16)
        main.setSpacing(13)
        self.setCentralWidget(root)

        # Branded workstation header, no decorative fake live indicators.
        h = QHBoxLayout()
        h.setSpacing(12)
        logo = QLabel('RV')
        logo.setObjectName('logo')
        logo.setFixedSize(49, 43)
        logo.setAlignment(Qt.AlignCenter)
        h.addWidget(logo)
        labels = QVBoxLayout()
        labels.setSpacing(1)
        labels.addWidget(text_label('RISC-V  /  DOT4', 'headline'))
        labels.addWidget(text_label('FPGA ENGINEERING CONSOLE   •   ARTY A7-35T   /   RV32I SUBSET   /   SIGNED INT8', 'eyebrow'))
        h.addLayout(labels)
        h.addStretch()
        self.port = QComboBox()
        self.port.setMinimumWidth(115)
        self.port.setToolTip('Select Arty USB-UART COM port')
        self.refresh = QPushButton('↻  Scan ports')
        self.refresh.clicked.connect(self.refresh_ports)
        self.run_btn = QPushButton('▶   EXECUTE ON FPGA')
        self.run_btn.setObjectName('primary')
        self.run_btn.setMinimumWidth(195)
        self.run_btn.clicked.connect(self.execute)
        h.addWidget(self.port)
        h.addWidget(self.refresh)
        h.addWidget(self.run_btn)
        main.addLayout(h)

        # Live communication status strip, only real results establish connectivity.
        strip = QFrame()
        strip.setObjectName('strip')
        sr = QHBoxLayout(strip)
        sr.setContentsMargins(13, 8, 13, 8)
        self.comm = text_label('●  NOT YET TESTED', 'neutral')
        sr.addWidget(self.comm)
        sr.addSpacing(15)
        sr.addWidget(text_label('UART 115200  •  8N1', 'monoMuted'))
        sr.addStretch()
        sr.addWidget(text_label('CORE CLOCK   50 MHz (configured)', 'monoMuted'))
        sr.addSpacing(15)
        sr.addWidget(text_label('OPCODE   0x0031028B', 'monoMuted'))
        main.addWidget(strip)

        columns = QSplitter(Qt.Horizontal)
        columns.setChildrenCollapsible(False)

        # Left: realistic compact data staging view.
        left, lc = card()
        lc.addWidget(section_header('OPERAND STAGING', '4 × INT8 × 2'))
        lc.addWidget(text_label('Edit signed values. The host packs each vector little-endian before UART transmission.', 'mutedSmall'))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        for c, label in enumerate(['LANE', 'A / DATA', 'B / WEIGHT', 'A×B / PRODUCT']):
            grid.addWidget(text_label(label, 'eyebrow'), 0, c)
        for i in range(4):
            grid.addWidget(text_label(f'[{i}]', 'monoMuted'), i+1, 0)
            a, b = QSpinBox(), QSpinBox()
            for spin in (a, b):
                spin.setRange(-128,127)
                spin.setAlignment(Qt.AlignCenter)
                spin.setFixedHeight(37)
                spin.valueChanged.connect(self.recalculate)
            self.spins_a.append(a)
            self.spins_b.append(b)
            grid.addWidget(a, i+1, 1)
            grid.addWidget(b, i+1, 2)
            product = text_label('0', 'monoValue')
            self.lane_products.append(product)
            grid.addWidget(product, i+1, 3)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 2)
        grid.setColumnStretch(3, 2)
        lc.addLayout(grid)
        ex = QHBoxLayout()
        for name, a, b in [
            ('TEST  +70', [1,2,3,4], [5,6,7,8]),
            ('SIGNED  −70', [-1,2,-3,4], [5,-6,7,-8]),
            ('LIMIT  +387', [-1,1,127,-128], [-2,3,2,-1]),
        ]:
            pb = QPushButton(name)
            pb.setObjectName('smallBtn')
            pb.clicked.connect(lambda _, a=a, b=b: self.use_example(a,b))
            ex.addWidget(pb)
        lc.addLayout(ex)
        lc.addSpacing(2)
        lc.addWidget(section_header('DATAPATH MODEL', 'calculated on host • not a live trace'))
        self.diagram = Datapath()
        lc.addWidget(self.diagram)
        lc.addStretch()
        columns.addWidget(left)

        # Right: observed FPGA data, verification, register encodings.
        right, rc = card()
        rc.addWidget(section_header('EXECUTION READOUT', 'UART response / x5'))
        self.state = text_label('AWAITING FIRST TRANSACTION', 'neutral')
        rc.addWidget(self.state)
        big = QGridLayout()
        big.setSpacing(10)
        big.addWidget(text_label('ACTUAL FPGA RESPONSE', 'eyebrow'), 0, 0)
        big.addWidget(text_label('PYTHON REFERENCE', 'eyebrow'), 0, 1)
        self.actual = text_label('—', 'readout')
        self.reference = text_label('70', 'refReadout')
        big.addWidget(self.actual, 1, 0)
        big.addWidget(self.reference, 1, 1)
        rc.addLayout(big)
        self.verdict = text_label('Press EXECUTE ON FPGA to verify', 'mutedSmall')
        self.verdict.setWordWrap(True)
        rc.addWidget(self.verdict)
        rule = QFrame()
        rule.setFrameShape(QFrame.HLine)
        rule.setObjectName('rule')
        rc.addWidget(rule)
        rc.addWidget(section_header('REGISTER / INSTRUCTION VIEW', 'command-side model'))
        regs = QGridLayout()
        regs.setHorizontalSpacing(9)
        regs.setVerticalSpacing(13)
        for r, (name, subtitle) in enumerate([
            ('x2  /  rs1', 'packed A'),
            ('x3  /  rs2', 'packed B'),
            ('x5  /  rd',  'FPGA returned'),
            ('DOT4', 'custom instruction'),
        ]):
            regs.addWidget(text_label(name, 'regName'), r, 0)
            regs.addWidget(text_label(subtitle, 'mutedSmall'), r, 1)
            v = text_label('—', 'regValue')
            regs.addWidget(v, r, 2)
            setattr(self, f'reg_{r}', v)
        regs.setColumnStretch(1, 1)
        rc.addLayout(regs)
        rc.addSpacing(8)
        self.time_stat = text_label('HOST SERIAL ROUND TRIP      —', 'monoMuted')
        self.time_stat.setToolTip('Includes Python opening COM port, USB bridge, UART, and OS scheduling. NOT CPU execution time.')
        rc.addWidget(self.time_stat)
        self.last_event = text_label('Only DOT4 result and status are returned by the current FPGA protocol.', 'mutedSmall')
        self.last_event.setWordWrap(True)
        rc.addWidget(self.last_event)
        rc.addStretch()
        columns.addWidget(right)
        columns.setSizes([650, 550])
        main.addWidget(columns, 3)

        # Bottom: engineer-facing compact console / history with tabbed details.
        lower, bc = card()
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        self.history = QTableWidget(0, 6)
        self.history.setHorizontalHeaderLabels(['TIME', 'A / 32-bit', 'B / 32-bit', 'PYTHON', 'FPGA', 'RESULT'])
        self.history.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.history.setAlternatingRowColors(True)
        self.history.verticalHeader().setVisible(False)
        self.history.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.history.setMinimumHeight(140)
        tabs.addTab(self.history, 'SESSION HISTORY')
        protocol_root = QWidget()
        proto = QVBoxLayout(protocol_root)
        proto.setContentsMargins(0, 10, 0, 0)
        self.serial_log = QTextEdit()
        self.serial_log.setReadOnly(True)
        self.serial_log.setFont(QFont('Consolas', 10))
        self.serial_log.setPlaceholderText('UART transmissions will appear here...')
        proto.addWidget(self.serial_log)
        tabs.addTab(protocol_root, 'UART / HEX MONITOR')
        bc.addWidget(tabs)
        ctl = QHBoxLayout()
        ctl.addWidget(text_label('A5 + 8 data bytes  →  5A + status + int32 LE', 'monoMuted'))
        ctl.addStretch()
        export = QPushButton('Export CSV')
        export.clicked.connect(self.export_csv)
        clear = QPushButton('Clear session')
        clear.clicked.connect(self.clear_session)
        ctl.addWidget(export)
        ctl.addWidget(clear)
        bc.addLayout(ctl)
        main.addWidget(lower, 2)

        footer = text_label(
            'FPGA READBACK: result + status only     •     x2/x3 values and lane products are host-side representations of the transmitted command     •     No live PC or internal register trace',
            'mutedSmall'
        )
        footer.setWordWrap(True)
        main.addWidget(footer)

    def _style(self):
        self.setStyleSheet(f'''
        QMainWindow, QWidget {{ background: {DARK}; color: {FG}; font-family: "Segoe UI"; font-size: 12px; }}
        QFrame#panel {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 9px; }}
        QFrame#panel > QWidget {{ background: transparent; }}
        QLabel {{ background: transparent; }}
        QLabel#logo {{ background: #174039; color: {GREEN}; border: 1px solid #286B59; border-radius: 8px; font-size: 19px; font-weight: 800; font-family: Consolas; }}
        QLabel#headline {{ font-size: 24px; font-weight: 800; letter-spacing: 0.5px; color: #EEF6FF; }}
        QLabel#eyebrow {{ font-family: Consolas; font-size: 10px; letter-spacing: 1px; color: {MUTED}; }}
        QLabel#sectionTitle {{ font-size: 14px; font-weight: 800; color: #F0F6FD; }}
        QLabel#mutedSmall {{ font-size: 11px; color: {MUTED}; }}
        QLabel#monoMuted {{ font-family: Consolas; font-size: 11px; color: {MUTED}; }}
        QLabel#monoValue {{ font-family: Consolas; font-size: 14px; font-weight: 700; color: {GREEN}; }}
        QLabel#regName {{ font-family: Consolas; color: {BLUE}; font-weight: 700; }}
        QLabel#regValue {{ font-family: Consolas; color: #EDF6FF; font-size: 13px; font-weight: 700; }}
        QLabel#readout {{ color: {GREEN}; font-size: 47px; font-family: Consolas; font-weight: 800; }}
        QLabel#refReadout {{ color: #E6EEFC; font-size: 47px; font-family: Consolas; font-weight: 800; }}
        QLabel#neutral {{ color: {MUTED}; font-family: Consolas; font-weight: 700; font-size: 12px; }}
        QLabel#ok {{ color: {GREEN}; font-family: Consolas; font-weight: 800; font-size: 13px; }}
        QLabel#error {{ color: {RED}; font-family: Consolas; font-weight: 800; font-size: 13px; }}
        QLabel#running {{ color: {AMBER}; font-family: Consolas; font-weight: 800; font-size: 13px; }}
        QFrame#strip {{ border: 1px solid {LINE}; background: #101A29; border-radius: 7px; }}
        QFrame#rule {{ color: {LINE}; background: {LINE}; max-height: 1px; border: 0px; }}
        QPushButton {{ border: 1px solid #32475E; background: #21324A; border-radius: 7px; color: {FG}; padding: 9px 13px; font-weight: 650; }}
        QPushButton:hover {{ background: #2B405C; }}
        QPushButton:disabled {{ background: #172336; color: #526782; }}
        QPushButton#primary {{ background: #14866D; border: 1px solid #26AC8B; color: #FFFFFF; padding: 11px; font-weight: 800; }}
        QPushButton#primary:hover {{ background: #199E7E; }}
        QPushButton#smallBtn {{ font-family: Consolas; font-size: 11px; padding: 7px 9px; }}
        QComboBox, QSpinBox {{ background: #0D1928; border: 1px solid #354A62; border-radius: 6px; padding: 7px; color: #E9F4FF; font-family: Consolas; font-size: 14px; font-weight: 650; }}
        QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button {{ border: 0px; width: 15px; }}
        QComboBox QAbstractItemView {{ background: #132239; color: {FG}; selection-background-color: #264B60; }}
        QTabWidget::pane {{ border: none; background: {PANEL}; }}
        QTabBar::tab {{ color: {MUTED}; padding: 8px 15px; background: #152133; border: 1px solid {LINE}; }}
        QTabBar::tab:selected {{ color: {GREEN}; background: #1D2C42; border-bottom: 2px solid {GREEN}; }}
        QTableWidget, QTextEdit {{ background: #0D1928; border: 1px solid {LINE}; border-radius: 5px; color: {FG}; font-family: Consolas; font-size: 11px; gridline-color: {LINE}; selection-background-color: #254662; }}
        QTableWidget::item {{ padding: 4px; }}
        QHeaderView::section {{ background: #1A2A3E; color: {MUTED}; border: 0px; border-bottom: 1px solid {LINE}; padding: 8px; font-family: Consolas; font-weight: 700; }}
        QSplitter::handle {{ background: {DARK}; width: 10px; }}
        ''')

    def _label_state(self, widget: QLabel, msg: str, state: str):
        widget.setText(msg)
        widget.setObjectName(state)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def refresh_ports(self):
        selected = self.port.currentText() or 'COM5'
        ports = [p.device for p in list_ports.comports()]
        self.port.clear()
        self.port.addItems(ports)
        if 'COM5' not in ports:
            self.port.addItem('COM5')
        target = selected if selected in ports else ('COM5' if 'COM5' in ports else (ports[0] if ports else 'COM5'))
        self.port.setCurrentText(target)

    def use_example(self, a, b):
        for control, value in zip(self.spins_a + self.spins_b, a + b):
            control.setValue(value)
        self.recalculate()

    def recalculate(self):
        a = [c.value() for c in self.spins_a]
        b = [c.value() for c in self.spins_b]
        self.reference.setText(str(checksum_dot4(a,b)))
        self.reg_0.setText(hex32(packed(a)))
        self.reg_1.setText(hex32(packed(b)))
        self.reg_3.setText('0x0031028B')
        for display, x, y in zip(self.lane_products, a, b):
            display.setText(f'{x*y:+d}')
        self.diagram.update_values(a, b)
        if self.worker is None or not self.worker.isRunning():
            self._label_state(self.state, 'INPUTS CHANGED  /  NOT VERIFIED', 'neutral')
            self.verdict.setText('Current values have not been sent to the FPGA.')
            self.actual.setText('—')
            self.reg_2.setText('—')
            self.time_stat.setText('HOST SERIAL ROUND TRIP      —')

    def _log(self, text):
        self.serial_log.append(f'[{datetime.now():%H:%M:%S}]  {text}')

    def execute(self):
        port = self.port.currentText().strip()
        if not port:
            QMessageBox.warning(self, 'UART port', 'Select a COM port.')
            return
        a = [x.value() for x in self.spins_a]
        b = [x.value() for x in self.spins_b]
        self.active = {'a':a, 'b':b, 'expected':checksum_dot4(a,b), 'time':datetime.now().strftime('%H:%M:%S')}
        self.run_btn.setEnabled(False)
        self.refresh.setEnabled(False)
        self.port.setEnabled(False)
        for spin in self.spins_a + self.spins_b:
            spin.setEnabled(False)
        self.actual.setText('…')
        self.reg_2.setText('—')
        self._label_state(self.comm, f'●  TRANSACTION ACTIVE  /  {port}', 'running')
        self._label_state(self.state, 'WAITING FOR UART RESULT…', 'running')
        self.verdict.setText('Sending command over USB-UART to the physical FPGA.')
        self._log(f'COMMAND  A={a}  B={b}')
        self.worker = UARTTransaction(port, a, b)
        self.worker.result_ready.connect(self.on_result)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()

    def on_result(self, data):
        self._log(f'TX  {data["tx"]}')
        if 'rx' in data:
            self._log(f'RX  {data["rx"]}')
        self.time_stat.setText(f'HOST SERIAL ROUND TRIP  {data["host_roundtrip_ms"]:.1f} ms  (not CPU time)')
        if data['ok']:
            actual = data['actual']
            expected = self.active['expected']
            passed = (actual == expected)
            self.actual.setText(str(actual))
            self.reg_2.setText(hex32(actual))
            self._label_state(self.comm, f'●  FPGA RESPONSE RECEIVED  /  {data["port"]}', 'ok')
            self._label_state(self.state, 'PASS  /  DOT4 VERIFIED' if passed else 'FAIL  /  RESULT MISMATCH', 'ok' if passed else 'error')
            self.verdict.setText(
                f'Independent Python dot-product = {expected}. FPGA UART returned {actual}. '
                + ('Results match.' if passed else 'Results differ. Inspect data/RTL.')
            )
            self.last_event.setText('FPGA response status: 0x00  /  signed 32-bit little-endian data received')
            self._log(f'COMPARE  FPGA={actual}  HOST={expected}  ' + ('PASS' if passed else 'FAIL'))
            self._add_row(data, str(actual), 'PASS' if passed else 'FAIL')
        else:
            self.actual.setText('ERR')
            self.reg_2.setText('—')
            self._label_state(self.comm, '●  UART COMMUNICATION ERROR', 'error')
            self._label_state(self.state, 'ERROR  /  NO VALID FPGA RESULT', 'error')
            self.verdict.setText(data['error'])
            self.last_event.setText('A COM-port error or invalid UART response is not a numeric result mismatch.')
            self._log('ERROR  ' + data['error'])
            self._add_row(data, '—', 'ERROR')

    def _add_row(self, data, actual, status):
        item = {
            'time':self.active['time'], 'a':hex32(packed(self.active['a'])),
            'b':hex32(packed(self.active['b'])), 'python':self.active['expected'],
            'fpga':actual, 'status':status, 'tx':data['tx'],
            'rx':data.get('rx',''), 'roundtrip_ms':f'{data["host_roundtrip_ms"]:.1f}'
        }
        self.rows.append(item)
        r = self.history.rowCount()
        self.history.insertRow(r)
        for col, value in enumerate([item['time'],item['a'],item['b'],str(item['python']),str(item['fpga']),status]):
            cell = QTableWidgetItem(value)
            cell.setTextAlignment(Qt.AlignCenter)
            if col == 5:
                cell.setForeground(QColor(GREEN if status=='PASS' else RED))
            self.history.setItem(r, col, cell)
        self.history.scrollToBottom()

    def on_finished(self):
        self.run_btn.setEnabled(True)
        self.refresh.setEnabled(True)
        self.port.setEnabled(True)
        for spin in self.spins_a + self.spins_b:
            spin.setEnabled(True)
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None

    def export_csv(self):
        if not self.rows:
            QMessageBox.information(self, 'Export', 'No transaction history to export yet.')
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Save FPGA session', 'fpga_dot4_session.csv', 'CSV Files (*.csv)')
        if not path:
            return
        try:
            with open(path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=list(self.rows[0].keys()))
                writer.writeheader()
                writer.writerows(self.rows)
        except OSError as exc:
            QMessageBox.warning(self, 'Export failed', str(exc))

    def clear_session(self):
        self.rows.clear()
        self.history.setRowCount(0)
        self.serial_log.clear()

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, 'UART transaction running', 'Allow the current UART transaction to finish before closing.')
            event.ignore()
        else:
            event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setFont(QFont('Segoe UI', 10))
    app.setApplicationName('RISC-V DOT4 FPGA Engineering Console')
    window = Console()
    window.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
