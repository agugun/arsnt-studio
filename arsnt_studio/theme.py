"""ResInsight-inspired Qt Widgets styling, vector icons, and status tinting."""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication


LIGHT_PALETTE = {
    'window': '#EEF0F3',
    'surface': '#FFFFFF',
    'surface_alt': '#F5F7FA',
    'panel': '#F3F5F8',
    'header_bg': '#DCE1E8',
    'header_top': '#F7F8FA',
    'header_bottom': '#E4E8EE',
    'border': '#C4CBD4',
    'border_light': '#DCE1E8',
    'text': '#1E242B',
    'text_muted': '#52606D',
    'accent': '#0066B8',
    'accent_hover': '#00559B',
    'accent_soft': '#DCEBFA',
    'tab_inactive': '#E4E8EE',
    'toolbar_bg': '#F3F5F8',
    'statusbar_bg': '#E6EAF0',
    'badge_bg': '#DCEBFA',
    'badge_fg': '#004A87',
    'badge_border': '#9EC5EB',
    'stale_bg': '#FDE8E8',
    'stale_fg': '#9B1C1C',
    'stale_border': '#F8B4B4',
    'ok_bg': '#DEF7EC',
    'ok_fg': '#03543F',
    'ok_border': '#84E1BC',
    'warn_bg': '#FEF3C7',
    'warn_fg': '#8A4B08',
    'warn_border': '#F59E0B',
}

DARK_PALETTE = {
    'window': '#23272E',
    'surface': '#1B1F25',
    'surface_alt': '#21262E',
    'panel': '#282D36',
    'header_bg': '#2E343E',
    'header_top': '#333A45',
    'header_bottom': '#282D36',
    'border': '#3E4654',
    'border_light': '#303742',
    'text': '#E5E9F0',
    'text_muted': '#9AA5B4',
    'accent': '#3B8EEA',
    'accent_hover': '#58A1F0',
    'accent_soft': '#243B55',
    'tab_inactive': '#2A303A',
    'toolbar_bg': '#282D36',
    'statusbar_bg': '#1F242B',
    'badge_bg': '#1E3A5F',
    'badge_fg': '#93C5FD',
    'badge_border': '#3B8EEA',
    'stale_bg': '#4C1D1D',
    'stale_fg': '#FCA5A5',
    'stale_border': '#991B1B',
    'ok_bg': '#14382B',
    'ok_fg': '#6EE7B7',
    'ok_border': '#047857',
    'warn_bg': '#422E0D',
    'warn_fg': '#FCD34D',
    'warn_border': '#B45309',
}

STATUS_TINTS = {
    'light': {
        'ok': ('#E6F4EA', '#135E2D'),
        'warn': ('#FEF3C7', '#8A4B08'),
        'error': ('#FEE2E2', '#9B1C1C'),
        'info': ('#E0F2FE', '#075985'),
        'muted': ('#F1F5F9', '#475569'),
    },
    'dark': {
        'ok': ('#14382B', '#6EE7B7'),
        'warn': ('#422E0D', '#FCD34D'),
        'error': ('#451A1A', '#FCA5A5'),
        'info': ('#16324A', '#7DD3FC'),
        'muted': ('#2B313C', '#9AA5B4'),
    },
}

_STATUS_CATEGORIES = {
    'done': 'ok',
    'ready': 'ok',
    'available': 'ok',
    'resolved': 'ok',
    'addressed': 'ok',
    'active': 'info',
    'in_progress': 'info',
    'qc ready': 'warn',
    'awaiting decision': 'warn',
    'open': 'warn',
    'warning': 'warn',
    'decision': 'warn',
    'stale reference': 'warn',
    'blocked': 'error',
    'failed': 'error',
    'not ready': 'error',
    'required': 'error',
    'missing': 'error',
    'outside workspace scope': 'error',
    'waiting': 'muted',
    'unknown': 'muted',
}


def status_colors(value: str | None, theme: str = 'light') -> tuple[QColor, QColor] | None:
    if not value:
        return None
    category = _STATUS_CATEGORIES.get(value.strip().lower())
    if category is None:
        return None
    bg, fg = STATUS_TINTS['dark' if theme == 'dark' else 'light'][category]
    return QColor(bg), QColor(fg)


def build_stylesheet(theme: str = 'light') -> str:
    p = DARK_PALETTE if theme == 'dark' else LIGHT_PALETTE
    return f"""
    QMainWindow, QWidget {{
        background-color: {p['window']};
        color: {p['text']};
        font-size: 12px;
    }}
    QMainWindow::separator {{
        background-color: {p['border']};
        width: 2px;
        height: 2px;
    }}
    QMainWindow::separator:hover {{
        background-color: {p['accent']};
    }}
    QMenuBar {{
        background-color: {p['panel']};
        border-bottom: 1px solid {p['border']};
        padding: 1px 4px;
    }}
    QMenuBar::item {{
        padding: 4px 8px;
        border-radius: 2px;
        background: transparent;
    }}
    QMenuBar::item:selected {{
        background-color: {p['accent_soft']};
        color: {p['text']};
    }}
    QMenu {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        padding: 3px;
    }}
    QMenu::item {{
        padding: 5px 22px 5px 12px;
        border-radius: 2px;
    }}
    QMenu::item:selected {{
        background-color: {p['accent']};
        color: #FFFFFF;
    }}
    QMenu::separator {{
        height: 1px;
        background: {p['border_light']};
        margin: 4px 6px;
    }}
    QToolBar {{
        background-color: {p['toolbar_bg']};
        border: none;
        border-bottom: 1px solid {p['border']};
        spacing: 4px;
        padding: 3px 6px;
    }}
    QToolBar::separator {{
        width: 1px;
        background-color: {p['border']};
        margin: 3px 5px;
    }}
    QToolButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 3px;
        padding: 3px 7px;
        color: {p['text']};
    }}
    QToolButton:hover {{
        background-color: {p['accent_soft']};
        border-color: {p['badge_border']};
    }}
    QToolButton:pressed {{
        background-color: {p['header_bg']};
    }}
    QToolButton:disabled {{
        color: {p['text_muted']};
    }}
    QDockWidget {{
        titlebar-close-icon: none;
        titlebar-normal-icon: none;
        font-weight: 600;
    }}
    QDockWidget::title {{
        background-color: {p['header_bg']};
        border: 1px solid {p['border']};
        border-bottom: 1px solid {p['border']};
        padding: 5px 8px;
        text-align: left;
        color: {p['text']};
        font-size: 11px;
        font-weight: 700;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['border']};
        background-color: {p['surface']};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {p['tab_inactive']};
        border: 1px solid {p['border']};
        border-bottom: none;
        padding: 4px 8px;
        margin-right: 1px;
        color: {p['text_muted']};
        font-weight: 500;
        font-size: 11px;
    }}
    QTabBar::tab:hover {{
        color: {p['text']};
        background-color: {p['panel']};
    }}
    QTabBar::tab:selected {{
        background-color: {p['surface']};
        color: {p['text']};
        font-weight: 600;
        border-top: 2px solid {p['accent']};
        padding-top: 3px;
    }}
    QTableWidget, QTreeWidget, QTreeView, QPlainTextEdit {{
        background-color: {p['surface']};
        alternate-background-color: {p['surface_alt']};
        border: 1px solid {p['border']};
        gridline-color: {p['border_light']};
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
        outline: 0;
    }}
    QTableWidget::item, QTreeWidget::item, QTreeView::item {{
        padding: 3px 6px;
    }}
    QHeaderView::section {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                    stop:0 {p['header_top']}, stop:1 {p['header_bottom']});
        color: {p['text']};
        border: none;
        border-right: 1px solid {p['border']};
        border-bottom: 1px solid {p['border']};
        padding: 4px 7px;
        font-weight: 600;
        font-size: 11px;
    }}
    QPushButton {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                    stop:0 {p['header_top']}, stop:1 {p['header_bottom']});
        border: 1px solid {p['border']};
        border-radius: 3px;
        padding: 4px 10px;
        color: {p['text']};
        font-weight: 500;
    }}
    QPushButton:hover {{
        border-color: {p['accent']};
        background-color: {p['accent_soft']};
    }}
    QPushButton:pressed {{
        background-color: {p['header_bg']};
    }}
    QPushButton:disabled {{
        color: {p['text_muted']};
        background: {p['panel']};
        border-color: {p['border_light']};
    }}
    QComboBox {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 3px;
        padding: 3px 8px;
        min-height: 20px;
        color: {p['text']};
    }}
    QComboBox:hover {{
        border-color: {p['accent']};
    }}
    QComboBox QAbstractItemView {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}
    QSplitter::handle {{
        background-color: {p['border_light']};
    }}
    QSplitter::handle:hover {{
        background-color: {p['accent']};
    }}
    QStatusBar {{
        background-color: {p['statusbar_bg']};
        border-top: 1px solid {p['border']};
        color: {p['text']};
        font-size: 11px;
    }}
    QStatusBar::item {{
        border: none;
    }}
    QFrame#contextBanner {{
        background-color: {p['panel']};
        border: 1px solid {p['border']};
        border-radius: 2px;
    }}
    QLabel#summaryLabel {{
        color: {p['text']};
        font-weight: 600;
        background: transparent;
    }}
    QLabel#pathLabel {{
        color: {p['text_muted']};
        font-size: 11px;
        background: transparent;
    }}
    QLabel#sectionHint {{
        color: {p['text_muted']};
        font-size: 11px;
        background: transparent;
    }}
    QLabel#readonlyBadge {{
        background-color: {p['badge_bg']};
        color: {p['badge_fg']};
        border: 1px solid {p['badge_border']};
        border-radius: 2px;
        padding: 1px 6px;
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#stateBadge[state="ok"] {{
        background-color: {p['ok_bg']};
        color: {p['ok_fg']};
        border: 1px solid {p['ok_border']};
        border-radius: 2px;
        padding: 1px 6px;
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#stateBadge[state="stale"] {{
        background-color: {p['stale_bg']};
        color: {p['stale_fg']};
        border: 1px solid {p['stale_border']};
        border-radius: 2px;
        padding: 1px 6px;
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#stateBadge[state="idle"] {{
        background-color: {p['panel']};
        color: {p['text_muted']};
        border: 1px solid {p['border']};
        border-radius: 2px;
        padding: 1px 6px;
        font-size: 10px;
        font-weight: 600;
    }}
    QLabel#verdictBadge[verdict="ok"] {{
        background-color: {p['ok_bg']};
        color: {p['ok_fg']};
        border: 1px solid {p['ok_border']};
        border-radius: 3px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#verdictBadge[verdict="warn"] {{
        background-color: {p['warn_bg']};
        color: {p['warn_fg']};
        border: 1px solid {p['warn_border']};
        border-radius: 3px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#verdictBadge[verdict="fail"] {{
        background-color: {p['stale_bg']};
        color: {p['stale_fg']};
        border: 1px solid {p['stale_border']};
        border-radius: 3px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    """


def apply_theme(target, theme: str = 'light') -> None:
    app = QApplication.instance()
    if app is not None:
        app.setStyle('Fusion')
        pal = QPalette()
        p = DARK_PALETTE if theme == 'dark' else LIGHT_PALETTE
        pal.setColor(QPalette.Window, QColor(p['window']))
        pal.setColor(QPalette.WindowText, QColor(p['text']))
        pal.setColor(QPalette.Base, QColor(p['surface']))
        pal.setColor(QPalette.AlternateBase, QColor(p['surface_alt']))
        pal.setColor(QPalette.Text, QColor(p['text']))
        pal.setColor(QPalette.Button, QColor(p['panel']))
        pal.setColor(QPalette.ButtonText, QColor(p['text']))
        pal.setColor(QPalette.Highlight, QColor(p['accent']))
        pal.setColor(QPalette.HighlightedText, QColor('#FFFFFF'))
        app.setPalette(pal)
    target.setStyleSheet(build_stylesheet(theme))


def make_icon(kind: str, color: str = '#3B82C4') -> QIcon:
    """Create crisp 16x16 geometric engineering icons without external assets."""
    size = 16
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    fg = QColor(color)
    pen = QPen(fg, 1.35)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)

    if kind == 'grid':
        # Isometric reservoir grid cube (ResInsight motif)
        top = QPolygonF([QPointF(8, 2), QPointF(14, 5), QPointF(8, 8), QPointF(2, 5)])
        left = QPolygonF([QPointF(2, 5), QPointF(8, 8), QPointF(8, 14), QPointF(2, 11)])
        right = QPolygonF([QPointF(14, 5), QPointF(8, 8), QPointF(8, 14), QPointF(14, 11)])
        painter.setBrush(QColor('#93C5FD'))
        painter.drawPolygon(top)
        painter.setBrush(QColor('#3B82F6'))
        painter.drawPolygon(left)
        painter.setBrush(QColor('#1D4ED8'))
        painter.drawPolygon(right)
    elif kind == 'folder':
        painter.setBrush(QColor('#F6C96E'))
        painter.setPen(QPen(QColor('#9A6B16'), 1.1))
        poly = QPolygonF([QPointF(2, 4), QPointF(6.5, 4), QPointF(8, 5.5), QPointF(14, 5.5),
                          QPointF(14, 13), QPointF(2, 13)])
        painter.drawPolygon(poly)
    elif kind == 'refresh':
        painter.drawArc(QRectF(3, 3, 10, 10), 40 * 16, 280 * 16)
        painter.drawLine(QPointF(11.5, 3.2), QPointF(13.5, 5.5))
        painter.drawLine(QPointF(11.5, 3.2), QPointF(9.5, 5.0))
    elif kind == 'workflow':
        painter.setBrush(QColor('#DCEBFA'))
        painter.drawRoundedRect(QRectF(2.5, 2.5, 4.5, 4.5), 1, 1)
        painter.drawRoundedRect(QRectF(9.0, 9.0, 4.5, 4.5), 1, 1)
        painter.drawLine(QPointF(7.0, 4.8), QPointF(11.2, 4.8))
        painter.drawLine(QPointF(11.2, 4.8), QPointF(11.2, 9.0))
    elif kind == 'data':
        painter.setBrush(QColor('#DCEBFA'))
        painter.drawEllipse(QRectF(3, 2.5, 10, 3.2))
        painter.drawLine(QPointF(3, 4.1), QPointF(3, 12.0))
        painter.drawLine(QPointF(13, 4.1), QPointF(13, 12.0))
        painter.drawArc(QRectF(3, 10.3, 10, 3.2), 180 * 16, 180 * 16)
        painter.drawArc(QRectF(3, 6.5, 10, 3.2), 180 * 16, 180 * 16)
    elif kind == 'inbox':
        painter.setBrush(QColor('#E2E8F0'))
        painter.drawRoundedRect(QRectF(2.5, 3.5, 11, 9.5), 1.5, 1.5)
        painter.drawLine(QPointF(2.5, 8.5), QPointF(6.0, 8.5))
        painter.drawLine(QPointF(6.0, 8.5), QPointF(7.0, 10.2))
        painter.drawLine(QPointF(7.0, 10.2), QPointF(9.0, 10.2))
        painter.drawLine(QPointF(9.0, 10.2), QPointF(10.0, 8.5))
        painter.drawLine(QPointF(10.0, 8.5), QPointF(13.5, 8.5))
    elif kind == 'requests':
        painter.setBrush(QColor('#FEF3C7'))
        painter.setPen(QPen(QColor('#9A6B16'), 1.2))
        painter.drawRoundedRect(QRectF(2.5, 3, 11, 8), 2, 2)
        painter.drawLine(QPointF(5.5, 11), QPointF(4.5, 13.5))
        painter.drawLine(QPointF(4.5, 13.5), QPointF(8.0, 11))
    elif kind == 'feedback':
        painter.setBrush(QColor('#E0F2FE'))
        painter.drawRoundedRect(QRectF(2.5, 2.5, 11, 11), 1.5, 1.5)
        painter.drawLine(QPointF(5, 6), QPointF(11, 6))
        painter.drawLine(QPointF(5, 9), QPointF(9.5, 9))
    elif kind == 'pending':
        painter.setBrush(QColor('#FEF3C7'))
        painter.setPen(QPen(QColor('#B45309'), 1.2))
        painter.drawEllipse(QRectF(2.5, 2.5, 11, 11))
        painter.drawLine(QPointF(8, 5), QPointF(8, 8.2))
        painter.drawLine(QPointF(8, 8.2), QPointF(10.5, 9.5))
    elif kind == 'artifact':
        painter.setBrush(QColor('#FFFFFF'))
        poly = QPolygonF([QPointF(3.5, 2), QPointF(10, 2), QPointF(12.5, 4.5),
                          QPointF(12.5, 14), QPointF(3.5, 14)])
        painter.drawPolygon(poly)
        painter.drawLine(QPointF(5.5, 7), QPointF(10.5, 7))
        painter.drawLine(QPointF(5.5, 10), QPointF(9.5, 10))
    elif kind == 'activity':
        painter.drawLine(QPointF(2.5, 11), QPointF(5.5, 6.5))
        painter.drawLine(QPointF(5.5, 6.5), QPointF(8.5, 9.5))
        painter.drawLine(QPointF(8.5, 9.5), QPointF(13.5, 4.0))
    elif kind == 'handover':
        painter.setBrush(QColor('#DCEBFA'))
        painter.drawRoundedRect(QRectF(5, 4.5, 8.5, 9.5), 1.2, 1.2)
        painter.setBrush(QColor('#FFFFFF'))
        painter.drawRoundedRect(QRectF(2.5, 2.5, 8.5, 9.5), 1.2, 1.2)
    # Study readiness (#284 D5): one shape per Core status, in the icon colour. The shape tells them apart; no
    # colour says good or bad, since these are workflow states, not engineering verdicts.
    elif kind == 'status_not_started':           # an empty circle
        painter.drawEllipse(QRectF(3, 3, 10, 10))
    elif kind == 'status_in_progress':           # a half-filled circle
        painter.drawEllipse(QRectF(3, 3, 10, 10))
        painter.setBrush(fg)
        painter.drawPie(QRectF(3, 3, 10, 10), 90 * 16, 180 * 16)
    elif kind == 'status_ready_for_review':      # a circle with a dot: waits for a person
        painter.drawEllipse(QRectF(3, 3, 10, 10))
        painter.setBrush(fg)
        painter.drawEllipse(QRectF(6.5, 6.5, 3, 3))
    elif kind == 'status_accepted':              # a check mark
        painter.drawLine(QPointF(3, 8.5), QPointF(6.5, 12))
        painter.drawLine(QPointF(6.5, 12), QPointF(13, 4))
    elif kind == 'status_needs_attention':       # a triangle with an exclamation mark
        painter.drawPolygon(QPolygonF([QPointF(8, 2.5), QPointF(14, 13.5), QPointF(2, 13.5)]))
        painter.drawLine(QPointF(8, 6.5), QPointF(8, 10))
        painter.drawPoint(QPointF(8, 12))
    else:
        painter.drawRect(QRectF(3, 3, 10, 10))

    painter.end()
    return QIcon(pixmap)
