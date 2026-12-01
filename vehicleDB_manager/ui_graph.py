"""그래프 탭: 선택한 행의 CSV를 읽어 그린다. 여러 행을 선택하면 겹쳐서 비교한다."""
from __future__ import annotations

from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
import pandas as pd
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from . import chartxlsx, csvgraph, scanner


YLIST_MAX_ROWS = 10  # Y축 펼침 목록: 이 줄 수를 넘으면 스크롤
BOX_WIDTH = 100  # 그래프·X축·Y축 상자 폭 (모두 같게)
CTRL_HEIGHT = 32  # 종류·X축·묶음·Y축·버튼 높이 (모두 같게)


class CheckCombo(QComboBox):
    """여러 개를 체크해서 고르는 펼침 목록 상자. 닫힌 상태에서는 종류 상자와 같은 높이로 고른 항목을 보여 준다."""

    changed = Signal()
    closed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._names = []
        self._checked = set()
        self._keep_open = False
        self._model = QStandardItemModel(self)
        self.setModel(self._model)
        self.setEditable(True)
        self.lineEdit().setReadOnly(True)
        self.lineEdit().installEventFilter(self)
        self.view().pressed.connect(self._on_pressed)
        self.setMaxVisibleItems(YLIST_MAX_ROWS)

    # 목록 다루기 (상태는 파이썬 쪽에 보관)
    def set_items(self, names, checked) -> None:
        self._names = list(names)
        self._checked = {n for n in names if n in set(checked)}
        self._model.clear()
        for n in self._names:
            it = QStandardItem(n)
            # Qt가 스스로 체크를 바꾸지 못하게 한다(눌렀을 때 체크가 두 번 바뀌어 화면과 실제 선택이 어긋나던 문제)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled)
            it.setData(Qt.CheckState.Checked if n in self._checked else Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
            self._model.appendRow(it)
        self._update_text()

    def checked_items(self):
        return [n for n in self._names if n in self._checked]

    def count_items(self) -> int:
        return len(self._names)

    def toggle(self, name: str) -> None:
        if name in self._checked:
            self._checked.discard(name)
        else:
            self._checked.add(name)
        i = self._names.index(name)
        it = self._model.item(i)
        if it is not None:
            it.setData(Qt.CheckState.Checked if name in self._checked else Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
        self._update_text()
        self.changed.emit()

    def _on_pressed(self, index) -> None:
        row = index.row()
        if 0 <= row < len(self._names):
            # 항목을 누른 직후 Qt가 목록을 닫으려는 것만 막는다 (바깥 클릭은 바로 닫힘)
            self._keep_open = True
            QTimer.singleShot(0, self._release_keep)
            self.toggle(self._names[row])

    def _release_keep(self) -> None:
        self._keep_open = False

    def showPopup(self) -> None:
        super().showPopup()
        try:  # 목록 바깥을 누른 클릭이 버려지지 않고 그 자리의 버튼에도 전달되게 한다
            self.view().window().setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, False)
        except Exception:  # noqa: BLE001
            pass

    def hidePopup(self) -> None:  # 항목을 체크할 때는 목록을 닫지 않는다
        if self._keep_open:
            self._keep_open = False
            return
        super().hidePopup()
        self.closed.emit()

    def eventFilter(self, obj, event):  # 글자 칸을 눌러도 목록이 열리게
        if obj is self.lineEdit() and event.type() == QEvent.Type.MouseButtonRelease:
            self.showPopup()
            return True
        return False

    def _update_text(self) -> None:
        text = ", ".join(self.checked_items()) or "(선택 없음)"
        self.lineEdit().setText(text)
        self.setToolTip(text)
        self.setCurrentIndex(-1)
        self.lineEdit().setText(text)


class GraphTab(QWidget):
    def __init__(self, get_root) -> None:
        super().__init__()
        self.get_root = get_root
        self.rows = []
        self.datasets = []
        self.auto_kind = "bar"
        self.columns = []
        self.styles = {}  # 범례별 색상·마커·무늬 (임의 생성, 저장한 엑셀에서 다시 불러옴)

        self.kind = QComboBox()
        self.kind.addItems([csvgraph.KIND_AUTO, csvgraph.KIND_BAR, csvgraph.KIND_LINE])
        self.xcombo = CheckCombo()  # X축도 체크로 여러 개 선택 (여러 개면 값을 이어 붙여 한 축으로 쓴다)
        self.series = QComboBox()
        self.ylist = CheckCombo()
        self.draw_btn = QPushButton("그래프 그리기")
        self.save_btn = QPushButton("저장")
        self.save_btn.setToolTip("그래프를 엑셀(데이터+엑셀 차트)로 저장 (행 1개: CSV와 같은 이름으로 그 id 폴더, 여러 개: 루트 폴더)")
        self.note = QLabel("")
        self.note.setStyleSheet("color:#a35f00")

        self.fig = Figure(figsize=(8, 4.2), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.ax = self.fig.add_subplot(111)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)

        top = QHBoxLayout()
        # 범례 상자는 화면에서 뺐다. 범례(묶음)는 CSV에 맞춰 자동으로 정해진다.
        for text, w in (("그래프", self.kind), ("X축", self.xcombo), ("Y축", self.ylist)):
            w.setFixedWidth(BOX_WIDTH)
            top.addWidget(QLabel(text))
            top.addWidget(w)
        top.addStretch(1)
        top.addWidget(self.draw_btn)
        top.addWidget(self.save_btn)
        for w in (self.kind, self.xcombo, self.ylist, self.draw_btn, self.save_btn):
            w.setFixedHeight(CTRL_HEIGHT)
        top.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.note)
        layout.addWidget(self.canvas, 1)
        # matplotlib 기본 도구 모음은 화면에서 숨기고, 기능은 상세 보기 창의 풀다운 메뉴(그래프)로 옮겼다.
        self.toolbar.setVisible(False)
        self.coord = QLabel("")
        self.coord.setObjectName("cardSub")
        top.insertWidget(top.count() - 2, self.coord)
        self.canvas.mpl_connect("motion_notify_event", self._on_move)

        self.draw_btn.clicked.connect(self.redraw)
        self.kind.activated.connect(self.mark_dirty)
        self.xcombo.changed.connect(self.on_x_changed)
        self.xcombo.closed.connect(self._popup_closed)
        self.ylist.closed.connect(self._popup_closed)
        self.ylist.changed.connect(self.mark_dirty)
        self.save_btn.clicked.connect(self.save_png)
        self.show_message("표에서 행을 선택하고 [그래프 그리기]를 누르세요.")

    # ---- 불러오기 ----
    def set_rows(self, rows) -> None:
        self.rows = list(rows)
        self.datasets = []
        errors = []
        root = self.get_root() or ""
        for row in self.rows:
            csv_path = scanner.resolve_csv_path(row, root)
            if csv_path is None:
                errors.append(f"{row['id']}: CSV 파일을 찾을 수 없음")
                continue
            try:
                df, _enc = csvgraph.read_csv(str(csv_path))
                self.datasets.append((str(row["id"]), df))
            except FileNotFoundError:
                errors.append(f"{row['id']}: CSV 파일을 찾을 수 없음")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{row['id']}: {exc}")
        self.note.setText(" / ".join(errors))
        if not self.datasets:
            self.show_message("선택한 행의 CSV를 읽을 수 없습니다." if self.rows else "표에서 행을 선택하고 [그래프 그리기]를 누르세요.")
            return
        self.styles = {}
        try:
            xp = self.xlsx_path()
            if xp is not None and xp.is_file():
                self.styles = chartxlsx.load_styles(str(xp))  # 저장했던 색상·모양을 이어서 쓴다
        except Exception:  # noqa: BLE001
            self.styles = {}
        cols = list(self.datasets[0][1].columns)
        if cols != self.columns:
            self.populate(self.datasets[0][1])
        n = len(self.datasets)
        self.show_message(f"{n}개 id를 불러왔습니다. 그래프·X축·Y축을 고른 뒤 [그래프 그리기]를 누르세요.")

    def populate(self, df) -> None:
        spec = csvgraph.default_spec(df)
        self.columns = list(df.columns)
        self.auto_kind = spec.kind
        for w in (self.kind, self.series):
            w.blockSignals(True)
        self.kind.setCurrentIndex(0)
        # X축 기본: 시간 열이 있으면 시간, 없으면 자동 판단 값
        t = csvgraph.find_time_col(df)
        self.xcombo.set_items([csvgraph.INDEX_X] + self.columns, [t or spec.x])
        self.series.clear()
        self.series.addItems(["(없음)"] + self.columns)
        self.series.setCurrentText(spec.series or "(없음)")
        self.nums = csvgraph._numeric_cols(df) or self.columns
        self.update_y_items(first_only=True)
        for w in (self.kind, self.series):
            w.blockSignals(False)

    def update_y_items(self, first_only: bool = False) -> None:
        """Y축 목록 = 숫자 열 중 X축으로 고른 열을 뺀 것. 기본 선택은 맨 위 1개."""
        xs = set(self.xcombo.checked_items())
        items = [c for c in getattr(self, "nums", []) if c not in xs]
        keep = [] if first_only else [c for c in self.ylist.checked_items() if c in items]
        self.ylist.set_items(items, keep or items[:1])

    def on_x_changed(self) -> None:
        self.update_y_items()
        self.mark_dirty()

    def _on_move(self, event) -> None:
        if event.inaxes is None or event.xdata is None or event.ydata is None:
            self.coord.setText("")
            return
        x = event.xdata
        try:
            ticks = [t.get_text() for t in event.inaxes.get_xticklabels()]
            i = int(round(x))
            if ticks and 0 <= i < len(ticks) and ticks[i] and not ticks[i].replace(".", "").replace("-", "").isdigit():
                x = ticks[i]
            else:
                x = f"{x:.3g}"
        except Exception:  # noqa: BLE001
            x = f"{x:.3g}"
        self.coord.setText(f"x = {x}   y = {event.ydata:.4g}")

    def fill_menu(self, menu) -> None:
        """상세 보기 창의 [그래프] 풀다운 메뉴를 채운다 (기존 도구 모음 기능 모두 포함)."""
        tb = self.toolbar

        def add(text, slot, shortcut=None, checkable=False):
            a = menu.addAction(text)
            a.triggered.connect(lambda *_: slot())
            if shortcut:
                a.setShortcut(shortcut)
            a.setCheckable(checkable)
            return a

        add("그래프 그리기", self.redraw, "Ctrl+R")
        add("폴더에 저장 (엑셀)", self.save_png, "Ctrl+S")
        add("범례 색상·모양 새로 만들기", self.new_styles, "Ctrl+L")
        add("그림으로 저장 (PNG 등)...", tb.save_figure, "Ctrl+Shift+S")
        menu.addSeparator()
        add("처음 보기 (원래 크기)", tb.home, "Home")
        add("뒤로", tb.back, "Alt+Left")
        add("앞으로", tb.forward, "Alt+Right")
        menu.addSeparator()
        self.act_pan = add("이동 (마우스로 끌기)", self._toggle_pan, None, True)
        self.act_zoom = add("확대 (영역 끌어 선택)", self._toggle_zoom, None, True)
        menu.addSeparator()
        add("여백 조정...", tb.configure_subplots)
        if hasattr(tb, "edit_parameters"):
            add("축·선 편집...", tb.edit_parameters)

    def _toggle_pan(self) -> None:
        self.toolbar.pan()
        self.act_zoom.setChecked(False)
        self.act_pan.setChecked(getattr(self.toolbar.mode, "value", self.toolbar.mode) not in ("", None))

    def _toggle_zoom(self) -> None:
        self.toolbar.zoom()
        self.act_pan.setChecked(False)
        self.act_zoom.setChecked(getattr(self.toolbar.mode, "value", self.toolbar.mode) not in ("", None))

    def _popup_closed(self) -> None:
        """목록이 열린 채로 [그래프 그리기]를 누르면 그 한 번으로 바로 그린다."""
        try:
            from PySide6.QtGui import QCursor

            pos = self.draw_btn.mapFromGlobal(QCursor.pos())
            if self.draw_btn.rect().contains(pos):
                self._pending_draw = True
                QTimer.singleShot(150, self._draw_if_pending)
        except Exception:  # noqa: BLE001
            pass

    def _draw_if_pending(self) -> None:
        if getattr(self, "_pending_draw", False):
            self._pending_draw = False
            self.redraw()

    def mark_dirty(self, *_args) -> None:
        if self.datasets:
            self.note.setText("설정이 바뀌었습니다. [그래프 그리기]를 눌러 다시 그리세요.")

    def current_spec(self) -> csvgraph.Spec:
        kind_text = self.kind.currentText()
        kind = self.auto_kind if kind_text == csvgraph.KIND_AUTO else ("bar" if kind_text == csvgraph.KIND_BAR else "line")
        ys = self.ylist.checked_items()
        series = self.series.currentText()
        xs = self.xcombo.checked_items()
        x = xs[0] if len(xs) == 1 else " · ".join(xs)
        return csvgraph.Spec(kind, x, ys, None if series == "(없음)" else series)

    def plot_inputs(self):
        """(datasets, spec). X축을 여러 개 고르면 각 행의 값을 ' · '로 이어 붙인 새 열을 만들어 X축으로 쓴다."""
        spec = self.current_spec()
        xs = self.xcombo.checked_items()
        if len(xs) <= 1:
            return self.datasets, spec
        out = []
        for label, df in self.datasets:
            df = df.copy()
            parts = []
            for c in xs:
                if c == csvgraph.INDEX_X:
                    parts.append(pd.Series(range(1, len(df) + 1), index=df.index).astype(str))
                elif c in df.columns:
                    parts.append(df[c].astype(str))
            if parts:
                combo = parts[0]
                for part in parts[1:]:
                    combo = combo + " · " + part
                df[spec.x] = combo
            out.append((label, df))
        # 여러 X를 합친 축에서는 묶음(범례)으로 쓴 열이 X에 들어 있으면 묶지 않는다
        if spec.series in xs:
            spec = csvgraph.Spec(spec.kind, spec.x, spec.ys, None)
        return out, spec

    def title(self) -> str:
        if len(self.rows) == 1:
            row = self.rows[0]
            return (row.get('폴더명') or '')[5:] or str(row.get('id') or '')
        ids = [d[0] for d in self.datasets]
        return "비교: " + ", ".join(ids)

    # ---- 그리기 ----
    def show_message(self, text: str) -> None:
        self.ax.clear()
        self.ax.set_axis_off()
        self.ax.text(0.5, 0.5, text, ha="center", va="center", transform=self.ax.transAxes, color="#5b6475")
        self.canvas.draw_idle()

    def redraw(self) -> None:
        self._pending_draw = False
        if not self.datasets:
            return
        if not self.xcombo.checked_items():
            self.show_message("X축을 하나 이상 선택하세요.")
            return
        datasets, spec = self.plot_inputs()
        if not spec.ys:
            self.show_message("Y축을 하나 이상 선택하세요.")
            return
        self.ax.set_axis_on()
        try:
            pdata = csvgraph.build_plot(datasets, spec)
            self.styles = csvgraph.random_styles(pdata.labels, self.styles)
            csvgraph.draw(self.ax, datasets, spec, self.title(), self.styles)
            self.fig.tight_layout()
            if self.note.text().startswith("설정이 바뀌었습니다"):
                self.note.setText("")
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"그래프를 그릴 수 없습니다: {exc}")
            return
        self.canvas.draw_idle()

    # ---- 저장 ----
    def output_path(self):
        """저장 위치: 행 1개면 그 id 폴더의 <id>_그래프.png, 여러 개면 루트 폴더의 비교_<id들>.png"""
        if not self.rows:
            return None
        root = self.get_root() or ""
        if len(self.rows) == 1:
            folder = scanner.resolve_folder_path(self.rows[0], root)
            if folder is None or not folder.is_dir():
                return None
            return folder / f"{self.rows[0]['id']}_그래프.png"
        base = Path(root)
        if not base.is_dir():
            folder = scanner.resolve_folder_path(self.rows[0], root)
            base = folder.parent if folder is not None else Path.home()
        ids = [str(r["id"]) for r in self.rows]
        name = "_".join(ids) if len(ids) <= 6 else f"{ids[0]}_외{len(ids) - 1}건"
        return base / f"비교_{name}.png"

    def xlsx_path(self):
        """엑셀 저장 위치: 행 1개면 그 id 폴더에 데이터 파일/폴더와 같은 이름(.xlsx), 여러 개면 비교 PNG와 같은 이름."""
        out = self.output_path()
        if out is None:
            return None
        if len(self.rows) == 1:
            root = self.get_root() or ""
            csv = scanner.resolve_csv_path(self.rows[0], root)
            if csv is not None:
                return out.parent / f"{csv.stem}.xlsx"
            folder_name = self.rows[0].get("폴더명") or ""
            if len(folder_name) > 5:
                return out.parent / f"{folder_name[5:]}.xlsx"
        return out.with_suffix(".xlsx")

    def new_styles(self) -> None:
        """범례 색상·모양을 새로 임의로 만든다."""
        self.styles = {}
        if self.datasets:
            self.redraw()

    def toast(self, text: str, ms: int = 3000) -> None:
        """잠깐 보였다가 저절로 사라지는 알림 (확인 버튼 없음)."""
        lab = QLabel(text, self.window())
        lab.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        lab.setStyleSheet(
            "background:#12355b;color:#ffffff;border-radius:4px;padding:12px 22px;font-size:11pt;font-weight:bold;"
        )
        lab.adjustSize()
        win = self.window()
        center = win.mapToGlobal(win.rect().center())
        lab.move(center.x() - lab.width() // 2, center.y() - lab.height() // 2)
        lab.show()
        QTimer.singleShot(ms, lab.close)
        self._toast = lab

    def save_png(self) -> None:
        if not self.datasets:
            QMessageBox.information(self, "저장", "저장할 그래프가 없습니다.")
            return
        if not self.xcombo.checked_items():
            QMessageBox.information(self, "저장", "X축을 하나 이상 선택하세요.")
            return
        datasets, spec = self.plot_inputs()
        if not spec.ys:
            QMessageBox.information(self, "저장", "Y축을 하나 이상 선택하세요.")
            return
        out = self.output_path()
        if out is None:
            QMessageBox.warning(self, "저장", "해당 id 폴더를 찾을 수 없어 저장하지 못했습니다.")
            return
        try:
            pdata = csvgraph.build_plot(datasets, spec)
            self.styles = csvgraph.random_styles(pdata.labels, self.styles)
            xlsx = self.xlsx_path()
            # 엑셀 차트 제목: 행 1개면 CSV 이름(예: 믹서트럭_현대_차량_ePTO_261119), 여러 개면 비교 제목
            xtitle = Path(self.rows[0].get("파일경로") or "").stem if len(self.rows) == 1 else self.title()
            import importlib
            importlib.reload(chartxlsx)  # 프로그램을 다시 켜지 않아도 수정된 엑셀 양식을 바로 쓴다
            _st, sheet = chartxlsx.save_chart_xlsx(str(xlsx), datasets, spec, xtitle or self.title(), self.styles)
        except PermissionError:
            QMessageBox.warning(self, "저장", "파일이 다른 프로그램(엑셀 등)에서 열려 있어 저장하지 못했습니다. 닫고 다시 저장하세요.")
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "저장", f"저장하지 못했습니다: {exc}")
            return
        self.toast(f"그래프를 엑셀 파일로 저장 완료 ({sheet} 시트)")
