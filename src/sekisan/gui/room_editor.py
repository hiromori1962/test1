"""室・仕上げ拾いタブ。"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..model import ExtraLine, Project, Room, RoomOpening
from ..rules import PARTS
from ..takeoff import PART_UNIT, TakeoffResult
from .widgets import Col, ObjectTable

SHAPES = [("rect", "矩形（幅×奥行）"), ("poly", "多角形（座標）"), ("direct", "面積・周長を直接入力")]


class FinishPicker(QDialog):
    """部位に適用する仕上げ（下地＋主仕上げ）をチェックで選ぶ。"""

    def __init__(self, project: Project, part: str, selected: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{part} の仕上げを選択")
        self.resize(560, 480)
        unit = PART_UNIT[part]
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        items = [f for f in project.finishes if f.unit == unit]
        order = {c: i for i, c in enumerate(selected)}
        items.sort(key=lambda f: order.get(f.code, 10_000))
        for f in items:
            it = QListWidgetItem(f"{f.code}　{f.name}　{f.spec}　［{f.layer}／{f.kamoku}］")
            it.setData(Qt.UserRole, f.code)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if f.code in selected else Qt.Unchecked)
            self.list.addItem(it)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"単位 {unit} の仕上げのみ表示。ドラッグで並べ替え（下地→仕上の順を推奨）"))
        lay.addWidget(self.list)
        lay.addWidget(bb)

    def selected(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]


def _spin(maxv=10_000.0, dec=3, step=0.1):
    s = QDoubleSpinBox()
    s.setRange(0, maxv)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setKeyboardTracking(False)
    return s


class RoomEditor(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Project | None = None
        self.room: Room | None = None
        self._loading = False
        self._last_res: TakeoffResult | None = None

        # 左: 室一覧
        self.room_list = QListWidget()
        self.room_list.currentRowChanged.connect(self._select_room)
        lbtn = QGridLayout()
        for i, (t, fn) in enumerate([("＋ 室追加", self.add_room), ("複製", self.dup_room),
                                     ("削除", self.del_room), ("↑", lambda: self.move_room(-1)),
                                     ("↓", lambda: self.move_room(1))]):
            b = QPushButton(t)
            b.clicked.connect(fn)
            lbtn.addWidget(b, i // 3, i % 3)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("室一覧（階 室名）"))
        ll.addWidget(self.room_list)
        ll.addLayout(lbtn)

        # 右: 室の入力
        self.e_floor = QLineEdit()
        self.e_name = QLineEdit()
        self.e_shape = QComboBox()
        for k, label in SHAPES:
            self.e_shape.addItem(label, k)
        self.e_w = _spin()
        self.e_d = _spin()
        self.e_poly = QLineEdit()
        self.e_poly.setPlaceholderText("例) 0,0; 6,0; 6,2; 2,2; 2,5; 0,5  （m・躯体面）")
        self.e_area = _spin(1e6, 2)
        self.e_perim = _spin(1e5, 2)
        self.e_ch = _spin(100, 3)
        self.e_bb = _spin(1, 3, 0.01)
        self.e_count = QSpinBox()
        self.e_count.setRange(1, 999)
        self.e_note = QLineEdit()

        geo = QGroupBox("室の形状（寸法は躯体又は準躯体表面の設計寸法・m）")
        g = QGridLayout(geo)
        g.addWidget(QLabel("階"), 0, 0); g.addWidget(self.e_floor, 0, 1)
        g.addWidget(QLabel("室名"), 0, 2); g.addWidget(self.e_name, 0, 3)
        g.addWidget(QLabel("室数"), 0, 4); g.addWidget(self.e_count, 0, 5)
        g.addWidget(QLabel("形状"), 1, 0); g.addWidget(self.e_shape, 1, 1)
        g.addWidget(QLabel("幅"), 1, 2); g.addWidget(self.e_w, 1, 3)
        g.addWidget(QLabel("奥行"), 1, 4); g.addWidget(self.e_d, 1, 5)
        g.addWidget(QLabel("座標"), 2, 0); g.addWidget(self.e_poly, 2, 1, 1, 5)
        g.addWidget(QLabel("面積"), 3, 0); g.addWidget(self.e_area, 3, 1)
        g.addWidget(QLabel("周長"), 3, 2); g.addWidget(self.e_perim, 3, 3)
        g.addWidget(QLabel("天井高"), 4, 0); g.addWidget(self.e_ch, 4, 1)
        g.addWidget(QLabel("幅木高"), 4, 2); g.addWidget(self.e_bb, 4, 3)
        g.addWidget(QLabel("備考"), 5, 0); g.addWidget(self.e_note, 5, 1, 1, 5)

        fin = QGroupBox("部位別仕上げ（仕上コードをカンマ区切り／［選択］で一覧から）")
        fl = QFormLayout(fin)
        self.e_fin: dict[str, QLineEdit] = {}
        for p in PARTS:
            le = QLineEdit()
            btn = QPushButton("選択…")
            btn.clicked.connect(lambda _=False, part=p: self._pick(part))
            h = QHBoxLayout()
            h.addWidget(le)
            h.addWidget(btn)
            self.e_fin[p] = le
            le.editingFinished.connect(self._form_changed)
            fl.addRow(p, h)

        for w in (self.e_floor, self.e_name, self.e_poly, self.e_note):
            w.editingFinished.connect(self._form_changed)
        for w in (self.e_w, self.e_d, self.e_area, self.e_perim, self.e_ch, self.e_bb):
            w.valueChanged.connect(self._form_changed)
        self.e_count.valueChanged.connect(self._form_changed)
        self.e_shape.currentIndexChanged.connect(self._form_changed)

        self.t_open = ObjectTable([
            Col("code", "建具", "choice", 120, lambda: [o.code for o in self.project.openings] if self.project else []),
            Col("count", "箇所数", "int", 70),
        ], lambda: RoomOpening(self.project.openings[0].code if self.project and self.project.openings else "", 1),
            compact=True)
        self.t_open.changed.connect(self._sub_changed)
        self.t_extra = ObjectTable([
            Col("finish_code", "仕上コード", "choice", 90, lambda: [f.code for f in self.project.finishes] if self.project else []),
            Col("expr", "計算式（例 0.6*2.7*4）", "str", 200),
            Col("deduct", "控除", "bool", 50),
            Col("note", "摘要", "str", 120),
        ], lambda: ExtraLine(self.project.finishes[0].code if self.project and self.project.finishes else "", ""),
            compact=True)
        self.t_extra.changed.connect(self._sub_changed)

        og = QGroupBox("開口部（建具）")
        QVBoxLayout(og).addWidget(self.t_open)
        eg = QGroupBox("追加・控除（柱型・梁型・外部仕上げ等の手拾い）")
        QVBoxLayout(eg).addWidget(self.t_extra)

        self.geo_label = QLabel()
        self.geo_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.result = QTableWidget(0, 7)
        self.result.setHorizontalHeaderLabels(["部位", "コード", "名称", "計算式", "1室", "室数", "数量"])
        self.result.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for i, w in enumerate([50, 60, 170, 380, 70, 45, 80]):
            self.result.setColumnWidth(i, w)
        self.result.horizontalHeader().setStretchLastSection(True)
        rg = QGroupBox("この室の拾い結果")
        rl = QVBoxLayout(rg)
        rl.addWidget(self.geo_label)
        rl.addWidget(self.result)

        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        c1 = QVBoxLayout()
        c1.addWidget(geo)
        c1.addWidget(fin)
        c2 = QVBoxLayout()
        c2.addWidget(og, 2)
        c2.addWidget(eg, 3)
        tl.addLayout(c1, 3)
        tl.addLayout(c2, 2)

        right = QSplitter(Qt.Vertical)
        right.addWidget(top)
        right.addWidget(rg)
        right.setSizes([480, 300])
        self.form = right

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([220, 1100])
        lay = QVBoxLayout(self)
        lay.addWidget(split)

    # ---- project binding ----
    def set_project(self, project: Project) -> None:
        self.project = project
        self.refresh_list()
        self.room_list.setCurrentRow(0 if project.rooms else -1)
        self._select_room(self.room_list.currentRow())

    def refresh_list(self) -> None:
        cur = self.room_list.currentRow()
        self.room_list.blockSignals(True)
        self.room_list.clear()
        for r in self.project.rooms:
            self.room_list.addItem(f"{r.label}" + (f" ×{r.count}" if r.count > 1 else ""))
        self.room_list.blockSignals(False)
        if 0 <= cur < self.room_list.count():
            self.room_list.setCurrentRow(cur)

    def _select_room(self, idx: int) -> None:
        if not self.project or not (0 <= idx < len(self.project.rooms)):
            self.room = None
            self.form.setEnabled(False)
            return
        self.form.setEnabled(True)
        self.room = r = self.project.rooms[idx]
        self._loading = True
        self.e_floor.setText(r.floor)
        self.e_name.setText(r.name)
        self.e_shape.setCurrentIndex([k for k, _ in SHAPES].index(r.shape) if r.shape in dict(SHAPES) else 0)
        self.e_w.setValue(r.width)
        self.e_d.setValue(r.depth)
        self.e_poly.setText(r.polygon)
        self.e_area.setValue(r.area)
        self.e_perim.setValue(r.perimeter)
        self.e_ch.setValue(r.ceiling_height)
        self.e_bb.setValue(r.baseboard_height)
        self.e_count.setValue(r.count)
        self.e_note.setText(r.note)
        for p in PARTS:
            self.e_fin[p].setText(", ".join(r.finishes.get(p, [])))
        self._update_shape_enabled()
        self.t_open.set_objects(r.openings)
        self.t_extra.set_objects(r.extras)
        self._loading = False
        if self._last_res is not None:
            self.show_result(self._last_res)

    def _update_shape_enabled(self) -> None:
        k = self.e_shape.currentData()
        self.e_w.setEnabled(k == "rect")
        self.e_d.setEnabled(k == "rect")
        self.e_poly.setEnabled(k == "poly")
        self.e_area.setEnabled(k == "direct")
        self.e_perim.setEnabled(k == "direct")

    def _form_changed(self, *_) -> None:
        if self._loading or self.room is None:
            return
        r = self.room
        r.floor = self.e_floor.text().strip()
        r.name = self.e_name.text().strip()
        r.shape = self.e_shape.currentData()
        r.width = self.e_w.value()
        r.depth = self.e_d.value()
        r.polygon = self.e_poly.text()
        r.area = self.e_area.value()
        r.perimeter = self.e_perim.value()
        r.ceiling_height = self.e_ch.value()
        r.baseboard_height = self.e_bb.value()
        r.count = self.e_count.value()
        r.note = self.e_note.text()
        for p in PARTS:
            r.finishes[p] = [c.strip() for c in self.e_fin[p].text().replace("、", ",").split(",") if c.strip()]
        self._update_shape_enabled()
        self.refresh_list()
        self.changed.emit()

    def _sub_changed(self) -> None:
        if not self._loading:
            self.changed.emit()

    def _pick(self, part: str) -> None:
        if self.room is None:
            return
        dlg = FinishPicker(self.project, part, self.room.finishes.get(part, []), self)
        if dlg.exec():
            self.e_fin[part].setText(", ".join(dlg.selected()))
            self._form_changed()

    # ---- room list ops ----
    def add_room(self) -> None:
        idx = self.room_list.currentRow()
        base = self.project.rooms[idx] if idx >= 0 else None
        r = Room(floor=base.floor if base else "1F", name="新規室", width=5.0, depth=5.0)
        pos = idx + 1 if idx >= 0 else len(self.project.rooms)
        self.project.rooms.insert(pos, r)
        self.refresh_list()
        self.room_list.setCurrentRow(pos)
        self.changed.emit()

    def dup_room(self) -> None:
        idx = self.room_list.currentRow()
        if idx < 0:
            return
        r = copy.deepcopy(self.project.rooms[idx])
        r.name += "（複製）"
        self.project.rooms.insert(idx + 1, r)
        self.refresh_list()
        self.room_list.setCurrentRow(idx + 1)
        self.changed.emit()

    def del_room(self) -> None:
        idx = self.room_list.currentRow()
        if idx < 0:
            return
        del self.project.rooms[idx]
        self.refresh_list()
        self.room_list.setCurrentRow(min(idx, len(self.project.rooms) - 1))
        self._select_room(self.room_list.currentRow())
        self.changed.emit()

    def move_room(self, d: int) -> None:
        idx = self.room_list.currentRow()
        t = idx + d
        rooms = self.project.rooms
        if idx < 0 or not (0 <= t < len(rooms)):
            return
        rooms[idx], rooms[t] = rooms[t], rooms[idx]
        self.refresh_list()
        self.room_list.setCurrentRow(t)
        self.changed.emit()

    # ---- results ----
    def show_result(self, res: TakeoffResult) -> None:
        self._last_res = res
        self.result.setRowCount(0)
        if self.room is None:
            self.geo_label.setText("")
            return
        idx = self.project.rooms.index(self.room)
        g = res.geoms.get(idx)
        if g:
            txt = (f"面積 {g.area:,.2f} m2　周長 {g.perimeter:,.2f} m　"
                   f"開口控除 {g.opening_area:,.2f} m2　幅木欠除幅 {g.floor_opening_width:,.2f} m")
            if g.skipped_openings:
                txt += f"\n0.5m2以下で欠除しない開口: {', '.join(g.skipped_openings)}"
        else:
            txt = "形状が不正です"
        warns = [w for w in res.warnings if w.startswith(self.room.label + ":")]
        if warns:
            txt += "\n⚠ " + "\n⚠ ".join(w.split(": ", 1)[1] for w in warns)
        self.geo_label.setText(txt)
        fmap = self.project.finish_map()
        lines = [l for l in res.lines if l.room_index == idx]
        for ln in lines:
            r = self.result.rowCount()
            self.result.insertRow(r)
            f = fmap.get(ln.finish_code)
            vals = [ln.part, ln.finish_code, f"{f.name} {f.spec}" if f else "", ln.formula,
                    f"{ln.qty_each:,.2f}", str(ln.count), f"{ln.qty:,.2f} {ln.unit}"]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c >= 4:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.result.setItem(r, c, it)
