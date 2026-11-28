"""Small layout helpers shared by the main window."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QFrame, QVBoxLayout, QHBoxLayout, QSpinBox

from .theme import AC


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
    head.addWidget(lbl(title, 'cardTitle'))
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
