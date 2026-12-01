"""메인 창: 위 도구 모음 / 왼쪽 폴더 트리 / 가운데 표 / 아래 상세 탭 / 맨 아래 상태 줄."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import List

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenuBar,
    QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTableView, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import APP_TITLE, __version__, config, csvgraph, export, fsops, scanner, theme
from .db import COLUMNS, EDITABLE, ConnParams, Database, DbError
from .ui_dialogs import ConnectDialog, HistoryDialog, IssuesDialog, open_database
from .ui_graph import GraphTab
from .ui_models import FrameModel, VehicleModel, VehicleProxy, cell_text

ROLE_IDS = Qt.ItemDataRole.UserRole
ROLE_KEY = Qt.ItemDataRole.UserRole + 1
TREE_MAX_ROWS = 10  # 폴더 목록이 이 줄 수까지는 스크롤바 없이 보이고, 넘으면 목록 상자 안에서 스크롤된다


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1320, 820)
        self.settings = config.load_settings()
        self.db = Database()
        self.scan = None
        self.db_rows = None
        self.issue_map = {}
        self.general_issues = []

        self.model = VehicleModel(self.handle_edit)
        self.proxy = VehicleProxy()
        self.proxy.setSourceModel(self.model)
        self.proxy.set_filters(ids=set())  # 시작할 때 오른쪽 표는 비워 두고, 왼쪽 트리에서 고른 폴더만 보인다

        self._build_actions()
        self._build_menus()
        self._build_ui()
        QTimer.singleShot(150, self.startup)

    # ------------------------------------------------------------------ 화면 만들기
    def _build_actions(self) -> None:
        def act(text, slot, tip="", shortcut=None, icon_name=None, color=theme.NAVY):
            a = QAction(text, self)
            if icon_name:
                a.setIcon(theme.icon(icon_name, color))
            a.setToolTip(tip or text)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(shortcut)
            return a

        self.act_update = act("업데이트", self.do_update, "폴더를 다시 스캔해 새 자료를 DB에 반영하고 숫자를 업데이트한다", "Ctrl+U", "sync", theme.GREEN)
        self.act_connect = act("DB 연결", self.do_connect, "PostgreSQL 서버에 연결", None, "db")
        self.act_open = act("폴더 열기", self.do_open_folder, "루트 폴더(예: VehicleDB)를 고른다", "Ctrl+O", "folder")
        self.act_refresh = act("새로고침", self.refresh, "폴더와 DB를 다시 읽는다 (F5)", "F5", "refresh")
        self.act_sync = act("DB 동기화", self.do_sync, "폴더의 새 id를 DB에 추가하고 경로를 맞춘다", None, "sync", theme.BLUE)
        self.act_issues = act("점검 결과", self.show_issues, "경고·오류 목록", None, "alert", theme.ORANGE)
        self.act_history = act("변경 이력", self.show_history, "수정·삭제 기록과 되돌리기", None, "history")
        self.act_delete = act("선택 행 삭제", self.do_delete, "DB에서 선택한 행을 삭제 (폴더는 그대로)", None, "trash", theme.RED)
        self.act_xlsx = act("엑셀로 내보내기", self.export_xlsx, "", None, "excel", theme.GREEN)
        self.act_pdf = act("PDF 보고서", self.export_pdf, "", None, "pdf", theme.RED)
        self.act_graph = act("그래프 보기", lambda: self.open_detail(0), "선택한 행의 그래프 창 (표에서 더블클릭해도 열림)", "Ctrl+G", "chart", theme.BLUE)
        self.act_csv = act("CSV 미리보기", lambda: self.open_detail(1), "선택한 행의 CSV 내용", None, "list", theme.BLUE)
        self.act_fileinfo = act("파일 정보", lambda: self.open_detail(2), "선택한 행의 폴더·파일 정보", None, "info", theme.BLUE)
        self.act_find = act("검색·필터", self.open_find, "표에서 찾기 (Ctrl+F)", "Ctrl+F", "search", theme.BLUE)
        self.act_clear = act("필터 지우기", self.clear_filters, "검색·필터를 모두 지운다")
        self.act_quit = act("종료", self.close, "", "Ctrl+Q")
        self.act_blf2csv = act("DataToChart", self.run_blf2csv, "VSB/BLF 파일을 CSV로 변환하고 엑셀·그래프·통계를 분석한다", None, "sync", theme.BLUE)
        self.act_manual = act("사용 설명서 열기", self.open_manual, "설명서 PDF를 연다", "F1", "info")
        self.act_about = act("프로그램 정보", self.show_about, "", None, "info")

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("파일(&F)")
        m.addAction(self.act_open)
        m.addSeparator()
        m.addAction(self.act_xlsx)
        m.addAction(self.act_pdf)
        m.addSeparator()
        m.addAction(self.act_quit)
        m = mb.addMenu("데이터(&D)")
        m.addAction(self.act_update)
        m.addSeparator()
        for a in (self.act_connect, self.act_refresh, self.act_sync):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.act_delete)
        m = mb.addMenu("보기(&V)")
        for a in (self.act_graph, self.act_csv, self.act_fileinfo):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.act_find)
        m.addAction(self.act_clear)
        m = mb.addMenu("점검(&C)")
        m.addAction(self.act_issues)
        m.addAction(self.act_history)
        m = mb.addMenu("변환(&T)")
        m.addAction(self.act_blf2csv)
        m = mb.addMenu("도움말(&H)")
        m.addAction(self.act_manual)
        m.addAction(self.act_about)

    def _build_ui(self) -> None:
        # 표 (가운데)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(14, 14))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.selectionModel().selectionChanged.connect(self.on_select)
        self.table.doubleClicked.connect(self.on_table_double_click)
        table_title = QLabel("차량 목록")
        table_title.setObjectName("paneTitle")
        table_box = QWidget()
        lay = QVBoxLayout(table_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(table_title)
        lay.addWidget(self.table, 1)

        # 왼쪽 트리 (폭을 좁게)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.setIndentation(16)
        self.tree.setRootIsDecorated(False)  # '전체' 앞의 펼침 화살표 칸을 없애 앞 폭을 최소화
        self.tree.setItemsExpandable(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)  # Ctrl·Shift로 여러 개 선택
        self.tree.itemClicked.connect(self.on_tree_click)
        self.tree.itemSelectionChanged.connect(self.on_tree_selection)
        self.tree.itemExpanded.connect(lambda *_: self.fit_tree())
        self.tree.itemCollapsed.connect(lambda *_: self.fit_tree())
        self.tree.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree_info = QLabel("")
        self.tree_info.setObjectName("cardSub")
        tree_title = QLabel("폴더 탐색")
        tree_title.setObjectName("paneTitle")
        tree_box = QWidget()
        tree_box.setMinimumWidth(170)
        tree_box.setMaximumWidth(230)
        tl = QVBoxLayout(tree_box)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(8)
        tl.addWidget(tree_title)
        tl.addWidget(self.tree)
        tl.addWidget(self.tree_info)
        tl.addStretch(1)

        main = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(tree_box)
        main.addWidget(table_box)
        main.setStretchFactor(0, 0)
        main.setStretchFactor(1, 1)
        main.setSizes([220, 1100])
        main.setChildrenCollapsible(False)
        central = QWidget()
        cv = QVBoxLayout(central)
        cv.setContentsMargins(14, 12, 14, 8)
        cv.addWidget(main, 1)
        self.setCentralWidget(central)

        # 검색·필터 창 (보기 → 검색·필터)
        self.search = QLineEdit()
        self.search.setPlaceholderText("검색 (모든 열)")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.icon("search", theme.GRAY), QLineEdit.ActionPosition.LeadingPosition)
        self.colbox = QComboBox()
        self.colbox.addItem("(열 선택)")
        self.colbox.addItems(COLUMNS)
        self.coltext = QLineEdit()
        self.coltext.setPlaceholderText("선택한 열에서 찾기")
        self.coltext.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filters)
        self.coltext.textChanged.connect(self.apply_filters)
        self.colbox.currentIndexChanged.connect(self.apply_filters)
        self.find_dlg = QDialog(self)
        self.find_dlg.setWindowTitle("검색·필터")
        self.find_dlg.setMinimumWidth(460)
        fl = QVBoxLayout(self.find_dlg)
        fl.setSpacing(8)
        fl.addWidget(QLabel("모든 열에서 찾기"))
        fl.addWidget(self.search)
        fl.addWidget(QLabel("특정 열에서 찾기"))
        row = QHBoxLayout()
        row.addWidget(self.colbox, 1)
        row.addWidget(self.coltext, 2)
        fl.addLayout(row)
        btns = QHBoxLayout()
        btns.addStretch(1)
        b_clear = QPushButton("모두 지우기")
        b_clear.clicked.connect(self.clear_filters)
        b_close = QPushButton("닫기")
        b_close.setProperty("primary", True)
        b_close.clicked.connect(self.find_dlg.hide)
        btns.addWidget(b_clear)
        btns.addWidget(b_close)
        fl.addLayout(btns)

        # 상세 보기 창 (보기 → 그래프 / CSV 미리보기 / 파일 정보)
        self.graph = GraphTab(lambda: self.settings.get("root", ""))
        self.csv_label = QLabel("")
        self.csv_model = FrameModel()
        self.csv_view = QTableView()
        self.csv_view.setModel(self.csv_model)
        self.csv_view.setAlternatingRowColors(True)
        self.csv_view.setShowGrid(False)
        self.csv_view.verticalHeader().setDefaultSectionSize(28)
        csv_box = QWidget()
        cl = QVBoxLayout(csv_box)
        cl.addWidget(self.csv_label)
        cl.addWidget(self.csv_view, 1)
        self.info = QPlainTextEdit()
        self.info.setReadOnly(True)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.graph, theme.icon("chart", theme.BLUE), "그래프")
        self.tabs.addTab(csv_box, theme.icon("list", theme.BLUE), "CSV 미리보기")
        self.tabs.addTab(self.info, theme.icon("info", theme.BLUE), "파일 정보")
        self.detail = QDialog(self)
        self.detail.setWindowTitle("상세 보기")
        self.detail.resize(1020, 700)
        self.detail.setWindowFlags(
            self.detail.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint
        )
        dl = QVBoxLayout(self.detail)
        dl.setContentsMargins(12, 12, 12, 12)
        dbar = QMenuBar(self.detail)
        self.graph.fill_menu(dbar.addMenu("그래프(&G)"))
        vm = dbar.addMenu("보기(&V)")
        for i, name in enumerate(("그래프", "CSV 미리보기", "파일 정보")):
            a = vm.addAction(name)
            a.setShortcut(f"Ctrl+{i + 1}")
            a.triggered.connect(lambda *_a, i=i: self.tabs.setCurrentIndex(i))
        dl.setMenuBar(dbar)
        dl.addWidget(self.tabs)
        self._detail_dirty = True

        # 상태 줄
        self.lbl_conn = QLabel("DB 연결 안 됨")
        self.lbl_rows = QLabel("")
        self.lbl_stat = QLabel("")
        self.btn_issues = QPushButton("점검 0건")
        self.btn_issues.setFlat(True)
        self.btn_issues.clicked.connect(self.show_issues)
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().addWidget(self.lbl_conn)
        self.statusBar().addPermanentWidget(self.lbl_stat)
        self.statusBar().addPermanentWidget(self.lbl_rows)
        self.statusBar().addPermanentWidget(self.btn_issues)

    # ------------------------------------------------------------------ 시작·읽기
    def startup(self) -> None:
        s = self.settings
        if s.get("remember_password"):
            pw = config.get_saved_password(s["user"], s["host"], s["port"])
            if pw:
                try:
                    self.db.connect(ConnParams(s["host"], int(s["port"]), s["dbname"], s["user"], pw))
                except DbError as exc:
                    self.statusBar().showMessage(f"자동 연결 실패: {exc}", 8000)
        self.refresh()
        if not self.db.connected:
            self.statusBar().showMessage("DB에 연결되지 않았습니다. 메뉴 [데이터 → DB 연결]을 누르세요. (폴더만 먼저 볼 수 있습니다)", 10000)

    def load_scan(self) -> None:
        root = self.settings.get("root") or ""
        self.scan = None
        if root and Path(root).is_dir():
            try:
                self.scan = scanner.scan_root(root)
            except OSError as exc:
                self.statusBar().showMessage(f"폴더를 읽을 수 없습니다: {exc}", 8000)

    def load_db(self) -> None:
        self.db_rows = None
        if self.db.connected:
            try:
                self.db_rows = self.db.fetch_rows()
            except DbError as exc:
                QMessageBox.warning(self, "DB 읽기", str(exc))

    def refresh(self) -> None:
        self.load_scan()
        self.load_db()
        self.rebuild_view()

    def rebuild_view(self) -> None:
        connected = self.db.connected and self.db_rows is not None
        if connected:
            rows = self.db_rows
        elif self.scan is not None:
            rows = [r.to_row() for r in self.scan.records]
        else:
            rows = []
        self.issue_map, self.general_issues = scanner.build_issue_map(self.scan, self.db_rows if connected else None)
        levels, tips = {}, {}
        for vid, lst in self.issue_map.items():
            if lst:
                levels[vid] = "오류" if any(i.level == "오류" for i in lst) else "경고"
                tips[vid] = "\n".join(f"[{i.level}] {i.message}" for i in lst)
        self.model.set_data(rows, levels, tips, connected)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(COLUMNS.index("파일경로"), 420)
        self.rebuild_tree(rows)
        self.apply_filters()
        count = len(scanner.flatten_issues(self.issue_map, self.general_issues))
        self.btn_issues.setText(f"점검 {count}건")
        self.btn_issues.setStyleSheet("color:#c0392b;font-weight:bold" if count else "color:#1e9d4d;font-weight:bold")
        n_err = sum(1 for v in levels.values() if v == "오류")
        n_warn = sum(1 for v in levels.values() if v == "경고")
        self.lbl_stat.setText(f"전체 {len(rows)} · 정상 {max(len(rows) - n_err - n_warn, 0)} · 경고 {n_warn} · 오류 {n_err}")
        if connected:
            p = self.db.params
            self.lbl_conn.setText(f"DB 연결됨 · {p.host}:{p.port}/{p.dbname}")
        else:
            self.lbl_conn.setText("DB 연결 안 됨 · 폴더 내용만 표시 (수정 불가)")
        self.on_select()

    def rebuild_tree(self, rows) -> None:
        selected_keys = {it.data(0, ROLE_KEY) for it in self.tree.selectedItems() if it.data(0, ROLE_KEY) is not None}
        expanded_groups = set()
        if self.tree.topLevelItemCount() > 0:
            old_root = self.tree.topLevelItem(0)
            for i in range(old_root.childCount()):
                ch = old_root.child(i)
                if ch.isExpanded():
                    expanded_groups.add(ch.data(0, ROLE_KEY))

        self.tree.blockSignals(True)
        self.tree.clear()
        root_item = QTreeWidgetItem([f"전체 ({len(rows)})"])
        root_item.setIcon(0, theme.icon("layers", theme.NAVY))
        root_item.setData(0, ROLE_IDS, None)
        root_item.setData(0, ROLE_KEY, ("ALL",))
        self.tree.addTopLevelItem(root_item)
        groups = {}
        known = set()
        if self.scan is not None:
            for rec in self.scan.records:
                groups.setdefault(rec.group_dir or "(그룹 없음)", []).append(rec.id)
                known.add(rec.id)
        orphans = [r["id"] for r in rows if r["id"] not in known]
        if orphans and self.scan is not None:
            groups["(폴더 없음)"] = orphans
        restored = []
        if ("ALL",) in selected_keys:
            root_item.setSelected(True)
            restored.append(root_item)
        for name in sorted(groups):
            ids = sorted(set(groups[name]))
            g = QTreeWidgetItem([f"{name} ({len(ids)})"])
            g.setIcon(0, theme.icon("folder", theme.BLUE))
            g.setData(0, ROLE_IDS, ids)
            gkey = ("GROUP", name)
            g.setData(0, ROLE_KEY, gkey)
            root_item.addChild(g)
            if gkey in expanded_groups:
                g.setExpanded(True)
            if gkey in selected_keys:
                g.setSelected(True)
                restored.append(g)
            for vid in ids:
                c = QTreeWidgetItem([str(vid)])
                c.setIcon(0, theme.icon("truck", theme.GRAY))
                c.setData(0, ROLE_IDS, [vid])
                ckey = ("ID", vid)
                c.setData(0, ROLE_KEY, ckey)
                g.addChild(c)
                if ckey in selected_keys:
                    c.setSelected(True)
                    restored.append(c)
        root_item.setExpanded(True)
        self.tree.blockSignals(False)
        if restored:
            self.on_tree_selection()
        # 기본은 그룹만 보이고 하위 폴더(id)는 접힌 상태. 그룹 앞 화살표를 누르면 펼쳐진다.
        self.tree_info.setText(f"그룹 {len(groups)}개 · 차량 {len(rows)}대" + (f" · {TREE_MAX_ROWS}줄 넘으면 스크롤" if self.tree_rows() > TREE_MAX_ROWS else ""))
        self.fit_tree()

    def tree_rows(self) -> int:
        """지금 보이는 트리 줄 수(접힌 항목의 아래는 제외)."""
        def count(item) -> int:
            n = 1
            if item.isExpanded():
                for i in range(item.childCount()):
                    n += count(item.child(i))
            return n
        return sum(count(self.tree.topLevelItem(i)) for i in range(self.tree.topLevelItemCount()))

    def fit_tree(self) -> None:
        """줄 수가 5개 이하면 내용 높이만큼, 넘으면 5줄 높이의 목록 상자로 만든다(넘는 부분은 스크롤)."""
        rows = self.tree_rows()
        row_h = max(int(self.tree.sizeHintForRow(0)), 32)
        shown = max(1, min(rows, TREE_MAX_ROWS))
        self.tree.setFixedHeight(shown * row_h + 2 * 6 + 6)

    # ------------------------------------------------------------------ 필터·선택
    def on_tree_click(self, item, _column=0) -> None:
        mods = QApplication.keyboardModifiers()
        multi = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        if not multi and item.childCount() and item.parent() is not None:  # 그룹 폴더를 누르면 하위 폴더가 펼쳐지고, 다시 누르면 접힌다
            item.setExpanded(not item.isExpanded())

    def on_tree_selection(self) -> None:
        """트리에서 고른 항목(Ctrl·Shift로 여러 개 가능)의 하위 폴더(id)만 오른쪽 표에 보인다. 그래프는 자동으로 그리지 않는다."""
        items = list(self.tree.selectedItems())
        if not items:
            return
        ids = set()
        for it in items:
            got = it.data(0, ROLE_IDS)
            if got is None:  # '전체'
                ids = None
                break
            ids.update(got)
        self.proxy.set_filters(ids=ids)
        self.lbl_rows.setText(f"{self.proxy.rowCount()}행 표시")

    def apply_filters(self) -> None:
        col = self.colbox.currentIndex() - 1
        self.proxy.set_filters(search=self.search.text(), col=col, coltext=self.coltext.text())
        self.lbl_rows.setText(f"{self.proxy.rowCount()}행 표시")

    def selected_rows(self) -> List[dict]:
        out = []
        for idx in self.table.selectionModel().selectedRows():
            out.append(self.model.rows[self.proxy.mapToSource(idx).row()])
        return out

    def on_select(self, *_args) -> None:
        self._detail_dirty = True
        if self.detail.isVisible():
            self.update_detail()

    def update_detail(self) -> None:
        rows = self.selected_rows()
        self.graph.set_rows(rows)
        self.update_csv_tab(rows[0] if rows else None)
        self.update_info(rows[0] if rows else None)
        self._detail_dirty = False

    def open_detail(self, tab: int = 0) -> None:
        self.tabs.setCurrentIndex(tab)
        if self._detail_dirty:
            self.update_detail()
        self.detail.show()
        self.detail.raise_()
        self.detail.activateWindow()

    def on_table_double_click(self, _index=None) -> None:
        self.open_detail(0)

    def open_find(self) -> None:
        self.find_dlg.show()
        self.find_dlg.raise_()
        self.search.setFocus()

    def clear_filters(self) -> None:
        self.search.clear()
        self.coltext.clear()
        self.colbox.setCurrentIndex(0)

    def update_csv_tab(self, row) -> None:
        if not row:
            self.csv_model.set_frame(None)
            self.csv_label.setText("행을 선택하면 CSV 내용이 나옵니다.")
            return
        csv_path = scanner.resolve_csv_path(row, self.settings.get("root") or "")
        if csv_path is None:
            self.csv_model.set_frame(None)
            self.csv_label.setText("CSV 파일이 없습니다. (폴더 또는 참조 폴더에 CSV가 없음)")
            return
        try:
            df, enc = csvgraph.read_csv(str(csv_path), nrows=1000)
            self.csv_model.set_frame(df)
            self.csv_label.setText(f"{csv_path.name} · 문자 인코딩 {enc} · 앞 {len(df)}행")
        except Exception as exc:  # noqa: BLE001
            self.csv_model.set_frame(None)
            self.csv_label.setText(f"CSV를 읽을 수 없습니다: {exc}")

    def update_info(self, row) -> None:
        if not row:
            self.info.setPlainText("")
            return
        lines = [f"{c}: {cell_text(row.get(c))}" for c in COLUMNS]
        fpath = row.get("파일경로") or ""
        path = Path(fpath) if fpath else None
        if path is not None and path.is_file():
            st = path.stat()
            lines += ["", f"파일 크기: {st.st_size:,} 바이트",
                      f"수정한 시각: {datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M:%S}"]
        else:
            lines += ["", "데이터 파일(.blf/.csv)이 아직 없습니다."]
        csv_path = scanner.resolve_csv_path(row, self.settings.get("root") or "")
        if csv_path is not None and str(csv_path) != fpath:
            lines.append(f"참조 CSV: {csv_path}")
        issues = self.issue_map.get(row["id"], [])
        if issues:
            lines += ["", "점검 결과:"] + [f" - [{i.level}] {i.message}" for i in issues]
        self.info.setPlainText("\n".join(lines))

    # ------------------------------------------------------------------ 연결·폴더
    def do_connect(self) -> None:
        dlg = ConnectDialog(self, self.settings)
        if dlg.exec() != ConnectDialog.DialogCode.Accepted:
            return
        params = dlg.params()
        if not open_database(self, self.db, params):
            return
        self.settings.update(host=params.host, port=params.port, dbname=params.dbname, user=params.user,
                             remember_password=dlg.remember.isChecked())
        if dlg.remember.isChecked():
            config.save_password(params.user, params.host, params.port, params.password)
        else:
            config.delete_password(params.user, params.host, params.port)
        config.save_settings(self.settings)
        self.refresh()
        self.statusBar().showMessage("DB에 연결했습니다.", 5000)

    def do_open_folder(self) -> None:
        start = self.settings.get("root") or str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "루트 폴더 선택 (예: VehicleDB)", start)
        if not path:
            return
        self.settings["root"] = os.path.normpath(path)
        config.save_settings(self.settings)
        self.refresh()

    # ------------------------------------------------------------------ 점검
    def show_issues(self) -> None:
        IssuesDialog(self, scanner.flatten_issues(self.issue_map, self.general_issues)).exec()

    # ------------------------------------------------------------------ 업데이트·동기화
    def do_update(self) -> None:
        """폴더를 다시 스캔해 새 자료를 DB에 바로 반영하고 화면의 데이터베이스 숫자를 업데이트한다."""
        self.load_scan()
        if not self.db.connected:
            self.rebuild_view()
            ans = QMessageBox.question(
                self,
                "업데이트",
                "DB에 연결되어 있지 않습니다.\n지금 DB에 연결해서 데이터베이스를 업데이트할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                n = len(self.scan.records) if self.scan is not None else 0
                self.statusBar().showMessage(f"폴더 목록을 업데이트했습니다. (전체 {n}건 · DB 미연결)", 5000)
                return
            self.do_connect()
            if not self.db.connected:
                return
            self.load_scan()

        if self.scan is None:
            self.load_db()
            self.rebuild_view()
            n = len(self.db_rows or [])
            self.statusBar().showMessage(f"DB 최신 목록을 불러왔습니다. (전체 {n}건)", 5000)
            QMessageBox.information(
                self,
                "업데이트",
                f"DB 최신 목록을 반영했습니다. (전체 {n}건)\n"
                "폴더에 추가한 새 자료도 함께 반영하려면 [파일 → 폴더 열기]로 루트 폴더를 지정하세요.",
            )
            return

        self.load_db()
        if self.db_rows is None:
            return
        before_count = len(self.db_rows)
        db_by_id = {r["id"]: r for r in self.db_rows}
        uniq = scanner.unique_records(self.scan)
        dup_ids = sorted({r.id for r in self.scan.records} - {r.id for r in uniq})
        new = [r for r in uniq if r.id not in db_by_id]
        existing = [r for r in uniq if r.id in db_by_id]
        path_changes = [
            r for r in existing
            if (db_by_id[r.id].get("폴더명"), db_by_id[r.id].get("파일명"), db_by_id[r.id].get("파일경로"))
            != (r.폴더명, r.파일명, r.파일경로)
        ]

        added, changed = [], []
        try:
            if new:
                added, _skipped = self.db.add_rows([r.to_row() for r in new])
            if path_changes:
                changed = self.db.sync_paths([r.to_row() for r in path_changes])
        except DbError as exc:
            QMessageBox.warning(self, "업데이트", str(exc))
            return

        self.refresh()
        after_count = len(self.db_rows or [])
        dup_note = f"\n(id 중복으로 제외: {', '.join(str(x) for x in dup_ids)})" if dup_ids else ""
        if added or changed or before_count != after_count:
            self.statusBar().showMessage(
                f"업데이트 완료 · 전체 {after_count}건 (신규 +{len(added)}, 경로 갱신 {len(changed)})", 6000
            )
            QMessageBox.information(
                self,
                "업데이트",
                f"데이터베이스를 업데이트했습니다.\n\n"
                f"전체: {before_count}건 → {after_count}건\n"
                f"신규 추가: {len(added)}건\n"
                f"경로 갱신: {len(changed)}건{dup_note}",
            )
        else:
            self.statusBar().showMessage(f"이미 최신 상태입니다. (전체 {after_count}건)", 5000)
            QMessageBox.information(self, "업데이트", f"이미 최신 상태입니다. (전체 {after_count}건){dup_note}")

    def do_sync(self) -> None:
        if not self.db.connected:
            QMessageBox.information(self, "DB 동기화", "먼저 메뉴 [데이터 → DB 연결]로 서버에 연결하세요.")
            return
        self.load_scan()
        if self.scan is None:
            QMessageBox.information(self, "DB 동기화", "먼저 [폴더 열기]로 루트 폴더를 고르세요.")
            return
        self.load_db()
        db_by_id = {r["id"]: r for r in (self.db_rows or [])}
        uniq = scanner.unique_records(self.scan)
        dup_ids = sorted({r.id for r in self.scan.records} - {r.id for r in uniq})
        new = [r for r in uniq if r.id not in db_by_id]
        existing = [r for r in uniq if r.id in db_by_id]
        path_changes = [r for r in existing
                        if (db_by_id[r.id].get("폴더명"), db_by_id[r.id].get("파일명"), db_by_id[r.id].get("파일경로"))
                        != (r.폴더명, r.파일명, r.파일경로)]
        text = (f"새로 추가: {len(new)}건\n경로 갱신: {len(path_changes)}건\n"
                f"id 중복으로 제외: {len(dup_ids)}건" + (f" ({', '.join(str(x) for x in dup_ids)})" if dup_ids else "") +
                "\n\n이미 DB에 있는 id의 차량명·제조사 등은 바꾸지 않습니다.\n계속할까요?")
        if not new and not path_changes:
            QMessageBox.information(self, "DB 동기화", "추가하거나 갱신할 내용이 없습니다.\n" + (f"id 중복으로 제외: {', '.join(str(x) for x in dup_ids)}" if dup_ids else ""))
            return
        if QMessageBox.question(self, "DB 동기화", text,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            added, _skipped = self.db.add_rows([r.to_row() for r in new])
            changed = self.db.sync_paths([r.to_row() for r in existing])
        except DbError as exc:
            QMessageBox.warning(self, "DB 동기화", str(exc))
            return
        self.refresh()
        QMessageBox.information(self, "DB 동기화", f"추가 {len(added)}건, 경로 갱신 {len(changed)}건을 반영했습니다.")

    # ------------------------------------------------------------------ 수정
    def handle_edit(self, vid: int, col: str, text: str) -> bool:
        """표에서 칸을 고쳤을 때 호출. 폴더·데이터 파일 이름도 함께 바꾸고 DB에 저장한다."""
        if not self.db.connected or col not in EDITABLE:
            return False
        ok, value, msg = fsops.validate_field(col, text)
        if not ok:
            QMessageBox.warning(self, "입력 오류", msg)
            return False
        before = next((r for r in self.model.rows if r["id"] == vid), None)
        if before is None:
            return False
        current = before.get(col)
        if value == current:
            return False
        after = dict(before)
        after[col] = value
        plan = fsops.plan_rename(before, after, self.settings.get("root") or "")
        if plan.error:
            QMessageBox.warning(self, "수정 불가", plan.error)
            return False
        question = f"{col}을(를) '{cell_text(current)}' → '{cell_text(value)}'(으)로 바꿉니다.\n\n"
        if plan.folder_exists:
            question += f"폴더 이름도 함께 바꿉니다:\n{plan.old_folder.name}\n→ {plan.new_folder.name}\n"
            if plan.renames_file:
                question += f"\n파일 이름도 함께 바꿉니다:\n{plan.old_file}\n→ {plan.new_file}\n"
        else:
            question += "폴더를 찾을 수 없어 DB 값만 바꿉니다.\n"
        question += "\n계속할까요?"
        if QMessageBox.question(self, "수정 확인", question,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        try:
            fsops.apply_rename(plan)
        except OSError as exc:
            QMessageBox.warning(self, "폴더 이름 변경 실패",
                                f"폴더나 파일이 다른 프로그램에서 열려 있는지 확인하세요.\n{exc}")
            return False
        new_paths = None
        if plan.folder_exists:
            new_paths = (plan.new_folder.name, plan.new_file, plan.new_file_path)
        try:
            self.db.apply_edit(vid, col, value, new_paths)
        except DbError as exc:
            fsops.rollback_rename(plan)
            QMessageBox.warning(self, "DB 저장 실패", f"{exc}\n폴더 이름은 원래대로 돌렸습니다.")
            return False
        QTimer.singleShot(0, self.refresh)
        return True

    # ------------------------------------------------------------------ 삭제
    def do_delete(self) -> None:
        if not self.db.connected:
            QMessageBox.information(self, "삭제", "먼저 DB에 연결하세요.")
            return
        rows = self.selected_rows()
        if not rows:
            QMessageBox.information(self, "삭제", "삭제할 행을 먼저 선택하세요.")
            return
        ids = [r["id"] for r in rows]
        if QMessageBox.question(
                self, "삭제 확인",
                f"DB에서 {len(ids)}행을 삭제합니다.\n{', '.join(str(x) for x in ids)}\n\n폴더와 데이터 파일은 삭제하지 않습니다.\n"
                "[변경 이력]에서 되돌릴 수 있습니다. 계속할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            for vid in ids:
                self.db.delete_row(vid)
        except DbError as exc:
            QMessageBox.warning(self, "삭제", str(exc))
        self.refresh()

    # ------------------------------------------------------------------ 이력
    def show_history(self) -> None:
        if not self.db.connected:
            QMessageBox.information(self, "변경 이력", "먼저 DB에 연결하세요.")
            return
        HistoryDialog(self, self.db, self.undo_log).exec()

    def undo_log(self, log_id: int) -> str:
        entry = self.db.get_log(log_id)
        if entry["되돌림"]:
            raise DbError("이미 되돌린 이력입니다.")
        op, col = entry["작업"], entry["열"]
        if op == "수정" and col in EDITABLE:
            vid = int(entry["새값"]) if col == "id" else entry["id"]
            row = next((r for r in self.model.rows if r["id"] == vid), None)
            if row is None:
                raise DbError(f"id {vid} 행이 없어 되돌릴 수 없습니다.")
            if col != "id" and cell_text(row.get(col)) != (entry["새값"] or ""):
                raise DbError("이 값은 이후에 다시 바뀌어서 되돌릴 수 없습니다. 더 최근 이력부터 되돌리세요.")
            if not self.handle_edit(vid, col, entry["이전값"] or ""):
                return ""
            self.db.mark_undone(log_id)
            return "되돌렸습니다. 폴더 이름도 함께 바뀌었습니다."
        if op == "삭제":
            vid = self.db.undo_delete(log_id)
            self.refresh()
            return f"id {vid} 행을 복구했습니다."
        if op == "추가":
            if QMessageBox.question(self, "추가 취소", "이 행을 DB에서 지웁니다. (폴더는 그대로) 계속할까요?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return ""
            vid = self.db.undo_add(log_id)
            self.refresh()
            return f"id {vid} 행을 DB에서 지웠습니다."
        raise DbError("이 이력은 되돌릴 수 없습니다. (경로 갱신·복구 기록)")

    # ------------------------------------------------------------------ 내보내기
    def visible_rows(self) -> List[dict]:
        return [self.model.rows[self.proxy.mapToSource(self.proxy.index(i, 0)).row()]
                for i in range(self.proxy.rowCount())]

    def export_xlsx(self) -> None:
        rows = self.visible_rows()
        if not rows:
            QMessageBox.information(self, "엑셀", "내보낼 행이 없습니다.")
            return
        name = f"차량DB_{datetime.now():%Y%m%d}.xlsx"
        start = str(Path(self.settings.get("root") or Path.home()) / name)
        path, _ = QFileDialog.getSaveFileName(self, "엑셀로 내보내기", start, "Excel (*.xlsx)")
        if not path:
            return
        try:
            export.export_excel(path, rows, scanner.flatten_issues(self.issue_map, self.general_issues))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "엑셀", f"저장하지 못했습니다: {exc}")
            return
        QMessageBox.information(self, "엑셀", f"저장했습니다.\n{path}")

    def export_pdf(self) -> None:
        rows = self.visible_rows()
        if not rows:
            QMessageBox.information(self, "PDF", "내보낼 행이 없습니다.")
            return
        with_graphs = QMessageBox.question(
            self, "PDF 보고서", "각 id의 그래프도 포함할까요?\n(행이 많으면 시간이 걸립니다.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes
        name = f"차량DB_보고서_{datetime.now():%Y%m%d}.pdf"
        start = str(Path(self.settings.get("root") or Path.home()) / name)
        path, _ = QFileDialog.getSaveFileName(self, "PDF 보고서 저장", start, "PDF (*.pdf)")
        if not path:
            return
        now = datetime.now()

        def loader(r):
            csv_path = scanner.resolve_csv_path(r, self.settings.get("root") or "")
            if csv_path is None:
                raise FileNotFoundError("CSV 없음")
            df, _enc = csvgraph.read_csv(str(csv_path))
            return str(r["id"]), df

        try:
            export.export_pdf(path, rows, scanner.flatten_issues(self.issue_map, self.general_issues),
                              with_graphs, loader, f"작성 : {now.year}년 {now.month}월 {now.day}일, Shin Bosung")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "PDF", f"저장하지 못했습니다: {exc}")
            return
        QMessageBox.information(self, "PDF", f"저장했습니다.\n{path}")

    # ------------------------------------------------------------------ 변환
    def _find_blf2csv_exe(self) -> Path | None:
        rel_candidates = (
            Path("DataToChart.exe"),
            Path("DataToChart") / "DataToChart.exe",
            Path("BLF2CSV_Analyzer.exe"),
            Path("DataToChart") / "BLF2CSV_Analyzer.exe",
        )
        bases: List[Path] = []
        if getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).resolve().parent
            bases.extend([exe_dir, exe_dir.parent, exe_dir.parent.parent])
        bases.extend([Path(__file__).resolve().parent.parent, Path.cwd()])
        for base in bases:
            for rel in rel_candidates:
                path = base / rel
                if path.is_file():
                    return path
        return None

    def _find_blf2csv_script(self) -> Path | None:
        rel = Path("DataToChart") / "blf_gui_app.py"
        candidates: List[Path] = []
        if getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).resolve().parent
            candidates.extend([exe_dir / rel, exe_dir.parent / rel, exe_dir.parent.parent / rel])
        candidates.append(Path(__file__).resolve().parent.parent / rel)
        candidates.append(Path.cwd() / rel)
        for path in candidates:
            if path.is_file():
                return path
        return None

    def run_blf2csv(self) -> None:
        exe = self._find_blf2csv_exe()
        if exe is not None:
            try:
                subprocess.Popen([str(exe)], cwd=str(exe.parent))
            except OSError as exc:
                QMessageBox.warning(self, "DataToChart", f"실행하지 못했습니다: {exc}")
                return
            self.statusBar().showMessage("DataToChart 변환·분석 프로그램을 실행했습니다.", 5000)
            return

        script = self._find_blf2csv_script()
        if script is not None and not getattr(sys, "frozen", False):
            try:
                subprocess.Popen([sys.executable, str(script)], cwd=str(script.parent))
            except OSError as exc:
                QMessageBox.warning(self, "DataToChart", f"실행하지 못했습니다: {exc}")
                return
            self.statusBar().showMessage("DataToChart 변환·분석 프로그램(Python)을 실행했습니다.", 5000)
            return

        expected = Path(__file__).resolve().parent.parent / "DataToChart.exe"
        QMessageBox.warning(self, "DataToChart", f"실행 파일을 찾지 못했습니다.\n{expected}")

    # ------------------------------------------------------------------ 종료
    def open_manual(self) -> None:
        names = ("프로그램 사용 설명서.pdf", "차량DB관리자_사용_설명서.pdf")
        bases: List[Path] = []
        if getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).resolve().parent
            bases.extend([exe_dir, exe_dir.parent, exe_dir.parent.parent])
        bases.extend([Path(__file__).resolve().parent.parent, Path.cwd()])
        pdf = None
        for base in bases:
            for name in names:
                cand = base / name
                if cand.is_file():
                    pdf = cand
                    break
            if pdf is not None:
                break
        if pdf is None:
            QMessageBox.information(self, "사용 설명서", f"설명서 파일을 찾지 못했습니다.\n{bases[0] / names[0]}")
            return
        try:
            os.startfile(str(pdf))  # Windows 전용
        except (AttributeError, OSError) as exc:
            QMessageBox.warning(self, "사용 설명서", f"열 수 없습니다: {exc}")

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            APP_TITLE,
            f"<b>{APP_TITLE}</b> 버전 {__version__}<br><br>"
            "특수차량 측정 데이터 폴더와 PostgreSQL(vehicle2)을 함께 관리하는 프로그램입니다.<br>"
            "작성 : 2026년 11월 22일, Shin Bosung",
        )

    def closeEvent(self, event) -> None:
        self.db.close()
        super().closeEvent(event)
