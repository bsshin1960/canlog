"""화면 디자인: 전체 스타일시트(QSS), 벡터 아이콘, 요약 카드, 상태 배지."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

NAVY = "#12355b"
BLUE = "#2e7dd7"
GREEN = "#1e9d4d"
ORANGE = "#e08a00"
RED = "#d6362e"
GRAY = "#8a94a6"

# 24x24 선 아이콘 (stroke 방식). {c} 자리에 색이 들어간다.
_SVG = {
    "db": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
          '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
    "sync": '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>'
            '<path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    "alert": '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
             '<path d="M12 9v4"/><path d="M12 17h.01"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
             '<path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/>',
    "excel": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>',
    "pdf": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>'
           '<path d="M8 13h8M8 17h8"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    "chart": '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
    "truck": '<path d="M1 6h13v11H1z"/><path d="M14 10h4l4 4v3h-8z"/><circle cx="6" cy="18.5" r="2"/>'
             '<circle cx="17" cy="18.5" r="2"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "xcircle": '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13"/><path d="M3 6h.01M3 12h.01M3 18h.01"/>',
}
_FILLED = {"dot": '<circle cx="12" cy="12" r="7" fill="{c}" stroke="none"/>'}

_cache: dict = {}


def icon(name: str, color: str = NAVY, size: int = 96) -> QIcon:
    """이름으로 아이콘을 만든다. 그림 모듈이 없거나 실패하면 빈 아이콘을 돌려준다."""
    key = (name, color, size)
    if key in _cache:
        return _cache[key]
    result = QIcon()
    try:
        from PySide6.QtSvg import QSvgRenderer

        if name in _FILLED:
            body = _FILLED[name].format(c=color)
        else:
            body = _SVG[name]
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
        )
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        renderer.render(painter)
        painter.end()
        result = QIcon(pm)
    except Exception:  # noqa: BLE001  (아이콘 때문에 프로그램이 멈추면 안 된다)
        result = QIcon()
    _cache[key] = result
    return result


def svg_source(name: str, color: str = NAVY) -> str:
    """미리보기·시험용: 아이콘의 SVG 원문."""
    body = _FILLED[name].format(c=color) if name in _FILLED else _SVG[name]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def make_card(title: str, color: str, icon_name: str):
    """요약 카드. (카드 위젯, 숫자 라벨, 보조 설명 라벨)을 돌려준다."""
    from PySide6.QtWidgets import QHBoxLayout, QWidget

    card = QFrame()
    card.setObjectName("card")
    outer = QHBoxLayout(card)
    outer.setContentsMargins(16, 12, 16, 12)
    outer.setSpacing(12)
    badge = QLabel()
    badge.setFixedSize(44, 44)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setStyleSheet(f"background:{_tint(color)};border-radius:7px;")
    badge.setPixmap(icon(icon_name, color).pixmap(26, 26))
    outer.addWidget(badge)
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    t = QLabel(title)
    t.setObjectName("cardTitle")
    value = QLabel("0")
    value.setObjectName("cardValue")
    value.setStyleSheet(f"color:{color};")
    sub = QLabel("")
    sub.setObjectName("cardSub")
    lay.addWidget(t)
    lay.addWidget(value)
    lay.addWidget(sub)
    outer.addWidget(box, 1)
    return card, value, sub


def _tint(color: str) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},0.13)"


def set_pill(label: QLabel, ok: bool, text: str) -> None:
    """연결 상태 알약(배지) 모양을 바꾼다."""
    label.setText(text)
    if ok:
        label.setStyleSheet(
            "background:#e6f6ea;color:#1e7a3a;border:1px solid #a9d8b1;border-radius:4px;"
            "padding:4px 14px;font-weight:bold;"
        )
    else:
        label.setStyleSheet(
            "background:#fff4e5;color:#a35f00;border:1px solid #f3c889;border-radius:4px;"
            "padding:4px 14px;font-weight:bold;"
        )


QSS = """
QMainWindow, QDialog { background:#f3f6fb; }
QWidget { color:#1f2430; }
QMenuBar { background:#12355b; color:#ffffff; padding:2px 8px; }
QMenuBar::item { background:transparent; padding:6px 14px; border-radius:1px; color:#ffffff; }
QMenuBar::item:selected { background:#2e5f94; }
QMenu { background:#ffffff; border:1px solid #c9d3e2; padding:6px; }
QMenu::item { padding:7px 30px 7px 12px; border-radius:1px; color:#1f2430; }
QMenu::item:selected { background:#e3eefb; color:#12355b; }
QMenu::item:disabled { color:#9aa5b8; }
QMenu::separator { height:1px; background:#e1e7f0; margin:5px 8px; }
QToolBar { background:#ffffff; border:0; border-bottom:1px solid #d6deea; spacing:2px; padding:6px 12px; }
QToolBar::separator { background:#d6deea; width:1px; margin:8px 10px; }
QToolButton { background:transparent; border:1px solid transparent; border-radius:2px; padding:6px 12px; color:#12355b; }
QToolButton:hover { background:#eaf1fb; border-color:#c5d6ee; }
QToolButton:pressed { background:#d8e6f8; }
QToolButton:disabled { color:#9aa5b8; }
QLabel#logo { color:#12355b; font-size:13pt; font-weight:bold; padding:0 18px 0 4px; }
QLineEdit, QComboBox, QSpinBox { background:#ffffff; border:1px solid #c9d3e2; border-radius:2px; padding:6px 10px;
    selection-background-color:#2e7dd7; selection-color:#ffffff; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border:1px solid #2e7dd7; }
QComboBox::drop-down { border:0; width:24px; }
QComboBox QAbstractItemView { background:#ffffff; border:1px solid #c9d3e2; outline:0;
    selection-background-color:#e3eefb; selection-color:#12355b; }
QPushButton { background:#ffffff; border:1px solid #c9d3e2; border-radius:2px; padding:7px 16px; color:#12355b; }
QPushButton:hover { background:#eaf1fb; border-color:#9fbde6; }
QPushButton:pressed { background:#d8e6f8; }
QPushButton:default, QPushButton[primary="true"] { background:#12355b; color:#ffffff; border:1px solid #12355b; }
QPushButton:default:hover, QPushButton[primary="true"]:hover { background:#1d4a7c; }
QPushButton:flat { border:0; background:transparent; padding:4px 10px; border-radius:3px; }
QPushButton:flat:hover { background:#eef4fc; }
QPushButton:disabled { color:#9aa5b8; background:#f0f3f8; border-color:#dde4ef; }
QTableView, QTableWidget { background:#ffffff; border:1px solid #d6deea; border-radius:3px; gridline-color:#edf1f7;
    alternate-background-color:#f7f9fd; selection-background-color:#d9e8fb; selection-color:#12355b; outline:0; }
QTableView::item, QTableWidget::item { padding:1px 2px; border:0; }
QHeaderView::section { background:#e8eef7; color:#12355b; font-weight:bold; border:0;
    border-right:1px solid #d6deea; border-bottom:1px solid #c9d3e2; padding:2px 2px; }
QHeaderView::section:first { border-top-left-radius:3px; }
QTableCornerButton::section { background:#e8eef7; border:0; }
QTreeWidget { background:#ffffff; border:1px solid #c9d3e2; border-radius:4px; padding:4px 4px 4px 2px; outline:0; }
QTreeWidget::branch { background:transparent; }
QTreeWidget::branch:selected { background:#d9e8fb; }
QTreeWidget::branch:hover:!selected { background:#eef4fc; }
QTreeWidget::item { padding:6px 4px; border-radius:2px; }
QTreeWidget::item:selected { background:#d9e8fb; color:#12355b; }
QTreeWidget::item:hover:!selected { background:#eef4fc; }
QPlainTextEdit, QListWidget { background:#ffffff; border:1px solid #d6deea; border-radius:3px; padding:6px; outline:0; }
QListWidget::item { padding:5px 6px; border-radius:2px; }
QListWidget::item:selected { background:#d9e8fb; color:#12355b; }
QTabWidget::pane { border:1px solid #d6deea; border-radius:3px; background:#ffffff; top:-1px; }
QTabBar::tab { background:transparent; color:#5b6475; padding:9px 20px; border:0; border-bottom:3px solid transparent;
    margin-right:2px; }
QTabBar::tab:selected { color:#12355b; font-weight:bold; border-bottom:3px solid #2e7dd7; }
QTabBar::tab:hover:!selected { color:#12355b; background:#eef4fc; }
QSplitter::handle { background:transparent; }
QSplitter::handle:horizontal { width:8px; }
QSplitter::handle:vertical { height:8px; }
QStatusBar { background:#ffffff; border-top:1px solid #d6deea; color:#5b6475; }
QStatusBar::item { border:0; }
QScrollBar:vertical { background:transparent; width:12px; margin:0; }
QScrollBar::handle:vertical { background:#c3cde0; border-radius:2px; min-height:30px; margin:2px; }
QScrollBar::handle:vertical:hover { background:#9fb0cc; }
QScrollBar:horizontal { background:transparent; height:12px; margin:0; }
QScrollBar::handle:horizontal { background:#c3cde0; border-radius:2px; min-width:30px; margin:2px; }
QScrollBar::handle:horizontal:hover { background:#9fb0cc; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QToolTip { background:#12355b; color:#ffffff; border:0; padding:6px 10px; }
QFrame#card { background:#ffffff; border:1px solid #d6deea; border-radius:4px; }
QFrame#card QLabel { background:transparent; border:0; }
QLabel#cardTitle { color:#5b6475; font-size:9pt; }
QLabel#cardValue { font-size:20pt; font-weight:bold; }
QLabel#cardSub { color:#8a94a6; font-size:8pt; }
QLabel#paneTitle { color:#12355b; font-weight:bold; font-size:10pt; padding:2px 2px 4px 2px; }
QMessageBox { background:#ffffff; }
"""


_ARROW = {
    "closed": '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
              '<path d="M4 2.5 8 6l-4 3.5" fill="none" stroke="#5b6475" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "open": '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
            '<path d="M2.5 4 6 8l3.5-4" fill="none" stroke="#2e7dd7" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
}


def _branch_qss() -> str:
    """트리 펼침 화살표 그림. ::branch 모양을 바꾸면 기본 화살표가 사라지므로 직접 그림을 지정한다."""
    try:
        import tempfile
        from pathlib import Path

        folder = Path(tempfile.gettempdir()) / "VehicleDB_icons"
        folder.mkdir(parents=True, exist_ok=True)
        paths = {}
        for name, svg in _ARROW.items():
            f = folder / f"arrow_{name}.svg"
            f.write_text(svg, encoding="utf-8")
            paths[name] = f.as_posix()
        return (
            "QTreeWidget::branch:has-children:closed { image:url(%s); }\n"
            "QTreeWidget::branch:has-children:open { image:url(%s); }\n" % (paths["closed"], paths["open"])
        )
    except Exception:  # noqa: BLE001
        return ""


def apply_theme(app) -> None:
    """프로그램 전체에 공통 모양을 적용한다."""
    try:
        app.setStyle("Fusion")
    except Exception:  # noqa: BLE001
        pass
    app.setStyleSheet(QSS + _branch_qss())
