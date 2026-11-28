"""RISC-V DOT4 Studio  v5
A single-cycle RISC-V core with a 4-lane INT8 accelerator on FPGA (Digilent Arty A7-35T).

v5 adds
    Board view  : stylised Arty A7 with an event-driven packet animation (starts on the real
                  serial write, returns only on the real reply) and LEDs INFERRED from the reply.
    Live camera : optional webcam view of the physical board with a labelled result overlay.
                  The camera is never started automatically.

UART protocol (unchanged, matches the programmed bitstream)
    PC   -> FPGA : A5 | A0 A1 A2 A3 | B0 B1 B2 B3        signed INT8 operands
    FPGA -> PC   : 5A | STATUS | R0 R1 R2 R3             signed int32, little-endian

Data provenance (every panel carries one of these tags)
    FPGA READBACK : status byte and x5 result received over UART
    HOST MODEL    : lane products, packed x2/x3, expected result (computed on the PC)
    STATIC ROM    : decode of the known ROM word 0x0031028B (not read from the board)
    HOST TIMING   : serial round trip measured on the PC (USB + driver latency included,
                    this is NOT CPU execution time)

Requires:  py -m pip install PySide6 pyserial
Run:       py fpga_dashboard_v5.py
"""
from __future__ import annotations

import csv
import html
import itertools
import json
import math
import random
import statistics
import sys
import threading
import time
from collections import deque
from datetime import datetime

import serial
from serial.tools import list_ports
from PySide6.QtCore import Qt, QObject, QThread, Signal, Slot, QRectF, QPointF, QSettings, QTimer
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QPainter, QPen, QBrush, QIcon, QPixmap, QKeySequence,
    QShortcut, QLinearGradient, QRadialGradient, QPainterPath, QPalette,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QGridLayout, QComboBox, QSpinBox, QAbstractSpinBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox, QAbstractItemView,
    QScrollArea, QSizePolicy, QTabWidget, QPlainTextEdit, QProgressBar, QCheckBox,
)

# ───────────────────────────── protocol / board constants ─────────────────────────────
BAUD = 115200
TX_HEADER = 0xA5
RX_HEADER = 0x5A
RX_LEN = 6
RX_TIMEOUT_S = 1.5
DOT4_WORD = 0x0031028B                 # DOT4 x5, x2, x3  (custom-0 opcode)
FTDI_VID, FT2232H_PID = 0x0403, 0x6010  # Arty A7 on-board FT2232H USB bridge
WIRE_MS = (9 + 6) * 10 / BAUD * 1000    # 15 bytes x 10 bit-times (8N1) = theoretical line time
RESULT_MIN, RESULT_MAX = 4 * (-128 * 127), 4 * (-128 * -128)   # -65 024 … +65 536

SERIAL_FACTORY = serial.Serial          # swapped by the test bench; never faked in the app

# ───────────────────────────── theme ─────────────────────────────
THEMES = {
    'dark': dict(
        bg='#080D16', panel='#0F1622', panel2='#0B111B', raised='#141D2B', input='#0A101A',
        border='#1B2637', border_hi='#2A3950', text='#E5ECF5', text2='#A7B4C6', muted='#6E7D93',
        faint='#3B485C', accent='#2DD4BF', accent_hover='#5EEAD4', accent_text='#5EEAD4',
        on_accent='#03201C', amber='#F5B04A', red='#F87171', green='#34D399', blue='#60A5FA',
        violet='#A78BFA', grid='#172131', pos='#2DD4BF', neg='#F5B04A',
    ),
    'light': dict(
        bg='#EEF1F5', panel='#FFFFFF', panel2='#F6F8FA', raised='#F1F4F8', input='#FFFFFF',
        border='#DCE2EA', border_hi='#C5CED9', text='#142030', text2='#3A4859', muted='#687587',
        faint='#B4BECA', accent='#0E8C82', accent_hover='#0B766E', accent_text='#0B6F67',
        on_accent='#FFFFFF', amber='#B5651A', red='#C43D3D', green='#13845A', blue='#2563EB',
        violet='#7C3AED', grid='#E7ECF2', pos='#0E8C82', neg='#C0711F',
    ),
}
T: dict = dict(THEMES['dark'])
UI_FONT = 'Segoe UI'
MONO = 'Consolas'

AL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
AR = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
AC = Qt.AlignmentFlag.AlignCenter


def C(key: str, alpha: int | None = None) -> QColor:
    c = QColor(T[key])
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def rgba(key: str, a: int) -> str:
    c = QColor(T[key])
    return f'rgba({c.red()},{c.green()},{c.blue()},{a})'


def font(px: int, weight=QFont.Weight.Normal, mono=False) -> QFont:
    f = QFont(MONO if mono else UI_FONT)
    if mono:
        f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def pick_mono() -> str:
    families = set(QFontDatabase.families())
    for name in ('Cascadia Mono', 'Cascadia Code', 'JetBrains Mono', 'Consolas'):
        if name in families:
            return name
    return 'Courier New'


# ───────────────────────────── math helpers ─────────────────────────────
def dot4(a, b) -> int:
    return sum(x * y for x, y in zip(a, b))


def packed(v) -> int:
    return sum((x & 0xFF) << (8 * i) for i, x in enumerate(v))


def hex32(v: int) -> str:
    return f'0x{v & 0xFFFFFFFF:08X}'


def signed_bits(v: int) -> int:
    return (v if v >= 0 else ~v).bit_length() + 1


def nice_ceiling(m: float) -> float:
    if m <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(m))
    for f in (1, 1.5, 2, 3, 4, 5, 6, 8, 10):
        if f * exp >= m:
            return f * exp
    return 10 * exp


def fmt_tick(v: float) -> str:
    if v == 0:
        return '0'
    if abs(v) >= 1000:
        return f'{v / 1000:+g}k'
    return f'{v:+g}'


def directed_vectors():
    """Hand-picked corner cases: known demo values, INT8 extremes, one-hot lanes
    (catch byte-order / lane wiring faults) and cross-lane zeros (catch lane swaps)."""
    v = [
        ([1, 2, 3, 4], [5, 6, 7, 8]), ([-1, 2, -3, 4], [5, -6, 7, -8]),
        ([-1, 1, 127, -128], [-2, 3, 2, -1]), ([0] * 4, [0] * 4),
        ([127] * 4, [127] * 4), ([-128] * 4, [-128] * 4), ([-128] * 4, [127] * 4),
        ([127] * 4, [-128] * 4), ([1] * 4, [-1] * 4), ([-1] * 4, [-1] * 4),
        ([127, -128, 127, -128], [-128, 127, -128, 127]), ([1, 2, 4, 8], [1, 16, 32, 64]),
    ]
    for lane in range(4):
        for x, y in ((-128, -128), (127, -128), (-1, 1), (85, -86)):
            a, b = [0] * 4, [0] * 4
            a[lane], b[lane] = x, y
            v.append((a, b))
        a, b = [0] * 4, [0] * 4
        a[lane], b[(lane + 1) % 4] = 100, 100
        v.append((a, b))
    return v


# ───────────────────────────── serial worker (own thread) ─────────────────────────────
class ProtocolError(Exception):
    def __init__(self, msg, kind='protocol'):
        super().__init__(msg)
        self.kind = kind


class SerialLink(QObject):
    """Owns the serial port. Lives in a QThread; every slot runs off the GUI thread."""
    opened = Signal(str)
    closed = Signal(str)
    sent = Signal(object)            # emitted right after the frame is really written
    transaction = Signal(object)
    batchProgress = Signal(int, int)
    batchFinished = Signal(object)

    def __init__(self):
        super().__init__()
        self._ser = None
        self._port = None
        self.stop_event = threading.Event()

    def close_quiet(self):
        try:
            if self._ser is not None:
                self._ser.close()
        except Exception:
            pass
        self._ser = None

    @Slot(str)
    def open_port(self, port: str):
        self.close_quiet()
        try:
            ser = SERIAL_FACTORY(port, BAUD, bytesize=8, parity='N', stopbits=1,
                                 timeout=RX_TIMEOUT_S, write_timeout=1.0)
            time.sleep(0.12)
            ser.reset_input_buffer()
            self._ser, self._port = ser, port
            self.opened.emit(port)
        except (OSError, ValueError, serial.SerialException) as e:
            hint = ' Is another program (terminal, old dashboard) holding the port?' \
                if 'denied' in str(e).lower() or 'busy' in str(e).lower() else ''
            self.closed.emit(f'Could not open {port}: {e}.{hint}')

    @Slot()
    def close_port(self):
        was = self._ser is not None
        self.close_quiet()
        if was:
            self.closed.emit('Disconnected by user')

    def _transact(self, a, b) -> dict:
        packet = bytes([TX_HEADER] + [v & 0xFF for v in a + b])
        out = {'tx': packet, 'rx': b'', 'ok': False, 'port': self._port,
               'status': None, 'actual': None, 'rtt_ms': None, 'error': '', 'kind': ''}
        if self._ser is None:
            out.update(error='Serial port is not open.', kind='link')
            return out
        try:
            self._ser.reset_input_buffer()
            t0 = time.perf_counter()
            self._ser.write(packet)
            self._ser.flush()
            self.sent.emit(packet)
            rx = self._ser.read(RX_LEN)
            elapsed = (time.perf_counter() - t0) * 1000
            out['rx'] = bytes(rx)
            if len(rx) != RX_LEN:
                raise ProtocolError(f'Timeout: expected {RX_LEN} response bytes, received {len(rx)}. '
                                    'Check the port and that the DOT4 bitstream is programmed.', 'timeout')
            if rx[0] != RX_HEADER:
                raise ProtocolError(f'Bad response header 0x{rx[0]:02X} (expected 0x5A).')
            out['status'] = rx[1]
            if rx[1] != 0:
                raise ProtocolError(f'FPGA reported a CPU fault (status 0x{rx[1]:02X}).', 'fault')
            out['actual'] = int.from_bytes(rx[2:6], 'little', signed=True)
            out['rtt_ms'] = elapsed
            out['ok'] = True
        except ProtocolError as e:
            out.update(error=str(e), kind=e.kind)
            time.sleep(0.05)
            try:
                self._ser.reset_input_buffer()      # re-synchronise before the next frame
            except Exception:
                pass
        except (OSError, serial.SerialException) as e:
            out.update(error=f'Serial link lost: {e}', kind='link')
            self.close_quiet()
            self.closed.emit(f'Link lost: {e}')
        return out

    @Slot(object)
    def run_single(self, job: dict):
        res = self._transact(job['a'], job['b'])
        res.update(job)
        self.transaction.emit(res)

    @Slot(object)
    def run_batch(self, job: dict):
        self.stop_event.clear()
        vectors = job['vectors']
        n, done = len(vectors), 0
        for i, (a, b) in enumerate(vectors):
            if self.stop_event.is_set():
                break
            res = self._transact(a, b)
            res.update({'a': a, 'b': b, 'mode': 'regression'})
            self.transaction.emit(res)
            done = i + 1
            self.batchProgress.emit(done, n)
            if res['kind'] == 'link':
                break
        self.batchFinished.emit({'done': done, 'total': n, 'stopped': self.stop_event.is_set()})


# ───────────────────────────── painted instruments ─────────────────────────────
class Painted(QWidget):
    """Marker base: repainted on theme change."""


class Led(Painted):
    def __init__(self):
        super().__init__()
        self.setFixedSize(16, 16)
        self.state = 'off'

    def set_state(self, s):
        self.state = s
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        key = {'on': 'green', 'busy': 'amber', 'error': 'red'}.get(self.state, 'faint')
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C(key, 55))
        p.drawEllipse(QRectF(0, 0, 16, 16))
        p.setBrush(C(key))
        p.drawEllipse(QRectF(4, 4, 8, 8))


class LaneChart(Painted):
    """Four signed products as diverging bars, with running partial sums. HOST MODEL."""
    def __init__(self):
        super().__init__()
        self.a, self.b = [0] * 4, [0] * 4
        self.setMinimumHeight(262)
        self.setMinimumWidth(560)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, a, b):
        self.a, self.b = list(a), list(b)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = float(self.width())
        prods = [x * y for x, y in zip(self.a, self.b)]
        partial = list(itertools.accumulate(prods))
        scale = nice_ceiling(max(abs(v) for v in prods) or 1)
        x_expr, plot_l, plot_r = 44.0, 186.0, W - 196.0
        x_prod, x_part = W - 186.0, W - 92.0
        mid, half = (plot_l + plot_r) / 2, (plot_r - plot_l) / 2
        top = 28.0
        row_h = max(42.0, min(66.0, (self.height() - top - 68.0) / 4))
        bottom = top + 4 * row_h

        p.setFont(font(10, QFont.Weight.Bold, True))
        p.setPen(C('muted'))
        p.drawText(QRectF(0, 0, 40, 18), AL, 'LANE')
        p.drawText(QRectF(x_expr, 0, 130, 18), AL, 'Ai x Bi')
        p.drawText(QRectF(x_prod, 0, 86, 18), AR, 'PRODUCT')
        p.drawText(QRectF(x_part, 0, 92, 18), AR, 'Σ PARTIAL')

        for frac in (-1, -0.5, 0, 0.5, 1):
            x = mid + frac * half
            pen = QPen(C('border_hi' if frac == 0 else 'grid'), 1)
            if frac != 0:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(x, top - 4), QPointF(x, bottom))
            p.setPen(C('muted'))
            p.setFont(font(9, mono=True))
            p.drawText(QRectF(x - 32, 2, 64, 14), AC, fmt_tick(frac * scale))

        for i, (a, b, z, s) in enumerate(zip(self.a, self.b, prods, partial)):
            y = top + i * row_h
            cy = y + row_h / 2
            if i % 2 == 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(C('raised', 120))
                p.drawRoundedRect(QRectF(0, y + 3, W, row_h - 6), 6, 6)
            p.setPen(C('muted'))
            p.setFont(font(11, QFont.Weight.Bold, True))
            p.drawText(QRectF(8, y, 36, row_h), AL, f'L{i}')
            p.setPen(C('text'))
            p.setFont(font(14, QFont.Weight.DemiBold, True))
            p.drawText(QRectF(x_expr, y, plot_l - x_expr - 8, row_h), AL, f'{a:+4d} × {b:+4d}')

            key = 'pos' if z > 0 else 'neg' if z < 0 else 'muted'
            width = abs(z) / scale * half
            rect = QRectF(mid if z >= 0 else mid - width, cy - 8, max(width, 2.0), 16)
            g = QLinearGradient(QPointF(mid, cy), QPointF(mid + (width if z >= 0 else -width) + 0.01, cy))
            g.setColorAt(0, C(key, 70))
            g.setColorAt(1, C(key, 235))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(rect, 3, 3)

            p.setPen(C(key if z else 'muted'))
            p.setFont(font(14, QFont.Weight.Bold, True))
            p.drawText(QRectF(x_prod, y, 86, row_h), AR, f'{z:+,d}')
            p.setPen(C('text2'))
            p.setFont(font(13, mono=True))
            p.drawText(QRectF(x_part, y, 84, row_h), AR, f'{s:+,d}')

        y0 = bottom + 12
        p.setPen(QPen(C('border'), 1))
        p.drawLine(QPointF(0, y0), QPointF(W, y0))
        total = sum(prods)
        p.setPen(C('muted'))
        p.setFont(font(10, QFont.Weight.Bold, True))
        p.drawText(QRectF(8, y0 + 10, 360, 16), AL, 'Σ A·B  →  EXPECTED x5')
        p.setPen(C('text2'))
        p.setFont(font(12, mono=True))
        p.drawText(QRectF(8, y0 + 28, 460, 18), AL,
                   f'{hex32(total)}   ·   {signed_bits(total)}-bit signed   ·   range {RESULT_MIN:,} … +{RESULT_MAX:,}')
        p.setPen(C('text'))
        p.setFont(font(32, QFont.Weight.Bold, True))
        p.drawText(QRectF(W - 300, y0 + 4, 292, 46), AR, f'{total:+,d}')


class RegisterStrip(Painted):
    """32-bit register drawn as four byte lanes (MSB left) or as one word."""
    def __init__(self, name, caption, mode):
        super().__init__()
        self.name, self.caption, self.mode = name, caption, mode
        self.bytes = None
        self.word = None
        self.setMinimumHeight(66)
        self.setMinimumWidth(400)
        self.setToolTip(caption)

    def set_bytes(self, vals):
        self.bytes = list(vals)
        self.update()

    def set_word(self, w):
        self.word = w
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = float(self.width()), float(self.height())
        name_w = 104.0
        p.setPen(C('accent_text'))
        p.setFont(font(20, QFont.Weight.Bold, True))
        p.drawText(QRectF(0, 2, name_w, 30), AL, self.name)
        p.setPen(C('muted'))
        p.setFont(font(11, mono=True))
        sub = hex32(packed(self.bytes)) if (self.mode == 'bytes' and self.bytes) else self.caption
        p.drawText(QRectF(0, 34, name_w, 18), AL, sub)

        x0, avail = name_w, W - name_w
        if self.mode == 'bytes':
            gap = 6.0
            cw = (avail - 3 * gap) / 4
            for k in range(4):
                lane = 3 - k
                x = x0 + k * (cw + gap)
                r = QRectF(x, 1, cw, H - 2)
                p.setPen(QPen(C('border_hi'), 1))
                p.setBrush(C('raised'))
                p.drawRoundedRect(r, 6, 6)
                p.setPen(C('muted'))
                p.setFont(font(9, mono=True))
                p.drawText(QRectF(x + 8, 5, cw - 16, 13), AL, f'[{lane * 8 + 7}:{lane * 8}]')
                p.drawText(QRectF(x + 8, 5, cw - 16, 13), AR, f'L{lane}')
                v = self.bytes[lane] if self.bytes else None
                p.setPen(C('text'))
                p.setFont(font(20, QFont.Weight.Bold, True))
                p.drawText(QRectF(x, 18, cw, 26), AC, '--' if v is None else f'{v & 0xFF:02X}')
                if v is not None:
                    p.setPen(C('pos' if v > 0 else 'neg' if v < 0 else 'muted'))
                    p.setFont(font(11, mono=True))
                    p.drawText(QRectF(x, H - 21, cw, 16), AC, f'{v:+d}')
        else:
            r = QRectF(x0, 1, avail, H - 2)
            live = self.word is not None
            p.setPen(QPen(C('accent' if live else 'border_hi'), 1))
            p.setBrush(C('accent', 22) if live else C('raised'))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(C('muted'))
            p.setFont(font(9, mono=True))
            p.drawText(QRectF(x0 + 10, 5, avail - 20, 13), AL, '[31:0]')
            p.drawText(QRectF(x0 + 10, 5, avail - 20, 13), AR, 'SIGNED INT32 · UART')
            if not live:
                p.setFont(font(13, mono=True))
                p.drawText(QRectF(x0, 18, avail, H - 22), AC, '— awaiting FPGA readback —')
            else:
                p.setPen(C('text'))
                p.setFont(font(20, QFont.Weight.Bold, True))
                p.drawText(QRectF(x0 + 12, 18, avail / 2, H - 22), AL, hex32(self.word))
                p.setPen(C('accent_text'))
                p.drawText(QRectF(x0 + avail / 2, 18, avail / 2 - 12, H - 22), AR, f'{self.word:+,d}')


class InstructionView(Painted):
    """Bit-field decode of the DOT4 ROM word. STATIC ROM — derived from the known encoding."""
    FIELDS = [('funct7', 31, 25, 'violet'), ('rs2', 24, 20, 'blue'), ('rs1', 19, 15, 'blue'),
              ('funct3', 14, 12, 'muted'), ('rd', 11, 7, 'green'), ('opcode', 6, 0, 'amber')]

    def __init__(self, word=DOT4_WORD):
        super().__init__()
        self.word = word
        self.setMinimumHeight(92)
        self.setMinimumWidth(420)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = float(self.width())
        bw = W / 32
        bits = format(self.word, '032b')
        y_bits, bh = 16.0, 28.0
        y_name = y_bits + bh + 6
        for name, hi, lo, ck in self.FIELDS:
            x, w = (31 - hi) * bw, (hi - lo + 1) * bw
            col = C(ck)
            p.setPen(QPen(col, 1))
            p.setBrush(C(ck, 30))
            p.drawRoundedRect(QRectF(x + 1.5, y_bits, w - 3, bh), 4, 4)
            p.setFont(font(13, QFont.Weight.Bold, True))
            for bit in range(hi, lo - 1, -1):
                bx = (31 - bit) * bw
                ch = bits[31 - bit]
                p.setPen(C('text') if ch == '1' else C('muted'))
                p.drawText(QRectF(bx, y_bits, bw, bh), AC, ch)
            p.setPen(C('muted'))
            p.setFont(font(9, mono=True))
            p.drawText(QRectF(x + 3, 0, w - 6, 14), AL, str(hi))
            if hi != lo:
                p.drawText(QRectF(x + 3, 0, w - 6, 14), AR, str(lo))
            val = (self.word >> lo) & ((1 << (hi - lo + 1)) - 1)
            shown = {'funct7': f'0x{val:02X}', 'rs2': f'x{val}', 'rs1': f'x{val}',
                     'funct3': str(val), 'rd': f'x{val}', 'opcode': f'0x{val:02X}'}[name]
            p.setPen(col)
            p.setFont(font(10, QFont.Weight.Bold, True))
            p.drawText(QRectF(x, y_name, w, 14), AC, name)
            p.setPen(C('text'))
            p.setFont(font(12, mono=True))
            p.drawText(QRectF(x, y_name + 15, w, 17), AC, shown)


class FrameView(Painted):
    """Raw bytes of the last UART exchange, grouped by field."""
    TX_FIELDS = [('SYNC', 'accent')] + [(f'A{i}', 'blue') for i in range(4)] + [(f'B{i}', 'violet') for i in range(4)]
    RX_CAPS = ['SYNC', 'STAT', '[7:0]', '[15:8]', '[23:16]', '[31:24]']

    def __init__(self):
        super().__init__()
        self.tx = None
        self.rx = None
        self.ok = None
        self.setMinimumHeight(112)
        self.setMinimumWidth(420)

    def set_frames(self, tx, rx, ok):
        self.tx, self.rx, self.ok = tx, rx, ok
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = float(self.width())
        label_w, gap, ch = 82.0, 5.0, 30.0
        cw = min(50.0, (W - label_w - gap * 8) / 9)
        res_key = 'green' if self.ok else 'red'
        rows = [
            ('TX → FPGA', self.tx, [(c, k) for c, k in self.TX_FIELDS], 2.0),
            ('RX ← FPGA', self.rx, [('SYNC', 'accent'), ('STAT', 'amber')] +
             [(c, res_key) for c in self.RX_CAPS[2:]], 60.0),
        ]
        for title, data, fields, y in rows:
            p.setPen(C('text2'))
            p.setFont(font(11, QFont.Weight.Bold, True))
            p.drawText(QRectF(0, y, label_w, ch), AL, title)
            for j, (cap, ck) in enumerate(fields):
                x = label_w + j * (cw + gap)
                r = QRectF(x, y, cw, ch)
                if data is None or j >= len(data):
                    pen = QPen(C('faint'), 1)
                    pen.setStyle(Qt.PenStyle.DashLine)
                    p.setPen(pen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(r, 5, 5)
                    p.setPen(C('faint'))
                    p.setFont(font(13, mono=True))
                    p.drawText(r, AC, '··')
                else:
                    p.setPen(QPen(C(ck, 170), 1))
                    p.setBrush(C(ck, 32))
                    p.drawRoundedRect(r, 5, 5)
                    p.setPen(C('text'))
                    p.setFont(font(14, QFont.Weight.Bold, True))
                    p.drawText(r, AC, f'{data[j]:02X}')
                p.setPen(C('muted'))
                p.setFont(font(9, mono=True))
                p.drawText(QRectF(x - 6, y + ch + 2, cw + 12, 13), AC, cap)


class LatencyPlot(Painted):
    """Host-measured serial round trip per transaction. HOST TIMING."""
    def __init__(self, capacity=400):
        super().__init__()
        self.vals = deque(maxlen=capacity)
        self.setMinimumHeight(200)
        self.setMinimumWidth(360)

    def add(self, v):
        self.vals.append(v)
        self.update()

    def clear(self):
        self.vals.clear()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = float(self.width()), float(self.height())
        l, r, t, b = 46.0, 8.0, 26.0, 20.0
        pw, ph = W - l - r, H - t - b
        p.setPen(C('muted'))
        p.setFont(font(10, QFont.Weight.Bold, True))
        p.drawText(QRectF(0, 0, W, 18), AL, f'HOST ROUND TRIP (ms)  ·  last {len(self.vals)} transactions')
        if not self.vals:
            p.setFont(font(12))
            p.drawText(QRectF(l, t, pw, ph), AC, 'No completed transactions yet')
            return
        vals = list(self.vals)
        ymax = nice_ceiling(max(vals) * 1.15)
        for frac in (0, 0.5, 1):
            y = t + ph - frac * ph
            pen = QPen(C('grid'), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(l, y), QPointF(W - r, y))
            p.setPen(C('muted'))
            p.setFont(font(9, mono=True))
            p.drawText(QRectF(0, y - 7, l - 6, 14), AR, f'{frac * ymax:g}')
        n = len(vals)
        slot = pw / max(n, 60)
        bw = max(1.0, slot * 0.7)
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(vals):
            hgt = max(1.5, v / ymax * ph)
            p.setBrush(C('accent', 200 if i == n - 1 else 120))
            p.drawRect(QRectF(l + i * slot, t + ph - hgt, bw, hgt))
        med = statistics.median(vals)
        y = t + ph - med / ymax * ph
        pen = QPen(C('amber'), 1.4)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawLine(QPointF(l, y), QPointF(W - r, y))
        tag = f' median {med:.2f} ms '
        p.setFont(font(10, QFont.Weight.Bold, True))
        tw = p.fontMetrics().horizontalAdvance(tag) + 8
        box = QRectF(W - r - tw, max(t, y - 20), tw, 16)
        p.setPen(QPen(C('amber'), 1))
        p.setBrush(C('panel'))
        p.drawRoundedRect(box, 4, 4)
        p.setPen(C('amber'))
        p.drawText(box, AC, tag)
        p.setPen(C('muted'))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(l, H - 16, pw, 14), AL, f'wire time floor {WIRE_MS:.2f} ms  ·  rest = USB / driver latency')


# Fixed PCB palette: a board looks like a board in either UI theme.
PCB = dict(board='#0C211D', edge='#1E3E37', silk='#CFE3DD', copper='#B8954A', chip='#10151B',
           chip_edge='#2E3A46', block='#17212C', block_edge='#33465A', metal='#A9B3BD',
           tx='#38BDF8', rx='#4ADE80', fail='#F87171', exec='#FBBF24', led_on='#4ADE80', led_off='#18322A')


def pc(key, alpha=None) -> QColor:
    c = QColor(PCB[key])
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def _poly_len(pts):
    return sum(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(pts, pts[1:]))


def _poly_cut(pts, frac):
    """Return (points up to frac along the polyline, current point)."""
    target = max(0.0, min(1.0, frac)) * _poly_len(pts)
    out, acc = [pts[0]], 0.0
    for a, b in zip(pts, pts[1:]):
        seg = math.hypot(b.x() - a.x(), b.y() - a.y())
        if acc + seg >= target:
            t = (target - acc) / seg if seg else 0.0
            cur = QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)
            out.append(cur)
            return out, cur
        out.append(b)
        acc += seg
    return out, pts[-1]


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class BoardView(Painted):
    """Stylised Arty A7 with the UART path into the FPGA fabric.

    The animation is *event-driven*: the TX leg starts when the worker has really written the
    frame, the execute + RX legs start only after a real reply arrives. It is slowed down to human
    speed (the real round trip is a few ms). LEDs are INFERRED from the reply, never read back."""
    # tx: PC → pin A9 (frame written)   wait: no reply yet   in: A9 → DOT4 (shown only once a reply proves it)
    TX_LEG, IN_LEG, EXEC_LEG, RX_LEG, FAIL_HOLD = 0.8, 0.55, 0.45, 0.9, 1.4

    def __init__(self):
        super().__init__()
        self.setMinimumSize(700, 372)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.connected = False
        self.leds = {'LD4': None, 'LD5': None, 'LD6': None}   # None = unknown
        self.phase = None                                      # tx | wait | exec | rx | done | fail
        self.t0 = 0.0
        self.pending = None
        self.tx_bytes = b''
        self.last = None
        self.streaming = False
        self.dash = 0.0
        self.caption = 'Idle  ·  execute a calculation to watch the real transaction sequence'
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)

    # ── events from the app ───────────────────────────────────────────────
    def set_link(self, on):
        self.connected = on
        self.update()

    def set_streaming(self, on, text=''):
        self.streaming = on
        self.caption = text
        if on:
            self.phase = None
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def start_tx(self, tx):
        if self.streaming:
            return
        self.tx_bytes, self.pending, self.phase = bytes(tx), None, 'tx'
        self.t0 = time.perf_counter()
        self.caption = f'TX  {self.tx_bytes.hex(" ").upper()}   PC → USB → FT2232H → pin A9  ·  frame written'
        self.timer.start()
        self.update()

    def finish(self, res, verdict):
        self.last = (res, verdict)
        if self.streaming:
            self._apply_leds(res)
            self.update()
            return
        self.pending = (res, verdict)
        if self.phase in (None, 'done', 'fail'):
            self.tx_bytes = res['tx']
            self.phase = 'wait'
        if self.phase == 'wait':
            self._after_tx()

    # ── state machine ─────────────────────────────────────────────────────
    def _after_tx(self):
        res, _ = self.pending
        self.t0 = time.perf_counter()
        if res['ok'] or res['kind'] == 'fault':
            self.phase = 'in'
            self.caption = 'Reply received  ·  UART RX → command controller → CPU reset, x2 / x3 loaded'
        else:
            self.phase = 'fail'
            self._apply_leds(res)
            self.caption = f'No valid reply  ·  {res["error"]}'
        self.timer.start()

    def _apply_leds(self, res):
        if res['ok']:
            self.leds = {'LD4': True, 'LD5': False, 'LD6': True}
        elif res['kind'] == 'fault':
            self.leds = {'LD4': None, 'LD5': True, 'LD6': False}
        else:
            self.leds = {'LD4': None, 'LD5': None, 'LD6': None}

    def _tick(self):
        now = time.perf_counter()
        el = now - self.t0
        if self.streaming:
            self.dash = (self.dash - 1.0) % 20
        elif self.phase == 'tx' and el >= self.TX_LEG:
            self.phase, self.t0 = 'wait', now
            if self.pending:
                self._after_tx()
            else:
                self.caption = 'Frame written  ·  waiting for the 6-byte reply…'
        elif self.phase == 'in' and el >= self.IN_LEG:
            res, _ = self.pending
            self.phase, self.t0 = 'exec', now
            self.caption = ('DOT4 x5, x2, x3 executes (ROM 0x0031028B)  ·  x5 captured' if res['ok']
                            else f'CPU reported a fault (status 0x{res["status"]:02X})')
        elif self.phase == 'exec' and el >= self.EXEC_LEG:
            res, _ = self.pending
            self.phase, self.t0 = 'rx', now
            val = f'x5 = {res["actual"]:+,d}' if res['ok'] else f'status 0x{res["status"]:02X}'
            self.caption = f'RX  {res["rx"].hex(" ").upper()}   {val} → UART TX → pin D10 → FT2232H → USB → PC'
        elif self.phase == 'rx' and el >= self.RX_LEG:
            res, verdict = self.pending
            self.phase = 'done'
            self._apply_leds(res)
            rtt = f'{res["rtt_ms"]:.2f} ms' if res['rtt_ms'] is not None else '—'
            self.caption = (f'{verdict}  ·  real round trip {rtt}  ·  animation slowed for visibility  ·  '
                            f'LEDs inferred from the reply')
            self.timer.stop()
        elif self.phase == 'fail' and el >= self.FAIL_HOLD:
            self.timer.stop()
        self.update()

    # ── geometry ──────────────────────────────────────────────────────────
    def _geo(self):
        W, H = float(self.width()), float(self.height())
        g = {}
        pcb = QRectF(64, 4, W - 70, H - 40)
        cy = pcb.center().y()
        g['pcb'], g['cy'] = pcb, cy
        g['usb'] = QRectF(pcb.left() - 16, cy - 18, 36, 36)
        g['ft'] = QRectF(pcb.left() + 66, cy - 36, 72, 72)
        fs = min(pcb.height() - 34, 286.0)
        fx = max(g['ft'].right() + 104, pcb.left() + pcb.width() * 0.30)
        F = QRectF(fx, cy - fs / 2, fs, fs)
        g['fpga'] = F
        I = F.adjusted(14, 36, -14, -14)
        colw = 66.0
        g['rx'] = QRectF(I.left(), cy - 60, colw, 44)
        g['tx'] = QRectF(I.left(), cy + 16, colw, 44)
        g['ctrl'] = QRectF(I.left() + colw + 12, I.top(), I.width() - colw - 12, 42)
        cpu = QRectF(g['ctrl'].left(), g['ctrl'].bottom() + 10, g['ctrl'].width(), I.bottom() - g['ctrl'].bottom() - 10)
        g['cpu'] = cpu
        g['dot4'] = QRectF(cpu.left() + 10, cpu.top() + 28, cpu.width() - 20, 44)
        g['regs'] = QRectF(cpu.left() + 10, g['dot4'].bottom() + 10, cpu.width() - 20, 30)
        g['mmcm'] = QRectF(I.left(), I.bottom() - 34, colw, 34)
        g['osc'] = QRectF(F.left() - 64, F.bottom() - 52, 40, 24)
        g['a9'] = QPointF(F.left(), g['rx'].center().y())
        g['d10'] = QPointF(F.left(), g['tx'].center().y())
        ft = g['ft']
        xm = (ft.right() + F.left()) / 2
        ya, yb = cy - 14, cy + 14
        g['trace_tx'] = [QPointF(ft.right(), ya), QPointF(xm - 11, ya), QPointF(xm + 11, g['a9'].y()), g['a9']]
        g['trace_rx'] = [g['d10'], QPointF(xm + 11, g['d10'].y()), QPointF(xm - 11, yb), QPointF(ft.right(), yb)]
        pc_pt = QPointF(6, cy)
        rx, ctrl, d4, tx = g['rx'].center(), g['ctrl'].center(), g['dot4'].center(), g['tx'].center()
        g['path_tx'] = [pc_pt, QPointF(ft.left(), cy), ft.center(), QPointF(ft.right(), ya)] + g['trace_tx'][1:]
        g['path_in'] = [g['a9'], rx, QPointF(rx.x(), ctrl.y()), ctrl, QPointF(ctrl.x(), d4.y()), d4]
        lane_x = cpu.left() - 6
        g['path_rx'] = ([d4, QPointF(lane_x, d4.y()), QPointF(lane_x, tx.y()), tx] + g['trace_rx'] +
                        [ft.center(), QPointF(ft.left(), cy), pc_pt])
        R = QRectF(F.right() + 34, pcb.top() + 26, pcb.right() - F.right() - 52, pcb.height() - 52)
        g['ledzone'] = R
        return g

    # ── painting ──────────────────────────────────────────────────────────
    def _chip(self, p, r, title, sub, pins=True):
        if pins:
            p.setPen(QPen(pc('metal'), 2))
            n = 7
            for k in range(n):
                t = r.top() + r.height() * (k + 1) / (n + 1)
                s = r.left() + r.width() * (k + 1) / (n + 1)
                p.drawLine(QPointF(r.left() - 5, t), QPointF(r.left(), t))
                p.drawLine(QPointF(r.right(), t), QPointF(r.right() + 5, t))
                p.drawLine(QPointF(s, r.top() - 5), QPointF(s, r.top()))
                p.drawLine(QPointF(s, r.bottom()), QPointF(s, r.bottom() + 5))
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor('#1A222B'))
        g.setColorAt(1, pc('chip'))
        p.setPen(QPen(pc('chip_edge'), 1))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(r, 5, 5)
        p.setPen(pc('silk', 225))
        p.setFont(font(11, QFont.Weight.Bold, True))
        p.drawText(QRectF(r.left(), r.center().y() - 16, r.width(), 16), AC, title)
        p.setPen(pc('silk', 130))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(r.left(), r.center().y(), r.width(), 14), AC, sub)

    def _block(self, p, r, title, sub=None, lit=None):
        col = {'tx': pc('tx'), 'rx': pc('rx'), 'exec': pc('exec'), 'fail': pc('fail')}.get(lit)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pc('block'))                  # opaque base hides trails routed underneath
        p.drawRoundedRect(r, 5, 5)
        p.setPen(QPen(col if col else pc('block_edge'), 1.3 if col else 1))
        p.setBrush(QColor(col.red(), col.green(), col.blue(), 46) if col else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 5, 5)
        p.setPen(pc('silk', 235) if col else pc('silk', 190))
        p.setFont(font(10, QFont.Weight.Bold, True))
        if sub:
            p.drawText(QRectF(r.left(), r.top() + 4, r.width(), 16), AC, title)
            p.setPen(pc('silk', 130))
            p.setFont(font(9, mono=True))
            p.drawText(QRectF(r.left(), r.top() + 20, r.width(), 14), AC, sub)
        else:
            p.drawText(r, AC, title)

    def _trace(self, p, pts, col, width=1.6, dash=None):
        pen = QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        if dash is not None:
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setDashOffset(dash)
        p.setPen(pen)
        for a, b in zip(pts, pts[1:]):
            p.drawLine(a, b)

    def _dot(self, p, pt, col):
        rg = QRadialGradient(pt, 16)
        rg.setColorAt(0, QColor(col.red(), col.green(), col.blue(), 200))
        rg.setColorAt(1, QColor(col.red(), col.green(), col.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(rg))
        p.drawEllipse(pt, 16, 16)
        p.setBrush(QColor('#FFFFFF'))
        p.drawEllipse(pt, 3.2, 3.2)

    def _led(self, p, center, state, label, meaning, warn=False):
        r = QRectF(center.x() - 9, center.y() - 5, 18, 10)
        if state:
            rg = QRadialGradient(center, 26)
            rg.setColorAt(0, pc('led_on', 190))
            rg.setColorAt(1, pc('led_on', 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(rg))
            p.drawEllipse(center, 26, 26)
        pen = QPen(pc('metal', 160), 1)
        if state is None:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(pc('led_on') if state else pc('led_off'))
        p.drawRoundedRect(r, 2, 2)
        p.setPen(pc('silk', 230))
        p.setFont(font(11, QFont.Weight.Bold, True))
        p.drawText(QRectF(center.x() + 18, center.y() - 16, 44, 16), AL, label)
        state_txt = {True: 'ON', False: 'off', None: 'unknown'}[state] if label != 'LD7' else 'not reported'
        p.setPen(QColor(PCB['fail']) if (warn and state) else pc('silk', 150))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(center.x() + 18, center.y() + 1, 170, 14), AL, f'{meaning} · {state_txt}')

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = self._geo()
        pcb, cy, F = g['pcb'], g['cy'], g['fpga']

        # USB cable from the PC
        cable_col = QColor(PCB['rx']) if self.connected else C('faint')
        p.setPen(QPen(cable_col, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(6, cy), QPointF(g['usb'].left(), cy))
        p.setPen(C('muted'))
        p.setFont(font(10, QFont.Weight.Bold, True))
        p.drawText(QRectF(4, cy - 30, 50, 14), AL, 'PC')
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(4, cy + 10, 56, 14), AL, 'open' if self.connected else 'closed')

        # PCB
        p.setPen(QPen(pc('edge'), 2))
        p.setBrush(pc('board'))
        p.drawRoundedRect(pcb, 14, 14)
        p.setPen(QPen(pc('edge'), 1))
        for hx, hy in ((pcb.left() + 16, pcb.top() + 16), (pcb.right() - 16, pcb.top() + 16),
                       (pcb.left() + 16, pcb.bottom() - 16), (pcb.right() - 16, pcb.bottom() - 16)):
            p.setBrush(pc('copper', 120))
            p.drawEllipse(QPointF(hx, hy), 7, 7)
            p.setBrush(C('bg'))
            p.drawEllipse(QPointF(hx, hy), 3.5, 3.5)
        p.setPen(pc('silk', 150))
        p.setFont(font(10, QFont.Weight.Bold, True))
        p.drawText(QRectF(pcb.left() + 32, pcb.top() + 8, 300, 16), AL, 'ARTY A7-35T  ·  stylised schematic view')

        # copper traces
        ft = g['ft']
        self._trace(p, [QPointF(g['usb'].right(), cy - 5), QPointF(ft.left(), cy - 5)], pc('copper', 200))
        self._trace(p, [QPointF(g['usb'].right(), cy + 5), QPointF(ft.left(), cy + 5)], pc('copper', 200))
        self._trace(p, g['trace_tx'], pc('copper', 200))
        self._trace(p, g['trace_rx'], pc('copper', 200))
        osc = g['osc']
        self._trace(p, [QPointF(osc.right(), osc.center().y()), QPointF(F.left(), osc.center().y())], pc('copper', 160))
        R = g['ledzone']
        led_y = [R.top() + 20 + k * 44 for k in range(4)]
        for k, y in enumerate(led_y):
            self._trace(p, [QPointF(F.right(), F.top() + 60 + k * 26), QPointF(F.right() + 14, F.top() + 60 + k * 26),
                            QPointF(R.left() - 6, y), QPointF(R.left() + 4, y)], pc('copper', 140), 1.2)
        p.setPen(pc('silk', 150))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(g['a9'].x() - 34, g['a9'].y() - 15, 30, 12), AR, 'A9')
        p.drawText(QRectF(g['d10'].x() - 34, g['d10'].y() + 3, 30, 12), AR, 'D10')
        xm = (ft.right() + F.left()) / 2
        p.drawText(QRectF(xm - 40, cy - 66, 80, 12), AC, 'UART  115200 8N1')

        # USB connector
        u = g['usb']
        mg = QLinearGradient(u.topLeft(), u.bottomLeft())
        mg.setColorAt(0, QColor('#D5DBE1'))
        mg.setColorAt(1, QColor('#7D8791'))
        p.setPen(QPen(QColor('#5B646D'), 1))
        p.setBrush(QBrush(mg))
        p.drawRoundedRect(u, 4, 4)
        p.setPen(QColor('#2A3036'))
        p.setFont(font(8, QFont.Weight.Bold, True))
        p.drawText(u, AC, 'USB')

        self._chip(p, ft, 'FT2232H', 'USB-UART')
        p.setPen(QPen(QColor('#5B646D'), 1))
        p.setBrush(QColor('#C7CED5'))
        p.drawRoundedRect(osc, 3, 3)
        p.setPen(QColor('#2A3036'))
        p.setFont(font(8, QFont.Weight.Bold, True))
        p.drawText(osc, AC, '100MHz')

        # FPGA package + fabric
        fg = QLinearGradient(F.topLeft(), F.bottomRight())
        fg.setColorAt(0, QColor('#1B232D'))
        fg.setColorAt(1, QColor('#0D1217'))
        p.setPen(QPen(pc('chip_edge'), 1.5))
        p.setBrush(QBrush(fg))
        p.drawRoundedRect(F, 10, 10)
        p.setPen(pc('silk', 220))
        p.setFont(font(11, QFont.Weight.Bold, True))
        p.drawText(QRectF(F.left() + 14, F.top() + 8, F.width() - 28, 16), AL, 'ARTIX-7  XC7A35T')
        p.setPen(pc('silk', 120))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(F.left() + 14, F.top() + 8, F.width() - 28, 16), AR, 'FPGA fabric')

        ph = self.phase
        res = self.pending[0] if self.pending else None
        el = time.perf_counter() - self.t0
        good = bool(res and res['ok'])
        ret_key = 'rx' if good else 'fail'
        replied = ph in ('in', 'exec', 'rx', 'done')       # fabric activity is shown only after a real reply
        lit_rx = 'tx' if replied else None
        lit_exec = ('exec' if good else 'fail') if ph in ('exec', 'rx', 'done') else None
        lit_out = ret_key if ph in ('rx', 'done') else None
        if self.streaming:
            lit_rx, lit_exec, lit_out = 'tx', 'exec', 'rx'

        # trails first, so the fabric blocks sit on top of them
        dots = []
        if self.streaming:
            self._trace(p, g['path_tx'] + g['path_in'][1:], pc('tx', 210), 2.4, self.dash)
            self._trace(p, g['path_rx'], pc('rx', 210), 2.4, self.dash)
        elif ph:
            if ph == 'tx':
                pts, cur = _poly_cut(g['path_tx'], _ease(el / self.TX_LEG))
                self._trace(p, pts, pc('tx', 220), 2.6)
                dots.append((cur, pc('tx')))
            else:
                self._trace(p, g['path_tx'], pc('tx', 120), 2.2)
            if ph == 'wait':
                dots.append((g['a9'], pc('exec')))
            if ph == 'in':
                pts, cur = _poly_cut(g['path_in'], _ease(el / self.IN_LEG))
                self._trace(p, pts, pc('tx', 220), 2.6)
                dots.append((cur, pc('tx')))
            elif ph in ('exec', 'rx', 'done'):
                self._trace(p, g['path_in'], pc('tx', 120), 2.2)
            if ph == 'rx':
                pts, cur = _poly_cut(g['path_rx'], _ease(el / self.RX_LEG))
                self._trace(p, pts, pc(ret_key, 220), 2.6)
                dots.append((cur, pc(ret_key)))
            elif ph == 'done':
                self._trace(p, g['path_rx'], pc(ret_key, 130), 2.2)

        self._block(p, g['rx'], 'UART', 'RX', lit_rx)
        self._block(p, g['tx'], 'UART', 'TX', lit_out)
        self._block(p, g['ctrl'], 'CMD / EXEC CONTROLLER', 'A5 + 8 B → load x2, x3', lit_rx)
        cpu = g['cpu']
        p.setPen(QPen(pc('block_edge'), 1))
        p.setBrush(pc('block', 160))
        p.drawRoundedRect(cpu, 6, 6)
        p.setPen(pc('silk', 200))
        p.setFont(font(10, QFont.Weight.Bold, True))
        p.drawText(QRectF(cpu.left() + 10, cpu.top() + 6, cpu.width() - 20, 16), AL, 'RISC-V CPU')
        p.setPen(pc('silk', 120))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(cpu.left() + 10, cpu.top() + 6, cpu.width() - 20, 16), AR, '50 MHz')
        pulse = 0.5 + 0.5 * math.sin(time.perf_counter() * 14) if ph == 'exec' else 1.0
        if lit_exec and ph == 'exec':
            col = pc('exec' if lit_exec == 'exec' else 'fail')
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), int(70 * pulse)))
            p.drawRoundedRect(g['dot4'].adjusted(-6, -6, 6, 6), 8, 8)
        self._block(p, g['dot4'], 'DOT4 UNIT', '4 × INT8 multiply → Σ', lit_exec)
        regs = g['regs']
        rw = (regs.width() - 16) / 3
        for k, (nm, key) in enumerate((('x2', lit_rx), ('x3', lit_rx), ('x5', lit_out))):
            self._block(p, QRectF(regs.left() + k * (rw + 8), regs.top(), rw, regs.height()), nm, None, key)
        self._block(p, g['mmcm'], 'MMCM', '100→50', None)

        for pt, col in dots:
            self._dot(p, pt, col)
        if ph == 'fail':      # we only know nothing valid came back, not where it went wrong
            c = g['a9']
            p.setPen(QPen(pc('fail'), 2))
            p.setBrush(pc('board'))
            p.drawEllipse(c, 10, 10)
            p.setPen(pc('fail'))
            p.setFont(font(12, QFont.Weight.Bold, True))
            p.drawText(QRectF(c.x() - 10, c.y() - 10, 20, 20), AC, '?')
            p.setFont(font(9, QFont.Weight.Bold, True))
            p.drawText(QRectF(c.x() - 90, c.y() + 12, 84, 14), AR, 'no valid reply')

        # LEDs + button (inferred)
        p.setPen(pc('silk', 160))
        p.setFont(font(9, QFont.Weight.Bold, True))
        p.drawText(QRectF(R.left(), R.top() - 18, R.width(), 14), AL, 'STATUS LEDS  ·  INFERRED')
        leds = [('LD4', self.leds['LD4'], 'calc done', False), ('LD5', self.leds['LD5'], 'CPU fault', True),
                ('LD6', self.leds['LD6'], 'DOT4 executed', False), ('LD7', None, 'heartbeat', False)]
        for (name, st, meaning, warn), y in zip(leds, led_y):
            self._led(p, QPointF(R.left() + 14, y), st, name, meaning, warn)
        by = led_y[-1] + 52
        if by + 30 < pcb.bottom():
            b = QRectF(R.left() + 2, by, 26, 26)
            p.setPen(QPen(pc('metal'), 1))
            p.setBrush(QColor('#2B333C'))
            p.drawRoundedRect(b, 4, 4)
            p.setBrush(QColor('#11161B'))
            p.drawEllipse(b.center(), 8, 8)
            p.setPen(pc('silk', 230))
            p.setFont(font(11, QFont.Weight.Bold, True))
            p.drawText(QRectF(b.right() + 10, by - 2, 120, 16), AL, 'BTN0')
            p.setPen(pc('silk', 150))
            p.setFont(font(9, mono=True))
            p.drawText(QRectF(b.right() + 10, by + 13, 140, 14), AL, 'system / CPU reset')

        # caption
        p.setPen(C('text2'))
        p.setFont(font(12, mono=True))
        p.drawText(QRectF(4, self.height() - 30, self.width() - 8, 24), AL,
                   p.fontMetrics().elidedText(self.caption, Qt.TextElideMode.ElideRight, self.width() - 8))


# ───────────────────────────── live camera (real board) ─────────────────────────────
try:
    from PySide6.QtMultimedia import QMediaDevices, QCamera, QMediaCaptureSession, QVideoSink
    HAVE_CAMERA = True
except ImportError:          # QtMultimedia missing from this PySide6 build
    HAVE_CAMERA = False


class CameraView(Painted):
    """Paints live webcam frames plus an optional, clearly-labelled result overlay."""
    def __init__(self):
        super().__init__()
        self.image = None
        self.overlay = True
        self.info = None
        self.message = 'Camera off  ·  press Start to view the real board'
        self.setMinimumSize(360, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_image(self, img):
        self.image = img
        self.update()

    def set_info(self, info):
        self.info = info
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 10, 10)
        p.setClipPath(clip)
        p.fillRect(r, QColor('#05080D'))
        if self.image is None or self.image.isNull():
            c = r.center()
            body = QRectF(c.x() - 34, c.y() - 42, 68, 44)
            p.setPen(QPen(C('faint'), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(body, 8, 8)
            p.drawEllipse(body.center(), 13, 13)
            p.drawRoundedRect(QRectF(body.left() + 8, body.top() - 7, 18, 7), 2, 2)
            p.setPen(QColor('#8592A3'))
            p.setFont(font(12))
            p.drawText(QRectF(r.left() + 16, c.y() + 14, r.width() - 32, 40), AC, self.message)
            return
        img = self.image
        s = min(r.width() / img.width(), r.height() / img.height())
        tw, th = img.width() * s, img.height() * s
        target = QRectF(r.center().x() - tw / 2, r.center().y() - th / 2, tw, th)
        p.drawImage(target, img)
        if not self.overlay:
            return
        # LIVE pill + clock
        pill = QRectF(target.left() + 12, target.top() + 12, 132, 26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(pill, 6, 6)
        blink = int(time.time() * 2) % 2 == 0
        p.setBrush(QColor('#EF4444') if blink else QColor('#7F1D1D'))
        p.drawEllipse(QPointF(pill.left() + 14, pill.center().y()), 5, 5)
        p.setPen(QColor('#FFFFFF'))
        p.setFont(font(11, QFont.Weight.Bold, True))
        p.drawText(pill.adjusted(26, 0, -6, 0), AL, f'LIVE {datetime.now():%H:%M:%S}')
        # result bar (UART readback, same values as the app)
        if self.info:
            bar = QRectF(target.left(), target.bottom() - 46, target.width(), 46)
            p.setBrush(QColor(0, 0, 0, 165))
            p.drawRect(bar)
            ok = self.info['verdict'] == 'PASS'
            p.setPen(QColor('#4ADE80') if ok else QColor('#F87171'))
            p.setFont(font(14, QFont.Weight.Bold, True))
            p.drawText(bar.adjusted(14, 2, -14, -20), AL, f'{self.info["verdict"]}   x5 = {self.info["value"]}')
            p.setPen(QColor('#C9D3DF'))
            p.setFont(font(10, mono=True))
            p.drawText(bar.adjusted(14, 24, -14, -4), AL, self.info['detail'])
            p.setPen(QColor('#8592A3'))
            p.setFont(font(9, mono=True))
            p.drawText(bar.adjusted(14, 2, -14, -20), AR, 'overlay: DOT4 Studio · UART readback')


class CameraPanel(QWidget):
    """Webcam aimed at the real Arty: you see the physical LEDs while results stream in.
    The camera never starts by itself; it is opened only when the user presses Start."""
    def __init__(self, settings, log):
        super().__init__()
        self.settings, self.log = settings, log
        self.camera = None
        self.cams = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(150)
        bar.addWidget(self.combo, 1)
        self.start_btn = QPushButton('Start')
        self.start_btn.clicked.connect(self.toggle)
        bar.addWidget(self.start_btn)
        self.snap_btn = QPushButton('Snapshot')
        self.snap_btn.setToolTip('Save the current frame (with overlay) as PNG')
        self.snap_btn.clicked.connect(self.snapshot)
        self.snap_btn.setEnabled(False)
        bar.addWidget(self.snap_btn)
        self.overlay_box = QCheckBox('Overlay')
        self.overlay_box.setChecked(True)
        self.overlay_box.setToolTip('Burn the last UART result into the video (useful for demo recordings)')
        bar.addWidget(self.overlay_box)
        lay.addLayout(bar)
        self.view = CameraView()
        self.overlay_box.toggled.connect(self._set_overlay)
        lay.addWidget(self.view, 1)
        if not HAVE_CAMERA:
            self.view.message = 'QtMultimedia is not available in this PySide6 install'
            for w in (self.combo, self.start_btn, self.overlay_box):
                w.setEnabled(False)
            return
        self.devices = QMediaDevices(self)
        self.devices.videoInputsChanged.connect(self.refresh)
        self.session = QMediaCaptureSession(self)
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.session.setVideoSink(self.sink)
        self.refresh()

    def _set_overlay(self, on):
        self.view.overlay = on
        self.view.update()

    def refresh(self):
        current = self.combo.currentText() or self.settings.value('camera', '')
        self.cams = list(QMediaDevices.videoInputs())
        self.combo.clear()
        for c in self.cams:
            self.combo.addItem(c.description())
        if not self.cams:
            self.combo.addItem('No camera found')
            self.view.message = 'No camera detected  ·  plug in a USB webcam and aim it at the board'
        idx = self.combo.findText(current)
        self.combo.setCurrentIndex(max(0, idx))
        self.start_btn.setEnabled(bool(self.cams) or self.camera is not None)
        self.view.update()

    def _pick_format(self, dev):
        best = None
        for f in dev.videoFormats():
            res = f.resolution()
            if res.width() <= 1280 and f.maxFrameRate() >= 24:
                if best is None or res.width() * res.height() > best.resolution().width() * best.resolution().height():
                    best = f
        return best

    def toggle(self):
        if self.camera is not None:
            self.stop()
            return
        idx = self.combo.currentIndex()
        if not (0 <= idx < len(self.cams)):
            return
        dev = self.cams[idx]
        self.camera = QCamera(dev, self)
        fmt = self._pick_format(dev)
        if fmt is not None:
            self.camera.setCameraFormat(fmt)
        self.camera.errorOccurred.connect(self._on_error)
        self.session.setCamera(self.camera)
        self.camera.start()
        self.settings.setValue('camera', dev.description())
        self.start_btn.setText('Stop')
        self.combo.setEnabled(False)
        self.snap_btn.setEnabled(True)
        self.view.message = 'Starting camera…'
        self.view.update()
        self.log('INFO', f'Camera started: {dev.description()}')

    def stop(self):
        if self.camera is None:
            return
        self.camera.stop()
        self.session.setCamera(None)
        self.camera.deleteLater()
        self.camera = None
        self.view.set_image(None)
        self.view.message = 'Camera off  ·  press Start to view the real board'
        self.start_btn.setText('Start')
        self.combo.setEnabled(True)
        self.snap_btn.setEnabled(False)
        self.log('INFO', 'Camera stopped')

    def _on_frame(self, frame):
        img = frame.toImage()
        if not img.isNull():
            self.view.set_image(img)

    def _on_error(self, _err, text):
        self.log('ERR', f'Camera error: {text or "unknown"}. On Windows check Settings → Privacy → Camera.')
        self.stop()
        self.view.message = f'Camera error: {text}'
        self.view.update()

    def snapshot(self):
        if self.view.image is None:
            return
        pm = self.view.grab()
        path, _ = QFileDialog.getSaveFileName(self, 'Save snapshot', f'dot4_board_{datetime.now():%Y%m%d_%H%M%S}.png',
                                              'PNG images (*.png)')
        if path and pm.save(path, 'PNG'):
            self.log('OK', f'Snapshot saved to {path}')


def make_logo(size: int) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s, pad = float(size), size * 0.17
    p.setPen(QPen(C('accent'), max(1.5, s * 0.05), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for k in range(4):
        t = pad + (s - 2 * pad) * (k + 1) / 5
        p.drawLine(QPointF(t, 1.5), QPointF(t, pad))
        p.drawLine(QPointF(t, s - pad), QPointF(t, s - 1.5))
        p.drawLine(QPointF(1.5, t), QPointF(pad, t))
        p.drawLine(QPointF(s - pad, t), QPointF(s - 1.5, t))
    body = QRectF(pad, pad, s - 2 * pad, s - 2 * pad)
    g = QLinearGradient(body.topLeft(), body.bottomRight())
    g.setColorAt(0, C('accent'))
    g.setColorAt(1, C('blue'))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(body, s * 0.1, s * 0.1)
    p.setPen(QColor('#04141A'))
    p.setFont(font(max(8, int(s * 0.29)), QFont.Weight.Black, True))
    p.drawText(body, AC, 'D4')
    p.end()
    return pm


# ───────────────────────────── widget helpers ─────────────────────────────
TAG_TEXT = {'fpga': 'FPGA READBACK', 'host': 'HOST MODEL', 'timing': 'HOST TIMING', 'rom': 'STATIC ROM'}


def lbl(text='', role=None) -> QLabel:
    w = QLabel(text)
    if role:
        w.setObjectName(role)
    return w


def make_tag(kind, text=None) -> QLabel:
    w = lbl(text or TAG_TEXT[kind], 'tag')
    w.setProperty('kind', kind)
    return w


def make_card(title, sub=None, tags=()):
    frame = QFrame()
    frame.setObjectName('card')
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 15, 18, 16)
    lay.setSpacing(12)
    head = QHBoxLayout()
    head.setSpacing(10)
    head.addWidget(lbl(title.upper(), 'cardTitle'))
    if sub:
        head.addWidget(lbl(sub, 'cardSub'))
    head.addStretch()
    for t in tags:
        head.addWidget(make_tag(*t) if isinstance(t, tuple) else make_tag(t))
    lay.addLayout(head)
    return frame, lay


def make_tile(key):
    f = QFrame()
    f.setObjectName('tile')
    l = QVBoxLayout(f)
    l.setContentsMargins(12, 9, 12, 9)
    l.setSpacing(2)
    l.addWidget(lbl(key, 'tileKey'))
    v = lbl('—', 'tileVal')
    l.addWidget(v)
    return f, v


def repolish(w, **props):
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)


class IntSpin(QSpinBox):
    """INT8 editor. Ignores the mouse wheel unless focused, so page scrolling never edits values."""
    def __init__(self):
        super().__init__()
        self.setRange(-128, 127)
        self.setAlignment(AC)
        # NB: ButtonSymbols.NoButtons hides the text of QSS-styled spin boxes in Qt 6.x;
        # the buttons are collapsed to zero width in the stylesheet instead.
        self.setFixedHeight(38)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip('Signed INT8 (−128 … +127). Type, or focus and scroll.')

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


def build_qss() -> str:
    t = T
    return f"""
    QWidget {{ color: {t['text']}; font-family: '{UI_FONT}'; font-size: 13px; }}
    QMainWindow, QWidget#surface {{ background: {t['bg']}; }}
    QScrollArea#scroller {{ background: {t['bg']}; border: none; }}
    QLabel {{ background: transparent; }}
    QFrame#card {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 12px; }}
    QFrame#strip {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 10px; }}
    QFrame#tile {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 8px; }}
    QFrame#divider {{ background: {t['border']}; border: none; min-height: 1px; max-height: 1px; }}
    QFrame#vdivider {{ background: {t['border']}; border: none; min-width: 1px; max-width: 1px; }}

    QLabel#appTitle {{ font-size: 21px; font-weight: 700; color: {t['text']}; }}
    QLabel#appSub {{ font-size: 12px; color: {t['muted']}; }}
    QLabel#version {{ font-family: '{MONO}'; font-size: 10px; font-weight: 700; color: {t['accent_text']};
        border: 1px solid {rgba('accent', 120)}; border-radius: 4px; padding: 1px 6px; }}
    QLabel#cardTitle {{ font-size: 12px; font-weight: 800; color: {t['text']}; }}
    QLabel#cardSub {{ font-family: '{MONO}'; font-size: 11px; color: {t['muted']}; }}
    QLabel#colHead {{ font-family: '{MONO}'; font-size: 10px; font-weight: 700; color: {t['muted']}; }}
    QLabel#metaKey {{ font-family: '{MONO}'; font-size: 10px; font-weight: 700; color: {t['muted']}; }}
    QLabel#meta {{ font-family: '{MONO}'; font-size: 12px; color: {t['text2']}; }}
    QLabel#linkText {{ font-family: '{MONO}'; font-size: 12px; font-weight: 700; color: {t['text']}; }}
    QLabel#laneChip {{ font-family: '{MONO}'; font-size: 11px; font-weight: 700; color: {t['text2']};
        background: {t['raised']}; border: 1px solid {t['border']}; border-radius: 5px; padding: 6px 4px; }}
    QLabel#op {{ font-family: '{MONO}'; font-size: 15px; color: {t['muted']}; }}
    QLabel#product {{ font-family: '{MONO}'; font-size: 16px; font-weight: 700; }}
    QLabel#product[sign="pos"] {{ color: {t['pos']}; }}
    QLabel#product[sign="neg"] {{ color: {t['neg']}; }}
    QLabel#product[sign="zero"] {{ color: {t['muted']}; }}
    QLabel#bigFpga {{ font-family: '{MONO}'; font-size: 44px; font-weight: 700; color: {t['accent_text']}; }}
    QLabel#bigFpga[stale="true"] {{ color: {t['faint']}; }}
    QLabel#bigHost {{ font-family: '{MONO}'; font-size: 44px; font-weight: 600; color: {t['text']}; }}
    QLabel#detailKey {{ font-family: '{MONO}'; font-size: 10px; font-weight: 700; color: {t['muted']}; }}
    QLabel#detailVal {{ font-family: '{MONO}'; font-size: 12px; color: {t['text']}; }}
    QLabel#message {{ font-size: 12px; color: {t['text2']}; }}
    QLabel#footnote {{ font-size: 11px; color: {t['muted']}; }}
    QLabel#decode {{ font-family: '{MONO}'; font-size: 12px; color: {t['text2']}; }}
    QLabel#tileKey {{ font-family: '{MONO}'; font-size: 9px; font-weight: 700; color: {t['muted']}; }}
    QLabel#tileVal {{ font-family: '{MONO}'; font-size: 19px; font-weight: 700; color: {t['text']}; }}
    QLabel#kbd {{ font-family: '{MONO}'; font-size: 10px; color: {t['muted']}; border: 1px solid {t['border_hi']};
        border-radius: 4px; padding: 1px 5px; }}

    QLabel#tag {{ font-family: '{MONO}'; font-size: 9px; font-weight: 800; border-radius: 4px; padding: 3px 7px; }}
    QLabel#tag[kind="fpga"] {{ color: {t['accent_text']}; background: {rgba('accent', 26)}; border: 1px solid {rgba('accent', 110)}; }}
    QLabel#tag[kind="host"] {{ color: {t['blue']}; background: {rgba('blue', 24)}; border: 1px solid {rgba('blue', 100)}; }}
    QLabel#tag[kind="timing"] {{ color: {t['amber']}; background: {rgba('amber', 24)}; border: 1px solid {rgba('amber', 100)}; }}
    QLabel#tag[kind="rom"] {{ color: {t['violet']}; background: {rgba('violet', 24)}; border: 1px solid {rgba('violet', 100)}; }}
    QLabel#tag[kind="live"] {{ color: {t['red']}; background: {rgba('red', 24)}; border: 1px solid {rgba('red', 110)}; }}

    QLabel#badge {{ font-family: '{MONO}'; font-size: 13px; font-weight: 800; border-radius: 7px; padding: 7px 14px; }}
    QLabel#badge[state="idle"] {{ color: {t['text2']}; background: {t['raised']}; border: 1px solid {t['border_hi']}; }}
    QLabel#badge[state="busy"] {{ color: {t['amber']}; background: {rgba('amber', 26)}; border: 1px solid {rgba('amber', 140)}; }}
    QLabel#badge[state="pass"] {{ color: {t['green']}; background: {rgba('green', 26)}; border: 1px solid {rgba('green', 150)}; }}
    QLabel#badge[state="fail"] {{ color: {t['red']}; background: {rgba('red', 26)}; border: 1px solid {rgba('red', 150)}; }}

    QPushButton {{ background: {t['raised']}; color: {t['text']}; border: 1px solid {t['border_hi']};
        border-radius: 7px; padding: 7px 14px; font-weight: 600; }}
    QPushButton:hover {{ border-color: {t['accent']}; color: {t['accent_text']}; }}
    QPushButton:pressed {{ background: {rgba('accent', 40)}; }}
    QPushButton:disabled {{ color: {t['faint']}; border-color: {t['border']}; background: {t['panel2']}; }}
    QPushButton#primary {{ background: {t['accent']}; color: {t['on_accent']}; border: 1px solid {t['accent']};
        font-size: 14px; font-weight: 800; padding: 12px 16px; }}
    QPushButton#primary:hover {{ background: {t['accent_hover']}; border-color: {t['accent_hover']}; color: {t['on_accent']}; }}
    QPushButton#primary:disabled {{ background: {rgba('accent', 50)}; color: {t['muted']}; border-color: transparent; }}
    QPushButton#preset {{ font-family: '{MONO}'; font-size: 11px; font-weight: 700; padding: 7px 6px; background: {t['panel2']}; }}
    QPushButton#connect[connected="true"] {{ color: {t['green']}; border-color: {rgba('green', 160)}; background: {rgba('green', 18)}; }}
    QPushButton#stop {{ color: {t['red']}; border-color: {rgba('red', 160)}; background: {rgba('red', 18)}; }}
    QPushButton#icon {{ padding: 6px 10px; font-size: 14px; }}

    QSpinBox {{ font-family: '{MONO}'; font-size: 17px; font-weight: 700; color: {t['text']}; background: {t['input']};
        border: 1px solid {t['border_hi']}; border-radius: 7px; padding: 4px 6px;
        selection-background-color: {rgba('accent', 110)}; selection-color: {t['text']}; }}
    QSpinBox:hover {{ border-color: {rgba('accent', 140)}; }}
    QSpinBox:focus {{ border: 1px solid {t['accent']}; background: {rgba('accent', 14)}; }}
    QSpinBox:disabled {{ color: {t['muted']}; }}
    QSpinBox::up-button, QSpinBox::down-button {{ width: 0px; border: none; }}
    QComboBox {{ font-family: '{MONO}'; font-size: 12px; background: {t['input']}; border: 1px solid {t['border_hi']};
        border-radius: 7px; padding: 6px 10px; min-width: 170px; color: {t['text']}; }}
    QComboBox:hover {{ border-color: {t['accent']}; }}
    QComboBox:disabled {{ color: {t['muted']}; }}
    QComboBox QAbstractItemView {{ background: {t['panel']}; color: {t['text']}; border: 1px solid {t['border_hi']};
        selection-background-color: {rgba('accent', 60)}; outline: 0; padding: 4px; }}
    QCheckBox {{ color: {t['text2']}; spacing: 8px; }}

    QTabWidget::pane {{ border: 1px solid {t['border']}; border-radius: 12px; background: {t['panel']}; top: -1px; }}
    QTabBar {{ background: transparent; }}
    QTabBar::tab {{ background: transparent; color: {t['muted']}; padding: 9px 18px; margin-right: 4px; border: none;
        border-bottom: 2px solid transparent; font-weight: 700; font-size: 12px; }}
    QTabBar::tab:selected {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; }}
    QTabBar::tab:hover {{ color: {t['text']}; }}

    QTableWidget {{ background: {t['panel']}; alternate-background-color: {t['panel2']}; border: 1px solid {t['border']};
        border-radius: 8px; gridline-color: {t['grid']}; selection-background-color: {rgba('accent', 45)};
        selection-color: {t['text']}; font-family: '{MONO}'; font-size: 12px; }}
    QHeaderView::section {{ background: {t['panel2']}; color: {t['muted']}; border: none; border-bottom: 1px solid {t['border']};
        padding: 7px; font-family: '{MONO}'; font-size: 10px; font-weight: 700; }}
    QTableCornerButton::section {{ background: {t['panel2']}; border: none; }}
    QPlainTextEdit#log {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 8px;
        font-family: '{MONO}'; font-size: 12px; padding: 6px; selection-background-color: {rgba('accent', 80)}; }}
    QProgressBar {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 5px; max-height: 10px; min-height: 10px; color: transparent; }}
    QProgressBar::chunk {{ background: {t['accent']}; border-radius: 4px; }}

    QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t['border_hi']}; border-radius: 4px; min-height: 30px; }}
    QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {t['border_hi']}; border-radius: 4px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QStatusBar {{ background: {t['panel2']}; color: {t['muted']}; border-top: 1px solid {t['border']}; font-size: 11px; }}
    QStatusBar::item {{ border: none; }}
    QToolTip {{ background: {t['raised']}; color: {t['text']}; border: 1px solid {t['border_hi']}; padding: 6px; }}
    QMessageBox {{ background: {t['panel']}; }}
    """


def make_palette() -> QPalette:
    pal = QPalette()
    R = QPalette.ColorRole
    for role, key in ((R.Window, 'bg'), (R.WindowText, 'text'), (R.Base, 'input'), (R.AlternateBase, 'panel2'),
                      (R.Text, 'text'), (R.Button, 'raised'), (R.ButtonText, 'text'), (R.Highlight, 'accent'),
                      (R.HighlightedText, 'on_accent'), (R.ToolTipBase, 'raised'), (R.ToolTipText, 'text'),
                      (R.PlaceholderText, 'muted'), (R.Link, 'accent'), (R.Mid, 'border_hi'), (R.Dark, 'border')):
        pal.setColor(role, C(key))
    for role in (R.Text, R.WindowText, R.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, C('muted'))
    return pal


# ───────────────────────────── main window ─────────────────────────────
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
        self._shortcuts()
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
        self.log('INFO', 'DOT4 Studio v5 ready. Protocol A5+A[4]+B[4] → 5A+STATUS+INT32 LE @ 115200 8N1.')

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
        self.statusBar().addPermanentWidget(lbl(
            'Ctrl+Enter execute  ·  Ctrl+R random  ·  Ctrl+T theme  ·  F5 ports  ·  Ctrl+E export   '))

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
        top.addWidget(lbl('v5', 'version'))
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
        self.run_btn = QPushButton('▶  Execute DOT4 on FPGA')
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
        self.reg_btn = QPushButton('▶  Start regression')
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

    def _shortcuts(self):
        for seq, fn in (('Ctrl+Return', self.execute), ('Ctrl+Enter', self.execute),
                        ('Ctrl+R', self.randomize), ('Ctrl+T', self.toggle_theme),
                        ('F5', self.scan_ports), ('Ctrl+E', self.export_csv)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
            sc.activated.connect(fn)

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
            self.reg_btn.setText('■  Stop regression')
            self.reg_btn.setObjectName('stop')
        else:
            self.reg_btn.setText('▶  Start regression')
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
                self.set_badge('✓  PASS', 'pass')
                self.message.setText(f'FPGA x5 = {actual:+,d} matches the independent host reference.')
                self.log('OK', f'PASS  x5 = {actual:+,d}  ·  round trip {res["rtt_ms"]:.2f} ms')
            else:
                self.set_badge('✗  FAIL', 'fail')
                self.message.setText(f'Mismatch: FPGA returned {actual:+,d}, host expects {expected:+,d} '
                                     f'(Δ {actual - expected:+,d}).')
                self.log('WARN', f'FAIL  x5 = {actual:+,d}, expected {expected:+,d}')
        else:
            self.big_fpga.setText('—')
            self.reg_x5.set_word(None)
            self.d_hex.setText('—')
            self.d_rtt.setText('—')
            self.set_badge('!  ERROR', 'fail')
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
            self.set_badge(f'✓  {total}/{total} PASS', 'pass')
            self.message.setText(f'All {total} vectors matched the host reference on real hardware.')
        else:
            self.set_badge('■  STOPPED' if summary['stopped'] and not bt.get('FAIL') and not bt.get('ERROR')
                           else '✗  REGRESSION FAIL', 'idle' if summary['stopped'] else 'fail')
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


def main():
    global MONO
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName('RISC-V DOT4 Studio')
    app.setStyle('Fusion')
    MONO = pick_mono()
    app.setFont(font(13))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
