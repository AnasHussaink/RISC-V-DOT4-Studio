"""Stylised Arty A7-35T board view with an event-driven UART packet animation."""
import math
import time

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import QSizePolicy

from .theme import C, font, AL, AR, AC
from .instruments import Painted


# Fixed PCB palette: a board looks like a board in either UI theme.
PCB = dict(board='#0C211D', edge='#1E3E37', silk='#CFE3DD', copper='#B8954A', chip='#10151B',
           chip_edge='#2E3A46', block='#17212C', block_edge='#33465A', metal='#A9B3BD',
           tx='#6AAEE6', rx='#6CC870', fail='#E5574E', exec='#E8A33D', led_on='#5BE07A', led_off='#18322A')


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
        # LD7 heartbeat: any valid reply proves the FPGA clock and logic are running, so the drawn LED
        # blinks while that is known. The real blink rate is set by the RTL and is not reported.
        self.alive = False
        self.blink_on = False
        self.blink = QTimer(self)
        self.blink.setInterval(500)
        self.blink.timeout.connect(self._toggle_heartbeat)

    def _toggle_heartbeat(self):
        self.blink_on = not self.blink_on
        self.update()

    def _set_alive(self, alive):
        self.alive = alive
        if alive and not self.blink.isActive():
            self.blink_on = True
            self.blink.start()
        elif not alive:
            self.blink.stop()
            self.blink_on = False

    # ── events from the app ───────────────────────────────────────────────
    def set_link(self, on):
        self.connected = on
        if not on:
            self._set_alive(False)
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
        self._set_alive(res['ok'] or res['kind'] == 'fault')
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
        p.setPen(QColor(PCB['fail']) if (warn and state) else pc('silk', 150))
        p.setFont(font(9, mono=True))
        p.drawText(QRectF(center.x() + 18, center.y() + 1, 190, 14), AL, meaning)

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
        def txt(meaning, st):
            return f'{meaning} · ' + {True: 'ON', False: 'off', None: 'unknown'}[st]
        hb = self.blink_on if self.alive else None
        hb_txt = 'heartbeat · blinking (inferred)' if self.alive else 'heartbeat · unknown'
        leds = [('LD4', self.leds['LD4'], txt('calc done', self.leds['LD4']), False),
                ('LD5', self.leds['LD5'], txt('CPU fault', self.leds['LD5']), True),
                ('LD6', self.leds['LD6'], txt('DOT4 executed', self.leds['LD6']), False),
                ('LD7', hb, hb_txt, False)]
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
