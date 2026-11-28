"""RISC-V DOT4 Studio — restrained, light engineering UI for real Arty A7 UART.

Protocol (unchanged from FPGA):
 request: A5 + 4 signed int8 A bytes + 4 signed int8 B bytes
 response: 5A + status + signed little-endian int32

The visual lane breakdown, x2/x3 packing and expected sum are calculated on
PC. ONLY the returned result/status are FPGA readback. No fabricated live trace.
Requires: py -m pip install PySide6 pyserial
"""
from __future__ import annotations
import csv
import sys
import time
from datetime import datetime

import serial
from serial.tools import list_ports
from PySide6.QtCore import Qt, QThread, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QBrush, QPainterPath
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QGridLayout, QComboBox, QSpinBox, QTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox,
    QAbstractItemView, QScrollArea, QSizePolicy,
)

INK = '#243446'
MUTED = '#718093'
BORDER = '#E0E6EA'
SEA = '#117F78'
SEA_DARK = '#086C67'
SOFT = '#F5F7F8'
ORANGE = '#C4763B'
RED = '#C34E4E'


def label(txt, role=None):
    x = QLabel(txt)
    if role:
        x.setObjectName(role)
    return x


def packed(v):
    return sum((x & 255) << (8*i) for i, x in enumerate(v))


def hex32(v):
    return f'0x{v & 0xffffffff:08X}'


def expected_value(a, b):
    return sum(x*y for x, y in zip(a, b))


def box(padding=18, spacing=10, role='card'):
    w = QFrame()
    w.setObjectName(role)
    l = QVBoxLayout(w)
    l.setContentsMargins(padding, padding, padding, padding)
    l.setSpacing(spacing)
    return w, l


def section(title, sub=None):
    r = QHBoxLayout()
    r.setContentsMargins(0,0,0,0)
    r.addWidget(label(title,'section'))
    if sub:
        r.addSpacing(10)
        r.addWidget(label(sub,'sub'))
    r.addStretch()
    return r


class UARTWorker(QThread):
    completed = Signal(object)
    def __init__(self, port, a, b):
        super().__init__()
        self.port, self.a, self.b = port, a[:], b[:]

    def run(self):
        packet = bytes([0xA5] + [v & 255 for v in self.a + self.b])
        out = {'port':self.port, 'tx':packet.hex(' ').upper(), 'ok':False}
        t0 = time.perf_counter()
        try:
            with serial.Serial(self.port, 115200, timeout=3, write_timeout=2) as uart:
                time.sleep(0.15)
                uart.reset_input_buffer()
                uart.write(packet)
                uart.flush()
                response = uart.read(6)
            out['rx'] = response.hex(' ').upper()
            if len(response) != 6:
                raise RuntimeError(f'Expected six response bytes, received {len(response)}. Check COM port and FPGA firmware.')
            if response[0] != 0x5A:
                raise RuntimeError(f'Unexpected response header 0x{response[0]:02X}.')
            if response[1] != 0:
                raise RuntimeError(f'FPGA reported CPU fault (status 0x{response[1]:02X}).')
            out['actual'] = int.from_bytes(response[2:], 'little', signed=True)
            out['ok'] = True
        except (OSError, RuntimeError, serial.SerialException) as e:
            out['error'] = str(e)
        out['elapsed_ms'] = (time.perf_counter()-t0)*1000
        self.completed.emit(out)


class LaneGraph(QWidget):
    """Own-painted quantitative diagram: four lane products and reduction sum.
    Not a hardware waveform or internal runtime capture."""
    def __init__(self):
        super().__init__()
        self.a = [1,2,3,4]
        self.b = [5,6,7,8]
        self.setMinimumHeight(285)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_data(self, a, b):
        self.a, self.b = list(a),list(b)
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = float(self.width())
        p.setPen(QColor(MUTED))
        p.setFont(QFont('Segoe UI', 9))
        p.drawText(QRectF(10, 2, w-20, 22), Qt.AlignLeft|Qt.AlignVCenter, 'SIGNED MULTIPLY-ACCUMULATE   •   HOST CALCULATION')
        products = [x*y for x,y in zip(self.a,self.b)]
        max_abs = max(1,max(map(abs,products)))
        # 4 horizontal lanes, with a consistent center zero and sign-aware bars
        left_text, plot_l, plot_r, row_h = 12.0, max(172.0,w*.31), w-40.0, 46.0
        mid = (plot_l + plot_r)/2
        half = (plot_r-plot_l)/2-32
        p.setPen(QPen(QColor('#D8E1E6'),1))
        p.drawLine(QPointF(mid, 38),QPointF(mid,218))
        for i,(a,b,z) in enumerate(zip(self.a,self.b,products)):
            y = 48.0+i*row_h
            p.setPen(QColor(INK))
            p.setFont(QFont('Segoe UI', 10, QFont.DemiBold))
            p.drawText(QRectF(left_text,y-10,plot_l-left_text-12,27),Qt.AlignVCenter,f'{a} × {b}')
            width = abs(z)*half/max_abs
            bar_x = mid if z>=0 else mid-width
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(SEA if z>=0 else ORANGE))
            p.drawRoundedRect(QRectF(bar_x,y-4,max(2.5,width),15),3,3)
            p.setPen(QColor(SEA_DARK if z>=0 else ORANGE))
            p.setFont(QFont('Segoe UI', 10, QFont.Bold))
            tx = min(w-45,max(plot_l, bar_x+width+6)) if z>=0 else max(plot_l,bar_x-37)
            p.drawText(QRectF(tx,y-9,43,26),Qt.AlignVCenter,str(z))
            p.setPen(QColor('#B2BCC4'))
            p.setFont(QFont('Segoe UI',8))
            p.drawText(QRectF(11,y+15,100,17),Qt.AlignVCenter,f'LANE {i}')
        p.setPen(QPen(QColor('#DCE4E8'),1))
        p.drawLine(8,236,int(w-8),236)
        p.setPen(QColor(MUTED))
        p.setFont(QFont('Segoe UI', 9))
        p.drawText(QRectF(12,244,w*.6,24),Qt.AlignVCenter,'Σ  SUM OF FOUR PRODUCTS')
        p.setPen(QColor(INK))
        p.setFont(QFont('Segoe UI', 19, QFont.DemiBold))
        p.drawText(QRectF(w*.60,239,w*.36,38),Qt.AlignRight|Qt.AlignVCenter,str(sum(products)))
        p.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('DOT4 Studio  |  RISC-V on Arty A7')
        self.setMinimumSize(1060, 740)
        self.resize(1380, 910)
        self.worker = None
        self.active = None
        self.entries = []
        self.inputs = []
        self.weights = []
        self._build()
        self._style()
        self.scan_ports()
        self.example([1,2,3,4],[5,6,7,8])

    def _build(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setObjectName('scroller')
        content = QWidget()
        content.setObjectName('surface')
        scroll.setWidget(content)
        self.setCentralWidget(scroll)
        base = QVBoxLayout(content)
        base.setContentsMargins(32,26,32,24)
        base.setSpacing(18)

        # Header: visual hierarchy and physical connection, not fake connected state
        header=QHBoxLayout()
        mark=QLabel('D4')
        mark.setObjectName('mark')
        mark.setFixedSize(52,52)
        mark.setAlignment(Qt.AlignCenter)
        header.addWidget(mark)
        titles=QVBoxLayout()
        titles.setSpacing(3)
        titles.addWidget(label('DOT4 Studio','headline'))
        titles.addWidget(label('RISC-V accelerator lab  /  Digilent Arty A7-35T','subtitle'))
        header.addSpacing(12)
        header.addLayout(titles)
        header.addStretch()
        self.port=QComboBox()
        self.port.setFixedWidth(115)
        self.scan=QPushButton('Refresh ports')
        self.scan.clicked.connect(self.scan_ports)
        header.addWidget(label('Serial port','sub'))
        header.addWidget(self.port)
        header.addWidget(self.scan)
        base.addLayout(header)

        # compact system strip
        strip,s=box(13,2,'strip')
        sr=QHBoxLayout()
        self.connection=label('●  Awaiting first transaction','stateMuted')
        sr.addWidget(self.connection)
        sr.addStretch()
        sr.addWidget(label('115200 baud  /  8N1','meta'))
        sr.addSpacing(23)
        sr.addWidget(label('50 MHz configured','meta'))
        sr.addSpacing(23)
        sr.addWidget(label('DOT4  0x0031028B','meta'))
        s.addLayout(sr)
        base.addWidget(strip)

        # top: input workspace + actual output, equal visual importance
        top=QHBoxLayout()
        top.setSpacing(16)
        left,ll=box(20,14)
        ll.addLayout(section('Operands','signed 8-bit integers'))
        ll.addWidget(label('Set the two four-element vectors to send to your FPGA.','description'))
        grid=QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        for col,txt in enumerate(['LANE','INPUT A','WEIGHT B','PRODUCT']):
            grid.addWidget(label(txt,'tiny'),0,col)
        for i in range(4):
            grid.addWidget(label(f'{i+1:02d}','laneIndex'),i+1,0)
            a=QSpinBox(); b=QSpinBox()
            for sp in (a,b):
                sp.setRange(-128,127)
                sp.setAlignment(Qt.AlignCenter)
                sp.setFixedHeight(40)
                sp.valueChanged.connect(self.update_preview)
            self.inputs.append(a);self.weights.append(b)
            grid.addWidget(a,i+1,1)
            grid.addWidget(b,i+1,2)
            prod=label('0','product')
            self.prod_labels = getattr(self,'prod_labels',[])
            self.prod_labels.append(prod)
            grid.addWidget(prod,i+1,3)
        grid.setColumnStretch(1,1)
        grid.setColumnStretch(2,1)
        grid.setColumnStretch(3,1)
        ll.addLayout(grid)
        ex=QHBoxLayout()
        for txt,a,b in [
            ('Example 70',[1,2,3,4],[5,6,7,8]),
            ('Negative −70',[-1,2,-3,4],[5,-6,7,-8]),
            ('INT8 limits',[-1,1,127,-128],[-2,3,2,-1]),
        ]:
            btn=QPushButton(txt); btn.setObjectName('preset')
            btn.clicked.connect(lambda _,a=a,b=b:self.example(a,b))
            ex.addWidget(btn)
        ll.addLayout(ex)
        ll.addWidget(label('Input range: −128 to +127  ·  packed little-endian','footnote'))
        top.addWidget(left, 5)

        right,rr=box(20,13)
        rr.addLayout(section('Hardware result','real FPGA UART readback'))
        self.status=label('Not yet executed','stateMuted')
        rr.addWidget(self.status)
        readings=QHBoxLayout()
        r1=QVBoxLayout();r2=QVBoxLayout()
        r1.addWidget(label('FPGA RETURNED','tiny'))
        self.actual=label('—','number')
        r1.addWidget(self.actual)
        r2.addWidget(label('PYTHON EXPECTED','tiny'))
        self.reference=label('70','numberSecondary')
        r2.addWidget(self.reference)
        readings.addLayout(r1,1);readings.addLayout(r2,1)
        rr.addLayout(readings)
        self.explainer=label('Run an experiment to compare actual hardware with the Python reference.','description')
        self.explainer.setWordWrap(True)
        rr.addWidget(self.explainer)
        self.run=QPushButton('Run calculation on FPGA')
        self.run.setObjectName('run')
        self.run.setFixedHeight(47)
        self.run.clicked.connect(self.execute)
        rr.addWidget(self.run)
        line=QFrame();line.setFrameShape(QFrame.HLine);line.setObjectName('line')
        rr.addWidget(line)
        rr.addLayout(section('Instruction & data','command-side view'))
        for name,description in [('x2','packed input A'),('x3','packed weight B'),('x5','returned result')]:
            row=QHBoxLayout();row.addWidget(label(name,'reg'));row.addWidget(label(description,'sub'));row.addStretch()
            val=label('—','hex')
            setattr(self,f'reg_{name}',val)
            row.addWidget(val)
            rr.addLayout(row)
        self.roundtrip=label('Host serial round trip:  —','footnote')
        rr.addWidget(self.roundtrip)
        rr.addStretch()
        top.addWidget(right,4)
        base.addLayout(top)

        # Visual area: actual quantitative lane plot and interpreted flow
        middle=QHBoxLayout(); middle.setSpacing(16)
        visual,vl=box(20,8)
        vl.addLayout(section('Parallel lane breakdown','visualized from your inputs'))
        self.graph=LaneGraph()
        vl.addWidget(self.graph)
        middle.addWidget(visual,5)
        summary,sl=box(20,11)
        sl.addLayout(section('How the calculation runs'))
        for num,title,desc in [
            ('01','Pack operands','4 signed INT8 values per 32-bit register'),
            ('02','Execute DOT4','Custom instruction reads x2 and x3'),
            ('03','Return result','UART sends CPU x5 as signed int32'),
            ('04','Verify independently','Python compares the received value'),
        ]:
            r=QHBoxLayout();r.setSpacing(11)
            chip=label(num,'step');chip.setFixedWidth(34)
            r.addWidget(chip)
            words=QVBoxLayout();words.setSpacing(1)
            words.addWidget(label(title,'stepTitle'))
            words.addWidget(label(desc,'stepDesc'))
            r.addLayout(words);r.addStretch()
            sl.addLayout(r)
        sl.addStretch()
        sl.addWidget(label('The lane chart and packed operands are host-side models. The FPGA currently returns only status and x5.','footnote'))
        middle.addWidget(summary,4)
        base.addLayout(middle)

        # session history with serial packet panel
        bottom,bl=box(20,12)
        bl.addLayout(section('Experiment history','this session'))
        self.table=QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(['TIME','INPUT A (HEX)','WEIGHT B (HEX)','FPGA RESULT','CHECK'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setFixedHeight(156)
        bl.addWidget(self.table)
        controls=QHBoxLayout()
        self.monitor=label('UART  TX —     RX —','protocol')
        self.monitor.setTextInteractionFlags(Qt.TextSelectableByMouse)
        controls.addWidget(self.monitor,1)
        exp=QPushButton('Export CSV');exp.clicked.connect(self.export_csv)
        clear=QPushButton('Clear history');clear.clicked.connect(self.clear_history)
        controls.addWidget(exp);controls.addWidget(clear)
        bl.addLayout(controls)
        base.addWidget(bottom)
        base.addWidget(label('Hardware status is established only after a valid UART response. Serial round-trip time is not CPU execution time.','footnote'))

    def _style(self):
        self.setStyleSheet(f'''
        QWidget {{ font-family: 'Segoe UI'; font-size: 12px; color: {INK}; }}
        QMainWindow, QScrollArea#scroller, QWidget#surface {{ background: {SOFT}; }}
        QFrame#card {{ background: #FFFFFF; border: 1px solid {BORDER}; border-radius: 11px; }}
        QFrame#strip {{ background: #EAF1EF; border: 1px solid #D7E5E0; border-radius: 9px; }}
        QFrame#line {{ color: {BORDER}; background: {BORDER}; max-height: 1px; border: none; }}
        QLabel#mark {{ background: #E1F2EF; border: 1px solid #C7E6E1; border-radius: 12px; color: {SEA_DARK}; font-size: 19px; font-weight: 800; }}
        QLabel#headline {{ font-size: 28px; font-weight: 750; color: #1C2B39; }}
        QLabel#subtitle {{ font-size: 12px; color: {MUTED}; }}
        QLabel#section {{ font-size: 16px; font-weight: 750; color: #1F3040; }}
        QLabel#description {{ font-size: 12px; color: #5D7080; }}
        QLabel#sub, QLabel#footnote, QLabel#meta {{ color: {MUTED}; font-size: 11px; }}
        QLabel#tiny {{ font-size: 10px; font-weight: 750; letter-spacing: 1px; color: #788896; }}
        QLabel#laneIndex {{ color: #90A0AA; font-family: Consolas; font-weight: 750; }}
        QLabel#product {{ color: {SEA_DARK}; font-family: Consolas; font-size: 14px; font-weight: 750; }}
        QLabel#stateMuted {{ color: #768494; font-weight: 650; }}
        QLabel#stateGood {{ color: {SEA_DARK}; font-weight: 750; }}
        QLabel#stateBad {{ color: {RED}; font-weight: 750; }}
        QLabel#stateWait {{ color: {ORANGE}; font-weight: 750; }}
        QLabel#number {{ font-size: 44px; font-weight: 750; color: {SEA_DARK}; }}
        QLabel#numberSecondary {{ font-size: 44px; font-weight: 650; color: {INK}; }}
        QLabel#reg {{ font-family: Consolas; font-size: 13px; font-weight: 750; color: {SEA_DARK}; }}
        QLabel#hex, QLabel#protocol {{ font-family: Consolas; font-size: 11px; color: #334B5B; }}
        QLabel#step {{ background: #E8F4F1; border-radius: 6px; color: {SEA_DARK}; font-size: 12px; font-weight: 750; padding: 8px; }}
        QLabel#stepTitle {{ font-size: 12px; font-weight: 750; }}
        QLabel#stepDesc {{ font-size: 11px; color: {MUTED}; }}
        QPushButton {{ background: #FFFFFF; border: 1px solid #CAD5DC; border-radius: 7px; padding: 10px 14px; font-weight: 650; }}
        QPushButton:hover {{ background: #ECF3F2; border-color: #7FB9B0; }}
        QPushButton:disabled {{ color: #A6B1B8; background: #F3F5F6; }}
        QPushButton#run {{ color: #FFFFFF; background: {SEA}; border: 1px solid {SEA}; font-size: 13px; font-weight: 750; }}
        QPushButton#run:hover {{ background: {SEA_DARK}; }}
        QPushButton#preset {{ background: #F7FAFA; padding: 8px 10px; font-size: 11px; }}
        QSpinBox, QComboBox {{ border: 1px solid #D0DAE0; background: #FFFFFF; border-radius: 6px; padding: 7px; color: #253B4B; font-size: 13px; font-weight: 650; }}
        QSpinBox:focus, QComboBox:focus {{ border: 1px solid {SEA}; }}
        QComboBox QAbstractItemView {{ background: white; color: {INK}; }}
        QTableWidget {{ background: white; alternate-background-color: #FAFCFC; border: 1px solid {BORDER}; border-radius: 7px; gridline-color: #EEF1F3; selection-background-color: #DDEFEA; }}
        QHeaderView::section {{ background: #F2F6F7; border: 0; border-bottom: 1px solid {BORDER}; padding: 9px; color: #5E7080; font-size: 11px; font-weight: 750; }}
        QTableWidget::item {{ padding: 6px; }}
        QScrollBar:vertical {{ background: #F2F5F6; width: 9px; }}
        QScrollBar::handle:vertical {{ background: #CBD6DC; border-radius: 4px; }}
        ''')

    def _state(self, widget, message, kind='stateMuted'):
        widget.setText(message)
        widget.setObjectName(kind)
        widget.style().unpolish(widget);widget.style().polish(widget)

    def scan_ports(self):
        selected = self.port.currentText() or 'COM5'
        available = [p.device for p in list_ports.comports()]
        self.port.clear();self.port.addItems(available)
        if 'COM5' not in available:
            self.port.addItem('COM5')
        prefer = selected if selected in available else ('COM5' if 'COM5' in available else (available[0] if available else 'COM5'))
        self.port.setCurrentText(prefer)

    def example(self,a,b):
        for sp,v in zip(self.inputs + self.weights, a+b):
            sp.setValue(v)
        self.update_preview()

    def update_preview(self):
        a = [sp.value() for sp in self.inputs]
        b = [sp.value() for sp in self.weights]
        for lab,x,y in zip(self.prod_labels,a,b):
            lab.setText(f'{x*y:+d}')
        self.graph.set_data(a,b)
        self.reference.setText(str(expected_value(a,b)))
        self.reg_x2.setText(hex32(packed(a)))
        self.reg_x3.setText(hex32(packed(b)))
        if self.worker is None or not self.worker.isRunning():
            self.actual.setText('—')
            self.reg_x5.setText('—')
            self._state(self.status,'Inputs not yet verified')
            self.explainer.setText('Run an experiment to compare actual hardware with the Python reference.')
            self.roundtrip.setText('Host serial round trip:  —')

    def execute(self):
        port=self.port.currentText().strip()
        if not port:
            QMessageBox.warning(self,'Select a port','Choose the FPGA serial port first.')
            return
        a=[sp.value() for sp in self.inputs];b=[sp.value() for sp in self.weights]
        self.active={'time':datetime.now().strftime('%H:%M:%S'),'a':a,'b':b,'expect':expected_value(a,b)}
        self.run.setEnabled(False);self.scan.setEnabled(False);self.port.setEnabled(False)
        for sp in self.inputs+self.weights: sp.setEnabled(False)
        self.actual.setText('…')
        self._state(self.status,'Communicating with FPGA…','stateWait')
        self._state(self.connection,f'●  Transaction in progress · {port}','stateWait')
        self.explainer.setText('Sending signed INT8 operands and awaiting the FPGA result.')
        self.worker=UARTWorker(port,a,b)
        self.worker.completed.connect(self.got_result)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def got_result(self,data):
        self.monitor.setText(f'UART  TX {data["tx"]}     RX {data.get("rx","—")}')
        self.roundtrip.setText(f'Host serial round trip:  {data["elapsed_ms"]:.1f} ms (includes USB/PC overhead)')
        if data['ok']:
            actual=data['actual']; passed=actual==self.active['expect']
            self.actual.setText(str(actual));self.reg_x5.setText(hex32(actual))
            self._state(self.connection,f'●  Valid FPGA response received · {data["port"]}','stateGood')
            self._state(self.status,'PASS  ·  Results match' if passed else 'FAIL  ·  Result mismatch','stateGood' if passed else 'stateBad')
            self.explainer.setText(f'FPGA returned {actual}; the independently calculated Python result is {self.active["expect"]}.')
            outcome='PASS' if passed else 'FAIL'
        else:
            actual='—';outcome='ERROR'
            self.actual.setText('—');self.reg_x5.setText('—')
            self._state(self.status,'Communication / device error','stateBad')
            self._state(self.connection,'●  No valid FPGA response','stateBad')
            self.explainer.setText(data.get('error','Unknown UART error'))
        row={
            'time':self.active['time'], 'a_hex':hex32(packed(self.active['a'])),
            'b_hex':hex32(packed(self.active['b'])), 'python':self.active['expect'],
            'fpga':actual, 'status':outcome, 'tx':data['tx'], 'rx':data.get('rx',''),
            'host_roundtrip_ms':f'{data["elapsed_ms"]:.1f}',
        }
        self.entries.append(row)
        ri=self.table.rowCount();self.table.insertRow(ri)
        for col,val in enumerate([row['time'],row['a_hex'],row['b_hex'],str(row['fpga']),row['status']]):
            item=QTableWidgetItem(str(val));item.setTextAlignment(Qt.AlignCenter)
            if col==4:item.setForeground(QColor(SEA if outcome=='PASS' else RED))
            self.table.setItem(ri,col,item)
        self.table.scrollToBottom()

    def finished(self):
        self.run.setEnabled(True);self.scan.setEnabled(True);self.port.setEnabled(True)
        for sp in self.inputs+self.weights:sp.setEnabled(True)
        if self.worker:
            self.worker.deleteLater();self.worker=None

    def export_csv(self):
        if not self.entries:
            QMessageBox.information(self,'Export history','No experiments to export yet.')
            return
        filename,_=QFileDialog.getSaveFileName(self,'Export experiments','dot4_experiments.csv','CSV Files (*.csv)')
        if not filename:return
        try:
            with open(filename,'w',newline='',encoding='utf-8') as f:
                writer=csv.DictWriter(f,fieldnames=list(self.entries[0].keys()))
                writer.writeheader();writer.writerows(self.entries)
        except OSError as e:
            QMessageBox.warning(self,'Could not export',str(e))

    def clear_history(self):
        self.entries.clear();self.table.setRowCount(0)
        self.monitor.setText('UART  TX —     RX —')

    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self,'Experiment in progress','Finish the current UART transaction before closing.')
            event.ignore()
        else:event.accept()


def main():
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setFont(QFont('Segoe UI',10))
    window=MainWindow();window.show()
    sys.exit(app.exec())

if __name__=='__main__':
    main()
