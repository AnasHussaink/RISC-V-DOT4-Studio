"""Live webcam view of the physical board, with an optional labelled result overlay."""
import time
from datetime import datetime

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton, QCheckBox,
                               QFileDialog, QSizePolicy)

from .theme import C, font, AL, AR, AC
from .instruments import Painted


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
