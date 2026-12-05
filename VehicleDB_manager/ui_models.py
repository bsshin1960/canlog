"""표(Table)에 쓰는 데이터 모델."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor

from . import theme
from .db import COLUMNS, EDITABLE

BG_ERROR = QColor("#fdecea")
BG_WARN = QColor("#fff7ea")


def cell_text(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


class VehicleModel(QAbstractTableModel):
    """vehicle2 표. 경고·오류가 있는 행은 색으로 표시한다."""

    def __init__(self, edit_handler=None) -> None:
        super().__init__()
        self.rows = []
        self.levels = {}
        self.tips = {}
        self.editable = False
        self.edit_handler = edit_handler

    def set_data(self, rows, levels, tips, editable) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self.levels = dict(levels)
        self.tips = dict(tips)
        self.editable = bool(editable)
        self.endResetModel()

    def raw_at(self, row: int, col: int):
        return self.rows[row].get(COLUMNS[col])

    def text_at(self, row: int, col: int) -> str:
        return cell_text(self.raw_at(row, col))

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return self.text_at(index.row(), index.column())
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0:
            level = self.levels.get(row["id"])
            color = theme.RED if level == "오류" else theme.ORANGE if level == "경고" else (theme.GREEN if self.editable else theme.GRAY)
            return theme.icon("dot", color, 48)
        if role == Qt.ItemDataRole.BackgroundRole:
            level = self.levels.get(row["id"])
            if level == "오류":
                return QBrush(BG_ERROR)
            if level == "경고":
                return QBrush(BG_WARN)
        if role == Qt.ItemDataRole.ToolTipRole:
            return self.tips.get(row["id"])
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]
        return None

    def flags(self, index):
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.editable and index.isValid() and COLUMNS[index.column()] in EDITABLE:
            return base | Qt.ItemFlag.ItemIsEditable
        return base

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole) -> bool:
        if role != Qt.ItemDataRole.EditRole or not index.isValid() or self.edit_handler is None:
            return False
        row = self.rows[index.row()]
        return bool(self.edit_handler(row["id"], COLUMNS[index.column()], str(value)))


class VehicleProxy(QSortFilterProxyModel):
    """정렬과 필터(트리 선택, 전체 검색, 열별 검색)."""

    def __init__(self) -> None:
        super().__init__()
        self.search = ""
        self.col = -1
        self.coltext = ""
        self.ids = None

    def set_filters(self, search=None, col=None, coltext=None, ids="keep") -> None:
        if search is not None:
            self.search = search.strip().lower()
        if col is not None:
            self.col = col
        if coltext is not None:
            self.coltext = coltext.strip().lower()
        if not (isinstance(ids, str) and ids == "keep"):
            self.ids = ids
        self.invalidateFilter()

    def lessThan(self, left, right) -> bool:
        m = self.sourceModel()
        lv = m.raw_at(left.row(), left.column())
        rv = m.raw_at(right.row(), right.column())
        if lv is None and rv is None:
            return False
        if lv is None:
            return False
        if rv is None:
            return True
        if isinstance(lv, (int, float)) and isinstance(rv, (int, float)):
            return lv < rv
        ls, rs = cell_text(lv), cell_text(rv)
        if ls.isdigit() and rs.isdigit():
            return int(ls) < int(rs)
        return ls < rs

    def filterAcceptsRow(self, source_row, source_parent) -> bool:
        m = self.sourceModel()
        row = m.rows[source_row]
        if self.ids is not None and row["id"] not in self.ids:
            return False
        if self.search:
            hay = " ".join(m.text_at(source_row, c) for c in range(len(COLUMNS))).lower()
            if self.search not in hay:
                return False
        if self.col >= 0 and self.coltext:
            if self.coltext not in m.text_at(source_row, self.col).lower():
                return False
        return True


class FrameModel(QAbstractTableModel):
    """CSV 미리보기용(읽기 전용)."""

    def __init__(self, df=None) -> None:
        super().__init__()
        self.df = df

    def set_frame(self, df) -> None:
        self.beginResetModel()
        self.df = df
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() or self.df is None else len(self.df)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() or self.df is None else len(self.df.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.isValid() and self.df is not None:
            return str(self.df.iat[index.row(), index.column()])
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole or self.df is None:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self.df.columns[section])
        return str(section + 1)
