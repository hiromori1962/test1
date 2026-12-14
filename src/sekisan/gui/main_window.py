"""メインウィンドウ。"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QFont, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import __version__
from ..estimate import Estimate, build_estimate
from ..excel import export_report, export_template, import_workbook
from ..exchange import export_estimate_csv, import_price_csv
from ..model import FinishItem, OpeningType, Project
from ..rules import KAMOKU_ORDER, LAYERS, money_format, qty_format
from ..sample import sample_project
from .room_editor import RoomEditor
from .widgets import Col, ObjectTable

APP = "建築積算（仕上げ拾い）"
EXT = "積算プロジェクト (*.skp.json)"
PRICE_TYPES = ["", "市場単価", "物価資料", "見積", "複合単価", "RIBC", "サンプル"]


class InfoTab(QWidget):
    def __init__(self, on_change):
        super().__init__()
        self.on_change = on_change
        self.project: Project | None = None
        self.fields: dict[str, QWidget] = {}
        box = QGroupBox("工事概要")
        f = QFormLayout(box)
        for key, label in [("name", "工事名"), ("client", "発注者"), ("location", "工事場所"),
                           ("floors", "階数"), ("price_date", "単価適用年月"), ("author", "作成者"), ("note", "備考")]:
            w = QLineEdit()
            w.editingFinished.connect(self._changed)
            self.fields[key] = w
            f.addRow(label, w)
        self.structure = QComboBox()
        self.structure.addItems(["RC", "S", "SRC", "W"])
        self.structure.currentIndexChanged.connect(self._changed)
        f.insertRow(3, "構造", self.structure)
        self.total_area = QDoubleSpinBox()
        self.total_area.setRange(0, 1e7)
        self.total_area.setDecimals(2)
        self.total_area.valueChanged.connect(self._changed)
        f.insertRow(5, "延べ面積(m2)", self.total_area)

        sbox = QGroupBox("計算設定（公共建築数量積算基準。採用する版に合わせて確認）")
        s = QFormLayout(sbox)
        self.calc_dec = QSpinBox(); self.calc_dec.setRange(0, 4)
        self.est_dec = QSpinBox(); self.est_dec.setRange(0, 3)
        self.int_from = QDoubleSpinBox(); self.int_from.setRange(0, 1e6); self.int_from.setDecimals(0)
        self.int_from.setSpecialValueText("無効")
        self.open_min = QDoubleSpinBox(); self.open_min.setDecimals(2); self.open_min.setSingleStep(0.1)
        self.band_min = QDoubleSpinBox(); self.band_min.setDecimals(3); self.band_min.setSingleStep(0.01)
        self.amount_mode = QComboBox()
        for label, key in [("行わない（基本）", "none"), ("円未満切捨て", "floor"), ("円未満四捨五入", "round")]:
            self.amount_mode.addItem(label, key)
        s.addRow("計算過程の小数桁（m）", self.calc_dec)
        s.addRow("内訳書数量の小数桁", self.est_dec)
        s.addRow("この数量以上は整数", self.int_from)
        s.addRow("開口部を欠除しない面積（以下, m2）", self.open_min)
        s.addRow("幅木等で欠除しない幅（以下, m）", self.band_min)
        s.addRow("細目金額の端数処理", self.amount_mode)
        for w in (self.calc_dec, self.est_dec, self.int_from, self.open_min, self.band_min):
            w.valueChanged.connect(self._changed)
        self.amount_mode.currentIndexChanged.connect(self._changed)

        lay = QHBoxLayout(self)
        lay.addWidget(box, 3)
        lay.addWidget(sbox, 2)
        self._loading = False

    def set_project(self, p: Project) -> None:
        self.project = p
        self._loading = True
        for k, w in self.fields.items():
            w.setText(str(getattr(p.info, k)))
        self.structure.setCurrentText(p.info.structure)
        self.total_area.setValue(p.info.total_area)
        st = p.settings
        self.calc_dec.setValue(st.calc_decimals)
        self.est_dec.setValue(st.estimate_decimals)
        self.int_from.setValue(st.estimate_integer_from)
        self.open_min.setValue(st.opening_min_deduct_area)
        self.band_min.setValue(st.band_min_deduct_width)
        self.amount_mode.setCurrentIndex(max(self.amount_mode.findData(st.amount_rounding), 0))
        self._loading = False

    def _changed(self, *_):
        if self._loading or not self.project:
            return
        p = self.project
        for k, w in self.fields.items():
            setattr(p.info, k, w.text())
        p.info.structure = self.structure.currentText()
        p.info.total_area = self.total_area.value()
        st = p.settings
        st.calc_decimals = self.calc_dec.value()
        st.estimate_decimals = self.est_dec.value()
        st.estimate_integer_from = self.int_from.value()
        st.opening_min_deduct_area = self.open_min.value()
        st.band_min_deduct_width = self.band_min.value()
        st.amount_rounding = self.amount_mode.currentData()
        self.on_change()


class EstimateTab(QWidget):
    def __init__(self):
        super().__init__()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["名称", "摘要", "数量", "単位", "単価", "金額", "単価種別・出典"])
        for i, w in enumerate([260, 240, 90, 50, 100, 120, 200]):
            self.tree.setColumnWidth(i, w)
        self.total = QLabel()
        f = self.total.font(); f.setPointSize(f.pointSize() + 2); f.setBold(True)
        self.total.setFont(f)

        self.lines = QTableWidget(0, 9)
        self.lines.setHorizontalHeaderLabels(["階", "室名", "部位", "コード", "名称", "計算式", "1室", "室数", "数量"])
        self.lines.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for i, w in enumerate([50, 110, 50, 60, 180, 380, 70, 45, 80]):
            self.lines.setColumnWidth(i, w)
        self.warns = QListWidget()

        tabs = QTabWidget()
        w1 = QWidget(); l1 = QVBoxLayout(w1); l1.addWidget(self.total); l1.addWidget(self.tree)
        tabs.addTab(w1, "内訳書（科目別）")
        tabs.addTab(self.lines, "拾い表（全室）")
        tabs.addTab(self.warns, "警告")
        self.tabs = tabs
        QVBoxLayout(self).addWidget(tabs)

    def show(self, project: Project, est: Estimate) -> None:  # noqa: A003
        fmap = project.finish_map()
        self.tree.clear()
        for g in est.groups:
            top = QTreeWidgetItem([g.kamoku, "", "", "", "", money_format(g.total), ""])
            fnt = top.font(0); fnt.setBold(True)
            for c in range(7):
                top.setFont(c, fnt)
            top.setTextAlignment(5, Qt.AlignRight)
            for r in g.rows:
                f = fmap[r.code]
                src = " / ".join(x for x in (f.price_type, f.price_source) if x)
                it = QTreeWidgetItem([f"{r.code} {r.name}", r.spec, qty_format(r.qty, project.settings),
                                      r.unit, money_format(r.unit_price), money_format(r.amount), src])
                for c in (2, 4, 5):
                    it.setTextAlignment(c, Qt.AlignRight)
                if r.unit_price <= 0:
                    it.setForeground(4, Qt.red)
                top.addChild(it)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.total.setText(f"直接工事費（仕上げ）合計　{money_format(est.total)} 円　　"
                           f"（{len(est.takeoff.lines)} 拾い行／警告 {len(est.warnings)} 件）")

        self.lines.setRowCount(len(est.takeoff.lines))
        for r, ln in enumerate(est.takeoff.lines):
            f = fmap.get(ln.finish_code)
            vals = [ln.floor, ln.room, ln.part, ln.finish_code, f.name if f else "", ln.formula,
                    f"{ln.qty_each:,.2f}", str(ln.count), f"{ln.qty:,.2f} {ln.unit}"]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c >= 6:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.lines.setItem(r, c, it)
        self.warns.clear()
        self.warns.addItems(est.warnings or ["警告はありません"])
        self.tabs.setTabText(2, f"警告（{len(est.warnings)}）")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1400, 860)
        self.path: Path | None = None
        self.dirty = False
        self.project = Project()
        self.estimate: Estimate | None = None

        self.info_tab = InfoTab(self.mark_changed)
        self.fin_tab = ObjectTable([
            Col("code", "コード", width=70),
            Col("name", "名称", width=220),
            Col("spec", "摘要", width=200),
            Col("unit", "単位", "choice", 55, ["m2", "m", "箇所", "式"], editable_choice=True),
            Col("kamoku", "科目", "choice", 110, KAMOKU_ORDER, editable_choice=True),
            Col("layer", "層", "choice", 70, LAYERS),
            Col("unit_price", "単価(円)", "float", 90),
            Col("price_type", "単価種別", "choice", 90, PRICE_TYPES, editable_choice=True),
            Col("price_source", "出典", width=200),
            Col("note", "備考", width=150),
        ], lambda: FinishItem(self._next_code("X"), "", unit="m2"))
        self.fin_tab.changed.connect(self.mark_changed)
        self.open_tab = ObjectTable([
            Col("code", "記号", width=80),
            Col("name", "名称", width=200),
            Col("width", "内法幅(m)", "float", 90),
            Col("height", "内法高(m)", "float", 90),
            Col("at_floor", "床まで（幅木欠除）", "bool", 130),
        ], lambda: OpeningType("新規", "", 0.9, 2.0, True))
        self.open_tab.changed.connect(self.mark_changed)
        self.room_tab = RoomEditor()
        self.room_tab.changed.connect(self.mark_changed)
        self.est_tab = EstimateTab()

        tabs = QTabWidget()
        tabs.addTab(self.info_tab, "工事概要・設定")
        tabs.addTab(self.fin_tab, "仕上げ・単価マスタ")
        tabs.addTab(self.open_tab, "建具マスタ")
        tabs.addTab(self.room_tab, "室・仕上げ拾い")
        tabs.addTab(self.est_tab, "内訳書・拾い表")
        tabs.currentChanged.connect(self._tab_changed)
        self.tabs = tabs
        self.setCentralWidget(tabs)

        self.timer = QTimer(self, singleShot=True, interval=150)
        self.timer.timeout.connect(self.recalc)
        self._build_menu()
        self.set_project(Project(), None)

    # ---- menu ----
    def _build_menu(self):
        m = self.menuBar().addMenu("ファイル(&F)")

        def act(menu, text, fn, key=None):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(fn)
            menu.addAction(a)

        act(m, "新規", self.new, QKeySequence.New)
        act(m, "開く…", self.open, QKeySequence.Open)
        act(m, "上書き保存", self.save, QKeySequence.Save)
        act(m, "名前を付けて保存…", self.save_as, QKeySequence.SaveAs)
        m.addSeparator()
        act(m, "サンプル工事を開く", self.open_sample)
        m.addSeparator()
        act(m, "終了", self.close)

        x = self.menuBar().addMenu("Excel連携(&E)")
        act(x, "帳票出力（内訳書・拾い表・仕上表）…", self.export_excel)
        x.addSeparator()
        act(x, "入力テンプレート出力（マスタ・室）…", self.export_template)
        act(x, "入力テンプレートから取込…", self.import_excel)

        c = self.menuBar().addMenu("単価・外部連携(&P)")
        act(c, "単価CSV取込（コード／名称+摘要で照合）…", self.import_prices)
        act(c, "内訳書CSV出力（RIBC等への受け渡し用）…", self.export_csv)

        h = self.menuBar().addMenu("ヘルプ(&H)")
        act(h, "この アプリについて", lambda: QMessageBox.about(
            self, APP, f"{APP}  v{__version__}\n\n公共建築数量積算基準（仕上げ）に準拠した拾いと"
                       "公共建築工事内訳書標準書式による内訳書作成を行います。\n"
                       "基準値は［工事概要・設定］で変更できます。"))

    # ---- project ----
    def set_project(self, p: Project, path: Path | None) -> None:
        self.project = p
        self.path = path
        self.info_tab.set_project(p)
        self.fin_tab.set_objects(p.finishes)
        self.open_tab.set_objects(p.openings)
        self.room_tab.set_project(p)
        self.dirty = False
        self.recalc()
        self._title()

    def _title(self):
        name = self.path.name if self.path else "無題"
        self.setWindowTitle(f"{'* ' if self.dirty else ''}{name} - {APP}")

    def mark_changed(self):
        self.dirty = True
        self._title()
        self.timer.start()

    def _tab_changed(self, i):
        # マスタの編集内容を各タブへ反映
        if self.tabs.widget(i) is self.room_tab:
            self.room_tab._select_room(self.room_tab.room_list.currentRow())
        self.recalc()

    def recalc(self):
        self.estimate = build_estimate(self.project)
        self.room_tab.show_result(self.estimate.takeoff)
        self.est_tab.show(self.project, self.estimate)
        self.statusBar().showMessage(
            f"仕上げ直接工事費 {money_format(self.estimate.total)} 円　｜　室 {len(self.project.rooms)}　"
            f"仕上げ {len(self.project.finishes)}　警告 {len(self.estimate.warnings)}")

    def _next_code(self, prefix):
        codes = {f.code for f in self.project.finishes}
        i = 1
        while f"{prefix}-{i}" in codes:
            i += 1
        return f"{prefix}-{i}"

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP, "変更が保存されていません。保存しますか？",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new(self):
        if self._confirm_discard():
            self.set_project(Project(), None)

    def open_sample(self):
        if self._confirm_discard():
            self.set_project(sample_project(), None)
            self.dirty = True
            self._title()

    def open(self, path=None):
        if not self._confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "開く", "", EXT + ";;すべて (*)")
        if not path:
            return
        try:
            self.set_project(Project.load(path), Path(path))
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP, f"読み込めませんでした。\n{e}")

    def save(self) -> bool:
        if not self.path:
            return self.save_as()
        self.project.save(self.path)
        self.dirty = False
        self._title()
        return True

    def save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "名前を付けて保存", self._default_name(".skp.json"), EXT)
        if not path:
            return False
        if not path.endswith(".skp.json"):
            path += ".skp.json"
        self.path = Path(path)
        return self.save()

    def _default_name(self, ext):
        base = self.path.name.replace(".skp.json", "") if self.path else (self.project.info.name or "積算")
        return base + ext

    # ---- Excel / CSV ----
    def export_excel(self):
        path, _ = QFileDialog.getSaveFileName(self, "Excel 帳票出力", self._default_name("_内訳書.xlsx"), "Excel (*.xlsx)")
        if path:
            self.recalc()
            export_report(self.project, path, self.estimate)
            self.statusBar().showMessage(f"出力しました: {path}", 8000)

    def export_template(self):
        path, _ = QFileDialog.getSaveFileName(self, "入力テンプレート出力", self._default_name("_入力.xlsx"), "Excel (*.xlsx)")
        if path:
            export_template(self.project, path)
            self.statusBar().showMessage(f"出力しました: {path}", 8000)

    def import_excel(self):
        path, _ = QFileDialog.getOpenFileName(self, "入力テンプレートから取込", "", "Excel (*.xlsx)")
        if not path:
            return
        if QMessageBox.question(self, APP, "ファイルにあるシート（仕上げマスタ／建具マスタ／室）の内容で、"
                                "現在のデータを置き換えます。よろしいですか？") != QMessageBox.Yes:
            return
        try:
            msgs = import_workbook(path, self.project)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP, f"取り込めませんでした。\n{e}")
            return
        p = self.project
        self.set_project(p, self.path)
        self.mark_changed()
        QMessageBox.information(self, APP, "取り込みました。\n" + "\n".join(msgs))

    def import_prices(self):
        path, _ = QFileDialog.getOpenFileName(self, "単価CSV取込", "", "CSV (*.csv)")
        if not path:
            return
        msgs = import_price_csv(self.project, path)
        self.fin_tab.set_objects(self.project.finishes)
        self.mark_changed()
        QMessageBox.information(self, APP, "\n".join(msgs))

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "内訳書CSV出力", self._default_name("_内訳書.csv"), "CSV (*.csv)")
        if path:
            self.recalc()
            export_estimate_csv(self.project, self.estimate, path)
            self.statusBar().showMessage(f"出力しました: {path}", 8000)

    def closeEvent(self, e):
        if self._confirm_discard():
            e.accept()
        else:
            e.ignore()


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    app = QApplication(argv)
    app.setApplicationName(APP)
    if sys.platform == "win32":
        app.setFont(QFont("Yu Gothic UI", 9))
    w = MainWindow()
    if len(argv) > 1:
        w.open(argv[1])
    w.show()
    return app.exec()
