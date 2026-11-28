"""Main window: layout, state machine, history, regression and persistence."""
import csv
import html
import json
import random
import statistics
import time
from datetime import datetime

from serial.tools import list_ports
from PySide6.QtCore import Qt, QThread, Signal, Slot, QSettings
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QComboBox, QSpinBox, QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog,
    QMessageBox, QAbstractItemView, QScrollArea, QTabWidget, QPlainTextEdit, QProgressBar, QCheckBox,
)

from .theme import T, THEMES, C, AC, AL, AR, build_qss, make_palette, make_logo
from .protocol import (BAUD, DOT4_WORD, FTDI_VID, FT2232H_PID, WIRE_MS, dot4, packed, hex32,
                       directed_vectors)
from .serial_link import SerialLink
from .instruments import Painted, Led, LaneChart, RegisterStrip, InstructionView, FrameView, LatencyPlot
from .board import BoardView
from .camera import CameraPanel
from .widgets import lbl, make_card, make_tile, repolish, IntSpin
from . import __version__


PRESETS = [
    ('+70', [1, 2, 3, 4], [5, 6, 7, 8]),
    ('−70', [-1, 2, -3, 4], [5, -6, 7, -8]),
    ('+387', [-1, 1, 127, -128], [-2, 3, 2, -1]),
    ('MAX', [-128] * 4, [-128] * 4),
    ('MIN', [-128] * 4, [127] * 4),
    ('ZERO', [0] * 4, [0] * 4),
]
HISTORY_COLS = ['#', 'TIME', 'MODE', 'A [L0..L3]', 'B [L0..L3]', 'EXPECTED', 'FPGA x5', 'RTT ms', 'VERDICT']


class MainWindow(QMainWindow):
    requestOpen = Signal(str)
    requestClose = Signal()
    requestSingle = Signal(object)
    requestBatch = Signal(object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle('RISC-V DOT4 Studio  ·  Arty A7-35T')
        self.setMinimumSize(1220, 780)
        self.resize(1480, 980)
        self.settings = QSettings('DOT4Lab', 'DOT4 Studio')
        self.connected = False
        self.busy = False
        self.batch = None
        self.entries = []
        self.seq = 0
        self.counts = {'PASS': 0, 'FAIL': 0, 'ERROR': 0}
        self.inputs, self.weights, self.prod_labels, self.preset_btns = [], [], [], []
        self.theme = self.settings.value('theme', 'dark')
        if self.theme not in THEMES:
            self.theme = 'dark'
        T.clear()
        T.update(THEMES[self.theme])

        self._setup_link()
        self._build()
        self._menus()
        self.apply_theme(self.theme)
        geo = self.settings.value('geometry')
        if geo is not None:
            self.restoreGeometry(geo)
        self.scan_ports()
        a, b = [1, 2, 3, 4], [5, 6, 7, 8]
        try:
            saved = json.loads(self.settings.value('operands', ''))
            if len(saved['a']) == 4 and len(saved['b']) == 4:
                a, b = saved['a'], saved['b']
        except (TypeError, ValueError, KeyError):
            pass
        self.load_operands(a, b)
        self.log('INFO', f'DOT4 Studio {__version__} ready. Protocol A5+A[4]+B[4] → 5A+STATUS+INT32 LE @ 115200 8N1.')

    # ── threading ────────────────────────────────────────────────────────────
    def _setup_link(self):
        self.link_thread = QThread(self)
        self.link = SerialLink()
        self.link.moveToThread(self.link_thread)
        self.requestOpen.connect(self.link.open_port)
        self.requestClose.connect(self.link.close_port)
        self.requestSingle.connect(self.link.run_single)
        self.requestBatch.connect(self.link.run_batch)
        self.link.opened.connect(self.on_opened)
        self.link.closed.connect(self.on_closed)
        self.link.sent.connect(self.on_sent)
        self.link.transaction.connect(self.on_transaction)
        self.link.batchProgress.connect(self.on_batch_progress)
        self.link.batchFinished.connect(self.on_batch_finished)
        self.link_thread.start()

    # ── layout ───────────────────────────────────────────────────────────────
    def _build(self):
        scroll = QScrollArea()
        scroll.setObjectName('scroller')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName('surface')
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scroll.setWidget(content)
        self.setCentralWidget(scroll)
        self.content = content
        root = QVBoxLayout(content)
        root.setContentsMargins(26, 20, 26, 20)
        root.setSpacing(14)

        root.addLayout(self._build_header())
        root.addWidget(self._build_strip())

        row1 = QHBoxLayout()
        row1.setSpacing(14)
        row1.addWidget(self._build_operands(), 30)
        row1.addWidget(self._build_result(), 30)
        row1.addWidget(self._build_registers(), 40)
        root.addLayout(row1)

        row_hw = QHBoxLayout()
        row_hw.setSpacing(14)
        row_hw.addWidget(self._build_board(), 64)
        row_hw.addWidget(self._build_camera(), 36)
        root.addLayout(row_hw)

        row2 = QHBoxLayout()
        row2.setSpacing(14)
        row2.addWidget(self._build_lanes(), 56)
        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(self._build_instruction())
        right.addWidget(self._build_frames())
        row2.addLayout(right, 44)
        root.addLayout(row2)

        root.addWidget(self._build_tabs())

        self.sb_msg = lbl('Ready')
        self.statusBar().addWidget(self.sb_msg, 1)
        self.statusBar().addPermanentWidget(lbl('Ctrl+Enter execute  ·  F1 shortcuts   '))

    def _build_header(self):
        h = QHBoxLayout()
        h.setSpacing(12)
        self.logo = QLabel()
        self.logo.setFixedSize(46, 46)
        h.addWidget(self.logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(lbl('RISC-V DOT4 Studio', 'appTitle'))
        top.addWidget(lbl(f'v{__version__}', 'version'))
        top.addStretch()
        titles.addLayout(top)
        titles.addWidget(lbl('A single-cycle RISC-V core with a 4-lane INT8 accelerator on FPGA  ·  '
                             'Digilent Arty A7-35T  ·  Artix-7 XC7A35T', 'appSub'))
        h.addLayout(titles)
        h.addStretch()
        h.addWidget(lbl('PORT', 'metaKey'))
        self.port_combo = QComboBox()
        h.addWidget(self.port_combo)
        self.refresh_btn = QPushButton('Rescan')
        self.refresh_btn.setToolTip('Rescan serial ports (F5)')
        self.refresh_btn.clicked.connect(self.scan_ports)
        h.addWidget(self.refresh_btn)
        self.connect_btn = QPushButton('Connect')
        self.connect_btn.setObjectName('connect')
        self.connect_btn.setMinimumWidth(112)
        self.connect_btn.clicked.connect(self.toggle_connection)
        h.addWidget(self.connect_btn)
        self.theme_btn = QPushButton()
        self.theme_btn.setMinimumWidth(72)
        self.theme_btn.setToolTip('Toggle light / dark theme (Ctrl+T)')
        self.theme_btn.clicked.connect(self.toggle_theme)
        h.addWidget(self.theme_btn)
        return h

    def _build_strip(self):
        strip = QFrame()
        strip.setObjectName('strip')
        r = QHBoxLayout(strip)
        r.setContentsMargins(14, 9, 14, 9)
        r.setSpacing(10)
        self.led = Led()
        r.addWidget(self.led)
        self.link_text = lbl('OFFLINE  ·  no port open', 'linkText')
        r.addWidget(self.link_text)
        r.addStretch()

        def meta(key, val):
            r.addWidget(lbl(key, 'metaKey'))
            v = lbl(val, 'meta')
            r.addWidget(v)
            div = QFrame()
            div.setObjectName('vdivider')
            div.setFixedHeight(16)
            r.addSpacing(6)
            r.addWidget(div)
            r.addSpacing(6)
            return v
        meta('UART', '115200 8N1')
        meta('CPU CLK', '50 MHz (configured)')
        meta('ROM', f'{DOT4_WORD:08X}  DOT4 x5,x2,x3')
        r.addWidget(lbl('SESSION', 'metaKey'))
        self.session_lbl = lbl('', 'meta')
        self.session_lbl.setTextFormat(Qt.TextFormat.RichText)
        r.addWidget(self.session_lbl)
        return strip

    def _build_operands(self):
        card, lay = make_card('Operands', 'signed INT8 × 4', ['host'])
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for col, txt in enumerate(['LANE', 'A → x2', '', 'B → x3', '', 'PRODUCT']):
            h = lbl(txt, 'colHead')
            h.setAlignment(AC if col else AL)
            grid.addWidget(h, 0, col)
        for i in range(4):
            chip = lbl(f'L{i}', 'laneChip')
            chip.setAlignment(AC)
            chip.setFixedWidth(36)
            grid.addWidget(chip, i + 1, 0)
            a, b = IntSpin(), IntSpin()
            a.valueChanged.connect(self.update_preview)
            b.valueChanged.connect(self.update_preview)
            self.inputs.append(a)
            self.weights.append(b)
            grid.addWidget(a, i + 1, 1)
            grid.addWidget(lbl('×', 'op'), i + 1, 2)
            grid.addWidget(b, i + 1, 3)
            grid.addWidget(lbl('=', 'op'), i + 1, 4)
            prod = lbl('0', 'product')
            prod.setAlignment(AR)
            prod.setMinimumWidth(78)
            self.prod_labels.append(prod)
            grid.addWidget(prod, i + 1, 5)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)

        pg = QGridLayout()
        pg.setSpacing(6)
        for k, (name, a, b) in enumerate(PRESETS):
            btn = QPushButton(name)
            btn.setObjectName('preset')
            btn.setToolTip(f'A = {a}\nB = {b}\nexpected {dot4(a, b):+,d}')
            btn.clicked.connect(lambda _=False, a=a, b=b: self.load_operands(a, b))
            self.preset_btns.append(btn)
            pg.addWidget(btn, k // 4, k % 4)
        for k, (name, fn, tip) in enumerate([('RANDOM', self.randomize, 'Random INT8 vectors (Ctrl+R)'),
                                             ('A ⇄ B', self.swap_operands, 'Swap A and B')]):
            btn = QPushButton(name)
            btn.setObjectName('preset')
            btn.setToolTip(tip)
            btn.clicked.connect(fn)
            self.preset_btns.append(btn)
            pg.addWidget(btn, 1, 2 + k)
        lay.addLayout(pg)
        lay.addStretch()
        lay.addWidget(lbl('L0 = byte [7:0] (sent first)  ·  result range −65,024 … +65,536', 'footnote'))
        return card

    def _build_result(self):
        card, lay = make_card('Hardware result', 'x5 via UART', ['fpga'])
        top = QHBoxLayout()
        self.badge = lbl('READY', 'badge')
        self.badge.setProperty('state', 'idle')
        top.addWidget(self.badge)
        top.addStretch()
        top.addWidget(lbl('Ctrl+Enter', 'kbd'))
        lay.addLayout(top)

        nums = QGridLayout()
        nums.setHorizontalSpacing(18)
        nums.setVerticalSpacing(0)
        nums.addWidget(lbl('FPGA RETURNED', 'detailKey'), 0, 0)
        nums.addWidget(lbl('HOST EXPECTED', 'detailKey'), 0, 1)
        self.big_fpga = lbl('—', 'bigFpga')
        self.big_host = lbl('—', 'bigHost')
        nums.addWidget(self.big_fpga, 1, 0)
        nums.addWidget(self.big_host, 1, 1)
        nums.setColumnStretch(0, 1)
        nums.setColumnStretch(1, 1)
        lay.addLayout(nums)

        div = QFrame()
        div.setObjectName('divider')
        lay.addWidget(div)
        det = QGridLayout()
        det.setHorizontalSpacing(14)
        det.setVerticalSpacing(5)
        self.d_status, self.d_hex, self.d_rtt, self.d_port = (lbl('—', 'detailVal') for _ in range(4))
        for r, (k1, v1, k2, v2) in enumerate([
                ('STATUS', self.d_status, 'x5 HEX', self.d_hex),
                ('ROUND TRIP', self.d_rtt, 'WIRE TIME', lbl(f'{WIRE_MS:.2f} ms (15 B)', 'detailVal'))]):
            det.addWidget(lbl(k1, 'detailKey'), r, 0)
            det.addWidget(v1, r, 1)
            det.addWidget(lbl(k2, 'detailKey'), r, 2)
            det.addWidget(v2, r, 3)
        det.setColumnStretch(1, 1)
        det.setColumnStretch(3, 1)
        lay.addLayout(det)
        self.message = lbl('', 'message')
        self.message.setWordWrap(True)
        self.message.setMinimumHeight(34)
        lay.addWidget(self.message)
        lay.addStretch()
        self.run_btn = QPushButton('Execute on FPGA')
        self.run_btn.setObjectName('primary')
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self.execute)
        lay.addWidget(self.run_btn)
        return card

    def _build_registers(self):
        card, lay = make_card('Register view', 'packed little-endian', ['host', 'fpga'])
        self.reg_x2 = RegisterStrip('x2', 'operand A (rs1)', 'bytes')
        self.reg_x3 = RegisterStrip('x3', 'operand B (rs2)', 'bytes')
        self.reg_x5 = RegisterStrip('x5', 'rd  result', 'word')
        for w in (self.reg_x2, self.reg_x3, self.reg_x5):
            lay.addWidget(w)
        lay.addStretch()
        lay.addWidget(lbl('x2 / x3 are packed on the host exactly as sent. x5 appears only after a valid '
                          'UART response.', 'footnote'))
        return card

    def _build_board(self):
        card, lay = make_card('Board view', 'UART path into the fabric', [('timing', 'LEDS INFERRED')])
        self.board = BoardView()
        lay.addWidget(self.board)
        note = lbl('The packet leaves only when the frame is really written and returns only when the real reply '
                   'arrives, slowed so you can follow it. The LEDs are not read from the board; use the live camera '
                   'to see the physical ones.', 'footnote')
        note.setWordWrap(True)
        lay.addWidget(note)
        return card

    def _build_camera(self):
        card, lay = make_card('Live camera', 'the real board', [('live', 'LIVE VIDEO')])
        self.camera = CameraPanel(self.settings, self.log)
        lay.addWidget(self.camera, 1)
        return card

    def _build_lanes(self):
        card, lay = make_card('Lane datapath', '4 signed multipliers → Σ', ['host'])
        self.chart = LaneChart()
        lay.addWidget(self.chart)
        return card

    def _build_instruction(self):
        card, lay = make_card('Instruction encoding', f'DOT4 x5, x2, x3  =  0x{DOT4_WORD:08X}', ['rom'])
        lay.addWidget(InstructionView())
        lay.addWidget(lbl('R-type layout on the custom-0 opcode (0001011). Decoded on the host from the ROM word.',
                          'footnote'))
        return card

    def _build_frames(self):
        card, lay = make_card('UART frames', 'last transaction', [('fpga', 'RAW BYTES')])
        self.frames = FrameView()
        lay.addWidget(self.frames)
        self.decode = lbl('No transaction yet.', 'decode')
        self.decode.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.decode.setWordWrap(True)
        lay.addWidget(self.decode)
        return card

    def _build_tabs(self):
        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(330)

        # history
        hist = QWidget()
        hl = QVBoxLayout(hist)
        hl.setContentsMargins(14, 12, 14, 14)
        hl.setSpacing(10)
        bar = QHBoxLayout()
        self.fail_only = QCheckBox('Failures only')
        self.fail_only.toggled.connect(self.apply_history_filter)
        bar.addWidget(self.fail_only)
        bar.addWidget(lbl('double-click a row to reload its operands', 'footnote'))
        bar.addStretch()
        exp = QPushButton('Export CSV')
        exp.clicked.connect(self.export_csv)
        clr = QPushButton('Clear')
        clr.clicked.connect(self.clear_history)
        bar.addWidget(exp)
        bar.addWidget(clr)
        hl.addLayout(bar)
        self.table = QTableWidget(0, len(HISTORY_COLS))
        self.table.setHorizontalHeaderLabels(HISTORY_COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.cellDoubleClicked.connect(self.reload_row)
        hl.addWidget(self.table)
        self.tabs.addTab(hist, 'History')

        # regression
        reg = QWidget()
        rl = QHBoxLayout(reg)
        rl.setContentsMargins(14, 14, 14, 14)
        rl.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(lbl('RANDOM VECTORS', 'detailKey'), 0, 0)
        self.reg_count = QSpinBox()
        self.reg_count.setRange(0, 10000)
        self.reg_count.setValue(256)
        self.reg_count.setFixedHeight(34)
        form.addWidget(self.reg_count, 0, 1)
        form.addWidget(lbl('SEED', 'detailKey'), 1, 0)
        self.reg_seed = QSpinBox()
        self.reg_seed.setRange(0, 2_000_000_000)
        self.reg_seed.setValue(random.randint(1, 99999))
        self.reg_seed.setFixedHeight(34)
        seed_row = QHBoxLayout()
        seed_row.addWidget(self.reg_seed, 1)
        new_seed = QPushButton('New')
        new_seed.clicked.connect(lambda: self.reg_seed.setValue(random.randint(1, 99999)))
        seed_row.addWidget(new_seed)
        form.addLayout(seed_row, 1, 1)
        self.reg_directed = QCheckBox(f'Include {len(directed_vectors())} directed corner cases')
        self.reg_directed.setChecked(True)
        self.reg_directed.setToolTip('INT8 extremes, one-hot lanes (byte-order faults) and cross-lane zeros (lane swaps)')
        form.addWidget(self.reg_directed, 2, 0, 1, 2)
        left.addLayout(form)
        self.reg_btn = QPushButton('Start regression')
        self.reg_btn.setObjectName('primary')
        self.reg_btn.clicked.connect(self.toggle_regression)
        left.addWidget(self.reg_btn)
        self.reg_progress = QProgressBar()
        self.reg_progress.setRange(0, 1)
        self.reg_progress.setValue(0)
        left.addWidget(self.reg_progress)
        self.reg_summary = lbl('Same seed → same vectors, so a failing run can be reproduced exactly.', 'footnote')
        self.reg_summary.setWordWrap(True)
        left.addWidget(self.reg_summary)
        left.addStretch()
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(330)
        rl.addWidget(lw)

        mid = QVBoxLayout()
        mid.setSpacing(10)
        tiles = QGridLayout()
        tiles.setSpacing(8)
        self.tiles = {}
        for k, key in enumerate(['EXECUTED', 'PASS', 'FAIL', 'ERROR', 'MEDIAN RTT', 'P95 RTT', 'THROUGHPUT', 'SEED']):
            f, v = make_tile(key)
            self.tiles[key] = v
            tiles.addWidget(f, k // 4, k % 4)
        mid.addLayout(tiles)
        self.latency = LatencyPlot()
        mid.addWidget(self.latency, 1)
        rl.addLayout(mid, 1)
        self.tabs.addTab(reg, 'Regression')

        # log
        logw = QWidget()
        ll = QVBoxLayout(logw)
        ll.setContentsMargins(14, 12, 14, 14)
        ll.setSpacing(10)
        lb = QHBoxLayout()
        lb.addWidget(lbl('Timestamped session events, including every byte sent and received in single runs.',
                         'footnote'))
        lb.addStretch()
        save = QPushButton('Save log')
        save.clicked.connect(self.save_log)
        clear = QPushButton('Clear')
        lb.addWidget(save)
        lb.addWidget(clear)
        ll.addLayout(lb)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName('log')
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        clear.clicked.connect(self.log_view.clear)
        ll.addWidget(self.log_view)
        self.tabs.addTab(logw, 'Event log')
        return self.tabs

    def _menus(self):
        mb = self.menuBar()

        def act(menu, text, fn, keys=()):
            a = QAction(text, self)
            if keys:
                a.setShortcuts([QKeySequence(k) for k in keys])
            a.triggered.connect(lambda _=False: fn())
            menu.addAction(a)
            return a

        m = mb.addMenu('&File')
        act(m, 'Export history (CSV)…', self.export_csv, ['Ctrl+E'])
        act(m, 'Save event log…', self.save_log, ['Ctrl+S'])
        m.addSeparator()
        act(m, 'Quit', self.close, ['Ctrl+Q'])

        m = mb.addMenu('&Device')
        act(m, 'Connect / disconnect', self.toggle_connection, ['Ctrl+K'])
        act(m, 'Rescan serial ports', self.scan_ports, ['F5'])
        m.addSeparator()
        act(m, 'Execute DOT4 on FPGA', self.execute, ['Ctrl+Return', 'Ctrl+Enter'])
        act(m, 'Random operands', self.randomize, ['Ctrl+R'])
        act(m, 'Start / stop regression', self._regression_from_menu, ['Ctrl+Shift+R'])

        m = mb.addMenu('&View')
        act(m, 'Toggle light / dark theme', self.toggle_theme, ['Ctrl+T'])
        act(m, 'Start / stop camera', self.camera.toggle, ['Ctrl+Shift+C'])
        m.addSeparator()
        act(m, 'Clear history', self.clear_history)

        m = mb.addMenu('&Help')
        act(m, 'Keyboard shortcuts', self.show_shortcuts, ['F1'])
        act(m, 'About DOT4 Studio', self.show_about)

    def _regression_from_menu(self):
        self.tabs.setCurrentIndex(1)
        self.toggle_regression()

    def show_shortcuts(self):
        rows = [('Ctrl+Enter', 'Execute DOT4 on FPGA'), ('Ctrl+R', 'Random operands'),
                ('Ctrl+Shift+R', 'Start / stop regression'), ('Ctrl+K', 'Connect / disconnect'),
                ('F5', 'Rescan serial ports'), ('Ctrl+Shift+C', 'Start / stop camera'),
                ('Ctrl+T', 'Toggle theme'), ('Ctrl+E', 'Export history CSV'), ('Ctrl+S', 'Save event log'),
                ('Ctrl+Q', 'Quit')]
        body = ''.join(f'<tr><td style="padding:2px 18px 2px 0"><code>{k}</code></td><td>{v}</td></tr>' for k, v in rows)
        QMessageBox.information(self, 'Keyboard shortcuts', f'<table>{body}</table>')

    def show_about(self):
        QMessageBox.about(self, 'About DOT4 Studio', (
            f'<b>RISC-V DOT4 Studio {__version__}</b><br>'
            'A single-cycle RISC-V core with a 4-lane INT8 accelerator on FPGA<br>'
            'Digilent Arty A7-35T · Artix-7 XC7A35T · 50 MHz<br><br>'
            'UART 115200 8N1 · request <code>A5 + A[4] + B[4]</code> · reply <code>5A + STATUS + INT32 LE</code><br><br>'
            'Only the status byte and x5 are FPGA readback. Lane products, packed registers, the '
            'instruction decode, the board animation and LED states are host-side models or inferences.'))

    # ── theme ────────────────────────────────────────────────────────────────
    def apply_theme(self, name):
        self.theme = name
        T.clear()
        T.update(THEMES[name])
        app = QApplication.instance()
        app.setPalette(make_palette())
        app.setStyleSheet(build_qss())
        self.logo.setPixmap(make_logo(46))
        self.setWindowIcon(QIcon(make_logo(64)))
        self.theme_btn.setText('Light' if name == 'dark' else 'Dark')
        for w in self.findChildren(Painted):
            w.update()
        self.update_session()
        for r in range(self.table.rowCount()):
            self._color_verdict(r)

    def toggle_theme(self):
        self.apply_theme('light' if self.theme == 'dark' else 'dark')

    # ── logging / status ─────────────────────────────────────────────────────
    def log(self, level, msg):
        col = {'INFO': 'text2', 'OK': 'green', 'WARN': 'amber', 'ERR': 'red', 'TX': 'blue', 'RX': 'violet'}[level]
        ts = datetime.now().strftime('%H:%M:%S.%f')[:-3]
        lvl = level.ljust(4).replace(' ', '&nbsp;')
        self.log_view.appendHtml(
            f'<span style="color:{T["muted"]}">{ts}</span>&nbsp;&nbsp;'
            f'<span style="color:{T[col]};font-weight:700">{lvl}</span>&nbsp;&nbsp;'
            f'<span style="color:{T["text"]}">{html.escape(msg)}</span>')
        if level in ('OK', 'WARN', 'ERR', 'INFO'):
            self.sb_msg.setText(msg)

    def update_session(self):
        c = self.counts
        total = sum(c.values())
        self.session_lbl.setText(
            f'<span style="color:{T["text2"]}">RUN {total}</span>&nbsp;&nbsp;'
            f'<span style="color:{T["green"]}">PASS {c["PASS"]}</span>&nbsp;&nbsp;'
            f'<span style="color:{T["red"] if c["FAIL"] else T["muted"]}">FAIL {c["FAIL"]}</span>&nbsp;&nbsp;'
            f'<span style="color:{T["amber"] if c["ERROR"] else T["muted"]}">ERR {c["ERROR"]}</span>')

    def set_badge(self, text, state):
        self.badge.setText(text)
        repolish(self.badge, state=state)

    # ── ports / connection ───────────────────────────────────────────────────
    def current_port(self) -> str:
        return (self.port_combo.currentData() or self.port_combo.currentText() or 'COM5').strip()

    def scan_ports(self):
        if self.connected or self.busy:
            return
        prev = self.port_combo.currentData() or self.settings.value('port', 'COM5')
        self.port_combo.clear()
        ports = sorted(list_ports.comports(), key=lambda p: p.device)
        best = None
        for p in ports:
            ftdi = p.vid == FTDI_VID and p.pid == FT2232H_PID
            tag = 'FT2232H' if ftdi else (p.manufacturer or 'serial')
            self.port_combo.addItem(f'{p.device}  ·  {tag}', p.device)
            tip = p.description + (f'\nVID:PID {p.vid:04X}:{p.pid:04X}' if p.vid is not None else '')
            if ftdi:
                tip += '\nFTDI FT2232H — the Arty A7 USB-UART bridge'
            self.port_combo.setItemData(self.port_combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
            if ftdi and best is None:
                best = p.device
        if not ports:
            self.port_combo.addItem('COM5  ·  manual', 'COM5')
        target = prev if self.port_combo.findData(prev) >= 0 else (best or self.port_combo.itemData(0))
        self.port_combo.setCurrentIndex(max(0, self.port_combo.findData(target)))
        found = f'{len(ports)} serial port(s) found'
        self.log('INFO', found + (f'; FT2232H USB-UART detected on {best}' if best else '; no FT2232H detected'))

    def toggle_connection(self):
        if self.busy:
            return
        if self.connected:
            self.requestClose.emit()
        else:
            self.open_link()

    def open_link(self):
        port = self.current_port()
        self.link_text.setText(f'OPENING  ·  {port}')
        self.led.set_state('busy')
        self.log('INFO', f'Opening {port} @ {BAUD} 8N1')
        self.requestOpen.emit(port)

    @Slot(str)
    def on_opened(self, port):
        self.connected = True
        self.led.set_state('on')
        self.link_text.setText(f'CONNECTED  ·  {port}')
        self.connect_btn.setText('Disconnect')
        repolish(self.connect_btn, connected='true')
        self.board.set_link(True)
        self._sync_controls()
        self.log('OK', f'{port} open. Port stays open between transactions.')

    @Slot(str)
    def on_closed(self, reason):
        self.connected = False
        self.led.set_state('error' if ('lost' in reason.lower() or 'could not' in reason.lower()) else 'off')
        self.link_text.setText('OFFLINE  ·  ' + ('link error' if self.led.state == 'error' else 'no port open'))
        self.connect_btn.setText('Connect')
        repolish(self.connect_btn, connected='false')
        self.board.set_link(False)
        self._sync_controls()
        self.log('WARN' if reason.startswith('Disconnected') else 'ERR', reason)

    # ── operands / preview ───────────────────────────────────────────────────
    def operands(self):
        return [s.value() for s in self.inputs], [s.value() for s in self.weights]

    def load_operands(self, a, b):
        for sp, v in zip(self.inputs + self.weights, list(a) + list(b)):
            sp.blockSignals(True)
            sp.setValue(int(v))
            sp.blockSignals(False)
        self.update_preview()

    def randomize(self):
        if not self.busy:
            self.load_operands([random.randint(-128, 127) for _ in range(4)],
                               [random.randint(-128, 127) for _ in range(4)])

    def swap_operands(self):
        a, b = self.operands()
        self.load_operands(b, a)

    def update_preview(self):
        a, b = self.operands()
        for lab, x, y in zip(self.prod_labels, a, b):
            z = x * y
            lab.setText(f'{z:+,d}')
            repolish(lab, sign='pos' if z > 0 else 'neg' if z < 0 else 'zero')
        self.chart.set_data(a, b)
        self.reg_x2.set_bytes(a)
        self.reg_x3.set_bytes(b)
        self.big_host.setText(f'{dot4(a, b):,}')
        if not self.busy:
            self.reg_x5.set_word(None)
            self.big_fpga.setText('—')
            repolish(self.big_fpga, stale='false')
            for w in (self.d_status, self.d_hex, self.d_rtt):
                w.setText('—')
            self.set_badge('READY', 'idle')
            self.message.setText('Operands staged. Execute to read x5 back from the FPGA and compare.')

    # ── execution ────────────────────────────────────────────────────────────
    def _sync_controls(self):
        idle = not self.busy
        for w in self.inputs + self.weights + self.preset_btns:
            w.setEnabled(idle)
        self.run_btn.setEnabled(idle)
        self.connect_btn.setEnabled(idle)
        self.port_combo.setEnabled(idle and not self.connected)
        self.refresh_btn.setEnabled(idle and not self.connected)
        for w in (self.reg_count, self.reg_seed, self.reg_directed):
            w.setEnabled(idle)
        if self.batch:
            self.reg_btn.setText('Stop regression')
            self.reg_btn.setObjectName('stop')
        else:
            self.reg_btn.setText('Start regression')
            self.reg_btn.setObjectName('primary')
        self.reg_btn.setEnabled(idle or bool(self.batch))
        repolish(self.reg_btn)

    def _set_busy(self, busy):
        self.busy = busy
        if busy:
            self.led.set_state('busy')
        else:
            self.led.set_state('on' if self.connected else 'off')
        self._sync_controls()

    def execute(self):
        if self.busy:
            return
        if not self.connected:
            self.open_link()
        a, b = self.operands()
        job = {'mode': 'single', 'a': a, 'b': b}
        self._set_busy(True)
        self.big_fpga.setText('…')
        self.set_badge('RUNNING', 'busy')
        self.message.setText('Frame sent. Waiting for the 6-byte response…')
        self.requestSingle.emit(job)

    def toggle_regression(self):
        if self.batch:
            self.link.stop_event.set()
            self.reg_btn.setEnabled(False)
            self.log('WARN', 'Stop requested — finishing the current transaction.')
            return
        if self.busy:
            return
        seed = self.reg_seed.value()
        rng = random.Random(seed)
        vectors = list(directed_vectors()) if self.reg_directed.isChecked() else []
        vectors += [([rng.randint(-128, 127) for _ in range(4)], [rng.randint(-128, 127) for _ in range(4)])
                    for _ in range(self.reg_count.value())]
        if not vectors:
            QMessageBox.information(self, 'Regression', 'Nothing to run: enable corner cases or set a vector count.')
            return
        if not self.connected:
            self.open_link()
        self.batch = {'n': len(vectors), 'done': 0, 'PASS': 0, 'FAIL': 0, 'ERROR': 0, 'rtts': [],
                      't0': time.perf_counter(), 'seed': seed}
        self.reg_progress.setRange(0, len(vectors))
        self.reg_progress.setValue(0)
        self.tiles['SEED'].setText(str(seed))
        self._update_tiles()
        self._set_busy(True)
        self.set_badge(f'REGRESSION 0/{len(vectors)}', 'busy')
        self.message.setText('Regression running. Individual results stream into History; failures are logged.')
        self.log('INFO', f'Regression started: {len(vectors)} vectors, seed {seed}.')
        self.board.set_streaming(True, f'Regression streaming  ·  0/{len(vectors)} frames  ·  seed {seed}')
        self.requestBatch.emit({'vectors': vectors})

    @Slot(object)
    def on_sent(self, packet):
        self.board.start_tx(packet)

    @Slot(object)
    def on_transaction(self, res):
        a, b = res['a'], res['b']
        expected = dot4(a, b)
        if res['ok']:
            verdict = 'PASS' if res['actual'] == expected else 'FAIL'
        else:
            verdict = 'ERROR'
        self.counts[verdict] += 1
        self.seq += 1
        if res['rtt_ms'] is not None:
            self.latency.add(res['rtt_ms'])
        self.frames.set_frames(res['tx'], res['rx'] or None, res['ok'] and verdict == 'PASS')
        self.decode.setText(self._decode_text(res, expected))
        self.board.finish(res, verdict)
        rtt = f'{res["rtt_ms"]:.2f} ms' if res['rtt_ms'] is not None else 'no reply'
        self.camera.view.set_info({
            'verdict': verdict,
            'value': f'{res["actual"]:+,d}' if res['ok'] else '—',
            'detail': f'A={a}  B={b}  expected {expected:+,d}  ·  {res["port"] or "—"}  ·  {rtt}'})

        entry = {
            'index': self.seq, 'time': datetime.now().strftime('%H:%M:%S.%f')[:-3], 'mode': res['mode'],
            'port': res['port'] or '', **{f'a{i}': a[i] for i in range(4)}, **{f'b{i}': b[i] for i in range(4)},
            'x2_hex': hex32(packed(a)), 'x3_hex': hex32(packed(b)), 'expected': expected,
            'fpga': res['actual'] if res['ok'] else '', 'status': '' if res['status'] is None else f'0x{res["status"]:02X}',
            'verdict': verdict, 'rtt_ms': f'{res["rtt_ms"]:.3f}' if res['rtt_ms'] is not None else '',
            'tx': res['tx'].hex(' ').upper(), 'rx': res['rx'].hex(' ').upper(), 'error': res['error'],
        }
        self.entries.append(entry)
        self._add_row(entry, a, b)
        self.update_session()

        if res['mode'] == 'single':
            self.log('TX', res['tx'].hex(' ').upper())
            self.log('RX', res['rx'].hex(' ').upper() if res['rx'] else '(nothing received)')
            self._show_single(res, verdict, expected)
            self._set_busy(False)
        elif self.batch:
            bt = self.batch
            bt['done'] += 1
            bt[verdict] += 1
            if res['rtt_ms'] is not None:
                bt['rtts'].append(res['rtt_ms'])
            if verdict != 'PASS':
                self.log('ERR' if verdict == 'ERROR' else 'WARN',
                         f'#{self.seq} {verdict}: A={a} B={b} expected {expected} '
                         f'got {res["actual"] if res["ok"] else "—"} {res["error"]}'.rstrip())
            if bt['done'] % 8 == 0 or bt['done'] == bt['n']:
                self._update_tiles()

    def _decode_text(self, res, expected):
        if not res['rx']:
            return f'TX {len(res["tx"])} B sent  ·  no response  ·  {res["error"]}'
        if res['ok']:
            return (f'status 0x{res["status"]:02X} OK  ·  R = {res["rx"][2:6].hex(" ").upper()} (LE) → '
                    f'{hex32(res["actual"])} = {res["actual"]:+,d}  ·  host {expected:+,d}')
        return f'RX {res["rx"].hex(" ").upper()}  ·  {res["error"]}'

    def _show_single(self, res, verdict, expected):
        if res['ok']:
            actual = res['actual']
            self.big_fpga.setText(f'{actual:,}')
            self.reg_x5.set_word(actual)
            self.d_hex.setText(hex32(actual))
            self.d_rtt.setText(f'{res["rtt_ms"]:.2f} ms (host)')
            if verdict == 'PASS':
                self.set_badge('PASS', 'pass')
                self.message.setText(f'FPGA x5 = {actual:+,d} matches the independent host reference.')
                self.log('OK', f'PASS  x5 = {actual:+,d}  ·  round trip {res["rtt_ms"]:.2f} ms')
            else:
                self.set_badge('FAIL', 'fail')
                self.message.setText(f'Mismatch: FPGA returned {actual:+,d}, host expects {expected:+,d} '
                                     f'(Δ {actual - expected:+,d}).')
                self.log('WARN', f'FAIL  x5 = {actual:+,d}, expected {expected:+,d}')
        else:
            self.big_fpga.setText('—')
            self.reg_x5.set_word(None)
            self.d_hex.setText('—')
            self.d_rtt.setText('—')
            self.set_badge('ERROR', 'fail')
            self.message.setText(res['error'])
            self.log('ERR', res['error'])
        st = res['status']
        self.d_status.setText('—' if st is None else f'0x{st:02X}  ' + ('OK' if st == 0 else 'CPU FAULT'))

    @Slot(int, int)
    def on_batch_progress(self, done, total):
        self.reg_progress.setValue(done)
        self.set_badge(f'REGRESSION {done}/{total}', 'busy')
        if self.batch:
            self.board.caption = (f'Regression streaming  ·  {done}/{total} frames  ·  {self.batch["PASS"]} pass  ·  '
                                  f'{self.batch["FAIL"]} fail  ·  {self.batch["ERROR"]} error')

    @Slot(object)
    def on_batch_finished(self, summary):
        bt = self.batch or {}
        self._update_tiles()
        self.batch = None
        self._set_busy(False)
        done, total = summary['done'], summary['total']
        ok = bt.get('PASS', 0) == total and done == total
        text = (f'{done}/{total} executed  ·  {bt.get("PASS", 0)} pass  ·  {bt.get("FAIL", 0)} fail  ·  '
                f'{bt.get("ERROR", 0)} error  ·  seed {bt.get("seed")}'
                + ('  ·  stopped by user' if summary['stopped'] else ''))
        self.reg_summary.setText(text)
        self.board.set_streaming(False, 'Regression finished  ·  ' + text)
        self.log('OK' if ok else 'WARN', 'Regression finished: ' + text)
        if ok:
            self.set_badge(f'{total}/{total} PASS', 'pass')
            self.message.setText(f'All {total} vectors matched the host reference on real hardware.')
        else:
            self.set_badge('STOPPED' if summary['stopped'] and not bt.get('FAIL') and not bt.get('ERROR')
                           else 'REGRESSION FAIL', 'idle' if summary['stopped'] else 'fail')
            self.message.setText('Regression did not fully pass: ' + text)

    def _update_tiles(self):
        bt = self.batch
        if not bt:
            return
        t = self.tiles
        t['EXECUTED'].setText(f'{bt["done"]}/{bt["n"]}')
        t['PASS'].setText(str(bt['PASS']))
        t['FAIL'].setText(str(bt['FAIL']))
        t['ERROR'].setText(str(bt['ERROR']))
        r = bt['rtts']
        if r:
            t['MEDIAN RTT'].setText(f'{statistics.median(r):.2f} ms')
            t['P95 RTT'].setText(f'{sorted(r)[min(len(r) - 1, int(0.95 * len(r)))]:.2f} ms')
        el = time.perf_counter() - bt['t0']
        if el > 0 and bt['done']:
            t['THROUGHPUT'].setText(f'{bt["done"] / el:.1f} /s')

    # ── history ──────────────────────────────────────────────────────────────
    def _add_row(self, e, a, b):
        r = self.table.rowCount()
        self.table.insertRow(r)
        vals = [e['index'], e['time'], e['mode'][:3].upper(), ' '.join(f'{x:+4d}' for x in a),
                ' '.join(f'{x:+4d}' for x in b), f'{e["expected"]:+,d}',
                f'{e["fpga"]:+,d}' if e['fpga'] != '' else '—', e['rtt_ms'][:-1] if e['rtt_ms'] else '—',
                e['verdict']]
        for c, v in enumerate(vals):
            it = QTableWidgetItem(str(v))
            it.setTextAlignment(AC)
            if c == 8 and e['error']:
                it.setToolTip(e['error'])
            self.table.setItem(r, c, it)
        self._color_verdict(r)
        if self.fail_only.isChecked() and e['verdict'] == 'PASS':
            self.table.setRowHidden(r, True)
        elif not self.batch or r % 16 == 0:
            self.table.scrollToBottom()

    def _color_verdict(self, r):
        it = self.table.item(r, 8)
        if it is None:
            return
        key = {'PASS': 'green', 'FAIL': 'red', 'ERROR': 'amber'}.get(it.text(), 'text')
        it.setForeground(C(key))
        f = it.font()
        f.setBold(True)
        it.setFont(f)

    def apply_history_filter(self, on):
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 8)
            self.table.setRowHidden(r, bool(on and it and it.text() == 'PASS'))

    def reload_row(self, row, _col):
        if self.busy or row >= len(self.entries):
            return
        e = self.entries[row]
        self.load_operands([e[f'a{i}'] for i in range(4)], [e[f'b{i}'] for i in range(4)])
        self.log('INFO', f'Reloaded operands from history row #{e["index"]}.')

    def clear_history(self):
        if self.busy:
            return
        self.entries.clear()
        self.table.setRowCount(0)
        self.seq = 0
        self.counts = {'PASS': 0, 'FAIL': 0, 'ERROR': 0}
        self.latency.clear()
        self.update_session()
        self.frames.set_frames(None, None, None)
        self.decode.setText('No transaction yet.')
        self.log('INFO', 'History cleared.')

    def export_csv(self):
        if not self.entries:
            QMessageBox.information(self, 'Export history', 'No transactions to export yet.')
            return
        name = f'dot4_session_{datetime.now():%Y%m%d_%H%M%S}.csv'
        path, _ = QFileDialog.getSaveFileName(self, 'Export session', name, 'CSV files (*.csv)')
        if not path:
            return
        try:
            with open(path, 'w', newline='', encoding='utf-8') as f:
                w = csv.DictWriter(f, fieldnames=list(self.entries[0].keys()))
                w.writeheader()
                w.writerows(self.entries)
            self.log('OK', f'Exported {len(self.entries)} rows to {path}')
        except OSError as e:
            QMessageBox.warning(self, 'Could not export', str(e))

    def save_log(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Save event log', f'dot4_log_{datetime.now():%Y%m%d_%H%M%S}.txt',
                                              'Text files (*.txt)')
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(self.log_view.toPlainText())
        except OSError as e:
            QMessageBox.warning(self, 'Could not save log', str(e))

    # ── shutdown ─────────────────────────────────────────────────────────────
    def closeEvent(self, event):
        if self.batch:
            if QMessageBox.question(self, 'Regression running',
                                    'Stop the regression and close?') != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.link.stop_event.set()
        self.camera.stop()
        a, b = self.operands()
        self.settings.setValue('theme', self.theme)
        self.settings.setValue('port', self.current_port())
        self.settings.setValue('operands', json.dumps({'a': a, 'b': b}))
        self.settings.setValue('geometry', self.saveGeometry())
        self.link_thread.quit()
        self.link_thread.wait(4000)
        self.link.close_quiet()
        event.accept()
