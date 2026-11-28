"""Custom-painted instrument widgets: lane chart, registers, instruction decode, frames, latency."""
import itertools
import statistics
from collections import deque

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QPen, QFont
from PySide6.QtWidgets import QWidget, QSizePolicy

from .theme import C, font, AL, AR, AC
from .protocol import (DOT4_WORD, WIRE_MS, RESULT_MIN, RESULT_MAX, hex32, packed, signed_bits,
                       nice_ceiling, fmt_tick)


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
                p.drawRect(QRectF(0, y + 3, W, row_h - 6))
            p.setPen(C('muted'))
            p.setFont(font(11, QFont.Weight.Bold, True))
            p.drawText(QRectF(8, y, 36, row_h), AL, f'L{i}')
            p.setPen(C('text'))
            p.setFont(font(14, QFont.Weight.DemiBold, True))
            p.drawText(QRectF(x_expr, y, plot_l - x_expr - 8, row_h), AL, f'{a:+4d} × {b:+4d}')

            key = 'pos' if z > 0 else 'neg' if z < 0 else 'muted'
            width = abs(z) / scale * half
            rect = QRectF(mid if z >= 0 else mid - width, cy - 8, max(width, 2.0), 16)
            p.setPen(QPen(C(key), 1))
            p.setBrush(C(key, 140))
            p.drawRect(rect)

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
