"""Colour themes, fonts, Qt stylesheet and palette.

Design intent: look like an engineering tool (EDA / bench instrument), not a marketing page.
Neutral graphite surfaces, one restrained signal-orange accent, semantic colours used only for
meaning (pass / fail / warning), square-ish corners, no gradients on UI chrome.
"""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPixmap, QPalette

THEMES = {
    'dark': dict(
        bg='#131517', panel='#1A1D20', panel2='#16181B', raised='#212428', input='#101214',
        border='#2A2E33', border_hi='#3A3F46', text='#E3E3DF', text2='#B1B3B0', muted='#7F848A',
        faint='#4A4F56', accent='#E8913A', accent_hover='#F2A35A', accent_text='#F0A458',
        on_accent='#1C1307', amber='#D8B04A', red='#E5574E', green='#62B866', blue='#5E9BD3',
        violet='#A38BD3', grid='#23272B', pos='#5E9BD3', neg='#D9695E',
    ),
    'light': dict(
        bg='#E8E9EB', panel='#FFFFFF', panel2='#F5F6F7', raised='#EFF0F2', input='#FFFFFF',
        border='#D1D4D8', border_hi='#B8BCC2', text='#1C2024', text2='#41474E', muted='#6A7077',
        faint='#B4B9BF', accent='#C8641C', accent_hover='#AF5414', accent_text='#A6500F',
        on_accent='#FFFFFF', amber='#9C7710', red='#BE3A2E', green='#2D8240', blue='#2D6AB0',
        violet='#6950AE', grid='#E5E7EA', pos='#2D6AB0', neg='#BF4F3F',
    ),
}
T: dict = dict(THEMES['dark'])      # mutated in place on theme switch; import the dict, not its values
UI_FONT = 'Segoe UI'
MONO = 'Consolas'                   # replaced by pick_mono() at start-up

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


def make_logo(size: int) -> QPixmap:
    """Flat chip mark: package outline, pins, 'D4'."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s, pad = float(size), size * 0.18
    p.setPen(QPen(C('muted'), max(1.4, s * 0.045), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    for k in range(4):
        t = pad + (s - 2 * pad) * (k + 1) / 5
        p.drawLine(QPointF(t, 2), QPointF(t, pad))
        p.drawLine(QPointF(t, s - pad), QPointF(t, s - 2))
        p.drawLine(QPointF(2, t), QPointF(pad, t))
        p.drawLine(QPointF(s - pad, t), QPointF(s - 2, t))
    body = QRectF(pad, pad, s - 2 * pad, s - 2 * pad)
    p.setPen(QPen(C('accent'), max(1.2, s * 0.04)))
    p.setBrush(C('raised'))
    p.drawRect(body)
    p.setPen(C('accent_text'))
    p.setFont(font(max(8, int(s * 0.27)), QFont.Weight.Bold, True))
    p.drawText(body, AC, 'D4')
    p.end()
    return pm


def build_qss() -> str:
    t = T
    return f"""
    QWidget {{ color: {t['text']}; font-family: '{UI_FONT}'; font-size: 13px; }}
    QMainWindow, QWidget#surface {{ background: {t['bg']}; }}
    QScrollArea#scroller {{ background: {t['bg']}; border: none; }}
    QLabel {{ background: transparent; }}
    QFrame#card {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 6px; }}
    QFrame#strip {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 4px; }}
    QFrame#tile {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 4px; }}
    QFrame#divider {{ background: {t['border']}; border: none; min-height: 1px; max-height: 1px; }}
    QFrame#vdivider {{ background: {t['border']}; border: none; min-width: 1px; max-width: 1px; }}

    QMenuBar {{ background: {t['panel2']}; color: {t['text2']}; border-bottom: 1px solid {t['border']}; padding: 2px 8px; }}
    QMenuBar::item {{ background: transparent; padding: 5px 10px; }}
    QMenuBar::item:selected {{ background: {t['raised']}; color: {t['text']}; }}
    QMenu {{ background: {t['panel']}; color: {t['text']}; border: 1px solid {t['border_hi']}; padding: 4px; }}
    QMenu::item {{ padding: 6px 28px 6px 14px; }}
    QMenu::item:selected {{ background: {rgba('accent', 45)}; }}
    QMenu::item:disabled {{ color: {t['faint']}; }}
    QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 6px; }}

    QLabel#appTitle {{ font-size: 19px; font-weight: 700; color: {t['text']}; }}
    QLabel#appSub {{ font-size: 12px; color: {t['muted']}; }}
    QLabel#version {{ font-family: '{MONO}'; font-size: 10px; color: {t['muted']};
        border: 1px solid {t['border_hi']}; border-radius: 2px; padding: 1px 5px; }}
    QLabel#cardTitle {{ font-size: 13px; font-weight: 700; color: {t['text']}; }}
    QLabel#cardSub {{ font-size: 11px; color: {t['muted']}; }}
    QLabel#colHead {{ font-family: '{MONO}'; font-size: 10px; font-weight: 700; color: {t['muted']}; }}
    QLabel#metaKey {{ font-family: '{MONO}'; font-size: 10px; color: {t['muted']}; }}
    QLabel#meta {{ font-family: '{MONO}'; font-size: 12px; color: {t['text2']}; }}
    QLabel#linkText {{ font-family: '{MONO}'; font-size: 12px; font-weight: 700; color: {t['text']}; }}
    QLabel#laneChip {{ font-family: '{MONO}'; font-size: 11px; font-weight: 700; color: {t['text2']};
        background: {t['raised']}; border: 1px solid {t['border']}; border-radius: 3px; padding: 6px 4px; }}
    QLabel#op {{ font-family: '{MONO}'; font-size: 15px; color: {t['muted']}; }}
    QLabel#product {{ font-family: '{MONO}'; font-size: 16px; font-weight: 700; }}
    QLabel#product[sign="pos"] {{ color: {t['pos']}; }}
    QLabel#product[sign="neg"] {{ color: {t['neg']}; }}
    QLabel#product[sign="zero"] {{ color: {t['muted']}; }}
    QLabel#bigFpga {{ font-family: '{MONO}'; font-size: 42px; font-weight: 700; color: {t['accent_text']}; }}
    QLabel#bigFpga[stale="true"] {{ color: {t['faint']}; }}
    QLabel#bigHost {{ font-family: '{MONO}'; font-size: 42px; font-weight: 600; color: {t['text']}; }}
    QLabel#detailKey {{ font-family: '{MONO}'; font-size: 10px; color: {t['muted']}; }}
    QLabel#detailVal {{ font-family: '{MONO}'; font-size: 12px; color: {t['text']}; }}
    QLabel#message {{ font-size: 12px; color: {t['text2']}; }}
    QLabel#footnote {{ font-size: 11px; color: {t['muted']}; }}
    QLabel#decode {{ font-family: '{MONO}'; font-size: 12px; color: {t['text2']}; }}
    QLabel#tileKey {{ font-family: '{MONO}'; font-size: 9px; color: {t['muted']}; }}
    QLabel#tileVal {{ font-family: '{MONO}'; font-size: 18px; font-weight: 700; color: {t['text']}; }}
    QLabel#kbd {{ font-family: '{MONO}'; font-size: 10px; color: {t['muted']}; border: 1px solid {t['border_hi']};
        border-bottom-width: 2px; border-radius: 3px; padding: 1px 5px; }}

    QLabel#tag {{ font-family: '{MONO}'; font-size: 9px; font-weight: 700; padding: 2px 6px; border: none; border-radius: 0; }}
    QLabel#tag[kind="fpga"] {{ color: {t['accent_text']}; border-left: 3px solid {t['accent']}; background: {rgba('accent', 16)}; }}
    QLabel#tag[kind="host"] {{ color: {t['blue']}; border-left: 3px solid {t['blue']}; background: {rgba('blue', 16)}; }}
    QLabel#tag[kind="timing"] {{ color: {t['amber']}; border-left: 3px solid {t['amber']}; background: {rgba('amber', 16)}; }}
    QLabel#tag[kind="rom"] {{ color: {t['violet']}; border-left: 3px solid {t['violet']}; background: {rgba('violet', 16)}; }}
    QLabel#tag[kind="live"] {{ color: {t['red']}; border-left: 3px solid {t['red']}; background: {rgba('red', 16)}; }}

    QLabel#badge {{ font-family: '{MONO}'; font-size: 12px; font-weight: 700; border-radius: 3px; padding: 6px 12px; }}
    QLabel#badge[state="idle"] {{ color: {t['text2']}; background: {t['raised']}; border: 1px solid {t['border_hi']}; }}
    QLabel#badge[state="busy"] {{ color: {t['amber']}; background: {rgba('amber', 22)}; border: 1px solid {rgba('amber', 130)}; }}
    QLabel#badge[state="pass"] {{ color: {t['green']}; background: {rgba('green', 22)}; border: 1px solid {rgba('green', 140)}; }}
    QLabel#badge[state="fail"] {{ color: {t['red']}; background: {rgba('red', 22)}; border: 1px solid {rgba('red', 140)}; }}

    QPushButton {{ background: {t['raised']}; color: {t['text']}; border: 1px solid {t['border_hi']};
        border-radius: 4px; padding: 6px 13px; font-weight: 600; }}
    QPushButton:hover {{ border-color: {t['accent']}; }}
    QPushButton:pressed {{ background: {rgba('accent', 35)}; }}
    QPushButton:disabled {{ color: {t['faint']}; border-color: {t['border']}; background: {t['panel2']}; }}
    QPushButton#primary {{ background: {t['accent']}; color: {t['on_accent']}; border: 1px solid {t['accent']};
        font-size: 13px; font-weight: 700; padding: 11px 16px; }}
    QPushButton#primary:hover {{ background: {t['accent_hover']}; border-color: {t['accent_hover']}; }}
    QPushButton#primary:disabled {{ background: {rgba('accent', 45)}; color: {t['muted']}; border-color: transparent; }}
    QPushButton#preset {{ font-family: '{MONO}'; font-size: 11px; font-weight: 700; padding: 6px 6px; background: {t['panel2']}; }}
    QPushButton#connect[connected="true"] {{ color: {t['green']}; border-color: {rgba('green', 150)}; }}
    QPushButton#stop {{ color: {t['red']}; border-color: {rgba('red', 150)}; background: {rgba('red', 16)};
        font-weight: 700; padding: 11px 16px; }}

    QSpinBox {{ font-family: '{MONO}'; font-size: 17px; font-weight: 700; color: {t['text']}; background: {t['input']};
        border: 1px solid {t['border_hi']}; border-radius: 3px; padding: 4px 6px;
        selection-background-color: {rgba('accent', 110)}; selection-color: {t['text']}; }}
    QSpinBox:hover {{ border-color: {rgba('accent', 140)}; }}
    QSpinBox:focus {{ border: 1px solid {t['accent']}; }}
    QSpinBox:disabled {{ color: {t['muted']}; }}
    QSpinBox::up-button, QSpinBox::down-button {{ width: 0px; border: none; }}
    QComboBox {{ font-family: '{MONO}'; font-size: 12px; background: {t['input']}; border: 1px solid {t['border_hi']};
        border-radius: 3px; padding: 5px 10px; min-width: 160px; color: {t['text']}; }}
    QComboBox:hover {{ border-color: {t['accent']}; }}
    QComboBox:disabled {{ color: {t['muted']}; }}
    QComboBox QAbstractItemView {{ background: {t['panel']}; color: {t['text']}; border: 1px solid {t['border_hi']};
        selection-background-color: {rgba('accent', 55)}; outline: 0; padding: 2px; }}
    QCheckBox {{ color: {t['text2']}; spacing: 8px; }}

    QTabWidget::pane {{ border: 1px solid {t['border']}; border-radius: 0 6px 6px 6px; background: {t['panel']}; top: -1px; }}
    QTabBar::tab {{ background: {t['panel2']}; color: {t['muted']}; padding: 8px 18px; margin-right: 2px;
        border: 1px solid {t['border']}; border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px;
        font-weight: 600; font-size: 12px; }}
    QTabBar::tab:selected {{ background: {t['panel']}; color: {t['text']}; border-top: 2px solid {t['accent']}; }}
    QTabBar::tab:hover {{ color: {t['text']}; }}

    QTableWidget {{ background: {t['panel']}; alternate-background-color: {t['panel2']}; border: 1px solid {t['border']};
        border-radius: 3px; gridline-color: {t['grid']}; selection-background-color: {rgba('accent', 40)};
        selection-color: {t['text']}; font-family: '{MONO}'; font-size: 12px; }}
    QHeaderView::section {{ background: {t['panel2']}; color: {t['muted']}; border: none; border-bottom: 1px solid {t['border']};
        border-right: 1px solid {t['grid']}; padding: 6px; font-family: '{MONO}'; font-size: 10px; font-weight: 700; }}
    QTableCornerButton::section {{ background: {t['panel2']}; border: none; }}
    QPlainTextEdit#log {{ background: {t['input']}; border: 1px solid {t['border']}; border-radius: 3px;
        font-family: '{MONO}'; font-size: 12px; padding: 6px; selection-background-color: {rgba('accent', 70)}; }}
    QProgressBar {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 2px; max-height: 8px; min-height: 8px; color: transparent; }}
    QProgressBar::chunk {{ background: {t['accent']}; }}

    QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t['border_hi']}; border-radius: 3px; min-height: 30px; }}
    QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {t['border_hi']}; border-radius: 3px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QStatusBar {{ background: {t['panel2']}; color: {t['muted']}; border-top: 1px solid {t['border']}; font-size: 11px; }}
    QStatusBar::item {{ border: none; }}
    QToolTip {{ background: {t['raised']}; color: {t['text']}; border: 1px solid {t['border_hi']}; padding: 5px; }}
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
