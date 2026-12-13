"""汎用ウィジェット: dataclass のリストを表形式で編集する ObjectTable。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QPushButton, QStyledItemDelegate,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)


@dataclass
class Col:
    attr: str
    header: str
    kind: str = "str"           # str / float / int / bool / choice
    width: int = 100
    choices: Callable[[], list[str]] | list[str] | None = None
    editable_choice: bool = False


class ComboDelegate(QStyledItemDelegate):
    def __init__(self, col: Col, parent=None):
        super().__init__(parent)
        self.col = col

    def createEditor(self, parent, option, index):
        cb = QComboBox(parent)
        ch = self.col.choices() if callable(self.col.choices) else (self.col.choices or [])
        cb.addItems(ch)
        cb.setEditable(self.col.editable_choice)
        return cb

    def setEditorData(self, editor, index):
        v = index.data(Qt.EditRole) or ""
        i = editor.findText(v)
        if i >= 0:
            editor.setCurrentIndex(i)
        elif editor.isEditable():
            editor.setEditText(v)

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText(), Qt.EditRole)


class ObjectTable(QWidget):
    changed = Signal()

    def __init__(self, cols: list[Col], factory: Callable[[], Any], parent=None, compact=False):
        super().__init__(parent)
        self.cols = cols
        self.factory = factory
        self.objects: list = []
        self._loading = False

        self.table = QTableWidget(0, len(cols))
        self.table.setHorizontalHeaderLabels([c.header for c in cols])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.AllEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(24)
        hh = self.table.horizontalHeader()
        for i, c in enumerate(cols):
            self.table.setColumnWidth(i, c.width)
            if c.kind == "choice":
                self.table.setItemDelegateForColumn(i, ComboDelegate(c, self.table))
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        self.table.itemChanged.connect(self._on_item_changed)

        btns = QHBoxLayout()
        for text, fn in [("＋ 行追加", self.add_row), ("行複製", self.dup_row), ("－ 行削除", self.del_row),
                         ("↑", lambda: self.move(-1)), ("↓", lambda: self.move(1))]:
            b = QPushButton(text)
            if compact:
                b.setMaximumWidth(80)
            b.clicked.connect(fn)
            btns.addWidget(b)
        btns.addStretch()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(btns)
        lay.addWidget(self.table)

    # ---- data binding ----
    def set_objects(self, objs: list) -> None:
        self.objects = objs
        self._loading = True
        self.table.setRowCount(0)
        for o in objs:
            self._append_row(o)
        self._loading = False

    def _append_row(self, o) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        for i, c in enumerate(self.cols):
            v = getattr(o, c.attr)
            it = QTableWidgetItem()
            if c.kind == "bool":
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if v else Qt.Unchecked)
            else:
                it.setData(Qt.EditRole, self._fmt(c, v))
                if c.kind in ("float", "int"):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, i, it)

    @staticmethod
    def _fmt(c: Col, v):
        if c.kind == "float":
            return f"{v:g}" if isinstance(v, (int, float)) else str(v)
        return str(v)

    def _on_item_changed(self, it: QTableWidgetItem) -> None:
        if self._loading:
            return
        r, ci = it.row(), it.column()
        if r >= len(self.objects):
            return
        c = self.cols[ci]
        o = self.objects[r]
        try:
            if c.kind == "bool":
                v = it.checkState() == Qt.Checked
            elif c.kind == "float":
                v = float(str(it.text()).replace(",", "") or 0)
            elif c.kind == "int":
                v = int(float(it.text() or 0))
            else:
                v = it.text()
        except ValueError:
            self._loading = True
            it.setData(Qt.EditRole, self._fmt(c, getattr(o, c.attr)))
            self._loading = False
            return
        setattr(o, c.attr, v)
        self.changed.emit()

    def current_row(self) -> int:
        return self.table.currentRow()

    def add_row(self) -> None:
        o = self.factory()
        r = self.current_row()
        pos = r + 1 if r >= 0 else len(self.objects)
        self.objects.insert(pos, o)
        self.set_objects(self.objects)
        self.table.setCurrentCell(pos, 0)
        self.changed.emit()

    def dup_row(self) -> None:
        import copy
        r = self.current_row()
        if r < 0:
            return
        self.objects.insert(r + 1, copy.deepcopy(self.objects[r]))
        self.set_objects(self.objects)
        self.table.setCurrentCell(r + 1, 0)
        self.changed.emit()

    def del_row(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        if not rows and self.current_row() >= 0:
            rows = [self.current_row()]
        for r in rows:
            del self.objects[r]
        self.set_objects(self.objects)
        self.changed.emit()

    def move(self, d: int) -> None:
        r = self.current_row()
        t = r + d
        if r < 0 or not (0 <= t < len(self.objects)):
            return
        self.objects[r], self.objects[t] = self.objects[t], self.objects[r]
        self.set_objects(self.objects)
        self.table.setCurrentCell(t, 0)
        self.changed.emit()
