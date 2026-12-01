"""연결 창, 점검 결과 창, 변경 이력 창."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from . import config
from .db import ConnParams, Database, DatabaseMissing, DbError, create_database_if_missing


def open_database(parent, db: Database, params: ConnParams) -> bool:
    """접속한다. vehicle 데이터베이스가 없으면 만들어도 되는지 묻는다."""
    try:
        db.connect(params)
        return True
    except DatabaseMissing:
        answer = QMessageBox.question(
            parent, "데이터베이스 만들기",
            f"서버에는 연결되었지만 데이터베이스 '{params.dbname}'가 없습니다.\n새로 만들까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return False
        try:
            create_database_if_missing(params)
            db.connect(params)
            return True
        except DbError as exc:
            QMessageBox.warning(parent, "연결 실패", str(exc))
            return False
    except DbError as exc:
        QMessageBox.warning(parent, "연결 실패", str(exc))
        return False


class ConnectDialog(QDialog):
    def __init__(self, parent, settings: dict) -> None:
        super().__init__(parent)
        self.setWindowTitle("DB 연결")
        self.setMinimumWidth(380)
        form = QFormLayout()
        self.host = QLineEdit(str(settings.get("host", "localhost")))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(settings.get("port", 5432)))
        self.dbname = QLineEdit(str(settings.get("dbname", "vehicle")))
        self.user = QLineEdit(str(settings.get("user", "postgres")))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("PostgreSQL 비밀번호를 여기에 입력")
        self.show_pw = QCheckBox("비밀번호 표시")
        self.show_pw.toggled.connect(
            lambda checked: self.password.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        pw_row = QHBoxLayout()
        pw_row.setContentsMargins(0, 0, 0, 0)
        pw_row.addWidget(self.password, 1)
        pw_row.addWidget(self.show_pw)
        self.remember = QCheckBox("이 PC에 비밀번호 기억 (Windows 자격 증명)")
        self.remember.setChecked(bool(settings.get("remember_password", False)))
        form.addRow("서버(호스트)", self.host)
        form.addRow("포트", self.port)
        form.addRow("데이터베이스", self.dbname)
        form.addRow("사용자", self.user)
        form.addRow("비밀번호", pw_row)
        form.addRow("", self.remember)
        saved = config.get_saved_password(self.user.text(), self.host.text(), self.port.value())
        if saved:
            self.password.setText(saved)
        else:
            self.password.setFocus()
        self.test_btn = QPushButton("연결 테스트")
        self.test_btn.clicked.connect(self.test)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("연결")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.test_btn)
        row.addStretch(1)
        row.addWidget(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("PostgreSQL 서버에 연결합니다. 비밀번호는 이 창에서 직접 입력하세요."))
        layout.addLayout(form)
        layout.addLayout(row)

    def params(self) -> ConnParams:
        return ConnParams(self.host.text().strip(), self.port.value(), self.dbname.text().strip(),
                          self.user.text().strip(), self.password.text())

    def test(self) -> None:
        tmp = Database()
        if open_database(self, tmp, self.params()):
            QMessageBox.information(self, "연결 테스트", "연결에 성공했습니다.")
        tmp.close()


class IssuesDialog(QDialog):
    def __init__(self, parent, issues) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"점검 결과 ({len(issues)}건)")
        self.resize(900, 420)
        table = QTableWidget(len(issues), 4)
        table.setHorizontalHeaderLabels(["수준", "id", "내용", "위치"])
        for r, i in enumerate(issues):
            for c, text in enumerate([i.level, i.vid, i.message, i.path]):
                table.setItem(r, c, QTableWidgetItem("" if text is None else str(text)))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.resizeColumnToContents(0)
        table.resizeColumnToContents(1)
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        layout = QVBoxLayout(self)
        if not issues:
            layout.addWidget(QLabel("경고·오류가 없습니다."))
        layout.addWidget(table)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)


class HistoryDialog(QDialog):
    """vehicle2_log 목록. 선택한 이력을 되돌린다."""

    def __init__(self, parent, db: Database, undo_callback) -> None:
        super().__init__(parent)
        self.db = db
        self.undo_callback = undo_callback
        self.setWindowTitle("변경 이력")
        self.resize(940, 460)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["번호", "시각", "작업", "id", "열", "이전값", "새값", "상태"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        undo = QPushButton("선택 항목 되돌리기")
        undo.clicked.connect(self.undo)
        reload_btn = QPushButton("새로고침")
        reload_btn.clicked.connect(self.load)
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(undo)
        buttons.addWidget(reload_btn)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("수정·삭제·추가한 기록입니다. 폴더 이름은 수정을 되돌릴 때 함께 바뀝니다."))
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        self.load()

    def load(self) -> None:
        try:
            rows = self.db.fetch_log(300)
        except DbError as exc:
            QMessageBox.warning(self, "이력", str(exc))
            return
        self.table.setRowCount(len(rows))
        for r, e in enumerate(rows):
            when = e["시각"]
            when = when.strftime("%Y-%m-%d %H:%M:%S") if hasattr(when, "strftime") else str(when)[:19]
            status = "되돌림 완료" if e["되돌림"] else ""
            vals = [e["log_id"], when, e["작업"], e["id"], e["열"], e["이전값"], e["새값"], status]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem("" if v is None else str(v)))
        self.table.resizeColumnsToContents()

    def undo(self) -> None:
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            QMessageBox.information(self, "되돌리기", "되돌릴 이력을 먼저 선택하세요.")
            return
        log_id = int(self.table.item(sel[0].row(), 0).text())
        try:
            message = self.undo_callback(log_id)
        except DbError as exc:
            QMessageBox.warning(self, "되돌리기", str(exc))
            return
        if message:
            QMessageBox.information(self, "되돌리기", message)
        self.load()
