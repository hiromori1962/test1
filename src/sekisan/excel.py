"""Excel 連携。

- export_report: 仕上表・拾い表・集計表・内訳書・単価マスタ・建具表を出力
- export_template / import_workbook: 入力テンプレート（マスタ・室データ）の入出力
  ※ テンプレートは「仕上げマスタ」「建具マスタ」「室」「追加控除」シートで構成。
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .estimate import Estimate, build_estimate
from .model import ExtraLine, FinishItem, OpeningType, Project, Room, RoomOpening
from .rules import PARTS, estimate_qty_decimals, money_numfmt

THIN = Side(style="thin", color="808080")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEAD_FILL = PatternFill("solid", fgColor="DDE6F0")
SUB_FILL = PatternFill("solid", fgColor="F2F2F2")
FONT = "游ゴシック"


def _sheet(wb: Workbook, title: str, headers: list[str], widths: list[int], caption: str = ""):
    ws = wb.create_sheet(title)
    row = 1
    if caption:
        ws.cell(1, 1, caption).font = Font(name=FONT, bold=True, size=12)
        row = 3
    for i, (h, w) in enumerate(zip(headers, widths), 1):
        c = ws.cell(row, i, h)
        c.font = Font(name=FONT, bold=True)
        c.fill = HEAD_FILL
        c.border = BORDER
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row + 1, 1)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{row}:{row}"
    return ws, row + 1


def _put(ws, r, values, fmts=None, fill=None, bold=False):
    for i, v in enumerate(values, 1):
        c = ws.cell(r, i, v)
        c.border = BORDER
        c.font = Font(name=FONT, bold=bold)
        if fill:
            c.fill = fill
        if fmts and i - 1 < len(fmts) and fmts[i - 1]:
            c.number_format = fmts[i - 1]


def export_report(project: Project, path: str | Path, est: Estimate | None = None) -> None:
    est = est or build_estimate(project)
    fmap = project.finish_map()
    info = project.info
    wb = Workbook()
    wb.remove(wb.active)

    # 表紙
    ws = wb.create_sheet("表紙")
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 50
    ws["A1"] = "仕上げ数量・内訳書"
    ws["A1"].font = Font(name=FONT, bold=True, size=16)
    rows = [("工事名", info.name), ("発注者", info.client), ("工事場所", info.location),
            ("構造", info.structure), ("階数", info.floors), ("延べ面積(m2)", info.total_area),
            ("単価適用年月", info.price_date), ("作成者", info.author),
            ("仕上げ直接工事費(円)", est.total), ("備考", info.note)]
    for i, (k, v) in enumerate(rows, 3):
        ws.cell(i, 1, k).font = Font(name=FONT, bold=True)
        c = ws.cell(i, 2, v)
        c.font = Font(name=FONT)
        if isinstance(v, (int, float)) and k != "延べ面積(m2)":
            c.number_format = money_numfmt(v)

    # 内訳書
    ws, r = _sheet(wb, "内訳書", ["名称", "摘要", "数量", "単位", "単価", "金額", "備考"],
                   [30, 30, 10, 6, 12, 14, 20], f"内訳書　{info.name}")
    def qfmt(q):
        d = estimate_qty_decimals(q, project.settings)
        return "#,##0" + ("." + "0" * d if d else "")

    nf = ["", "", "#,##0.0", "", "#,##0", "#,##0", ""]
    for g in est.groups:
        _put(ws, r, [g.kamoku, "", None, "", None, None, ""], fill=SUB_FILL, bold=True)
        r += 1
        for row in g.rows:
            nf[2] = qfmt(row.qty)
            nf[4] = money_numfmt(row.unit_price)
            nf[5] = money_numfmt(row.amount)
            _put(ws, r, [row.name, row.spec, row.qty, row.unit, row.unit_price, row.amount, row.note], nf)
            r += 1
        _put(ws, r, ["　計", "", None, "", None, g.total, ""], ["", "", "", "", "", money_numfmt(g.total)], bold=True)
        r += 2
    _put(ws, r, ["直接工事費（仕上げ）合計", "", None, "", None, est.total, ""],
         ["", "", "", "", "", money_numfmt(est.total)], fill=HEAD_FILL, bold=True)

    # 科目別集計
    ws, r = _sheet(wb, "科目別", ["科目", "金額"], [24, 16], "科目別内訳")
    for g in est.groups:
        _put(ws, r, [g.kamoku, g.total], ["", money_numfmt(g.total)])
        r += 1
    _put(ws, r, ["合計", est.total], ["", money_numfmt(est.total)], fill=HEAD_FILL, bold=True)

    # 拾い表
    ws, r = _sheet(wb, "拾い表", ["階", "室名", "部位", "コード", "名称", "計算式", "1室数量", "室数", "数量", "単位"],
                   [6, 16, 8, 8, 26, 60, 10, 6, 10, 6], "仕上げ拾い表（室別）")
    for ln in est.takeoff.lines:
        f = fmap.get(ln.finish_code)
        _put(ws, r, [ln.floor, ln.room, ln.part, ln.finish_code, f.name if f else "", ln.formula,
                     ln.qty_each, ln.count, ln.qty, ln.unit],
             ["", "", "", "", "", "", "#,##0.00", "0", "#,##0.00", ""])
        r += 1

    # 数量集計表
    ws, r = _sheet(wb, "数量集計", ["科目", "コード", "名称", "摘要", "数量", "単位"],
                   [14, 8, 28, 28, 12, 6], "仕上げ数量集計表")
    for g in est.groups:
        for row in g.rows:
            _put(ws, r, [g.kamoku, row.code, row.name, row.spec, row.qty, row.unit], [""] * 4 + [qfmt(row.qty), ""])
            r += 1

    # 仕上表
    ws, r = _sheet(wb, "仕上表", ["階", "室名", "室数", "面積", "周長", "天井高"] + PARTS,
                   [6, 16, 6, 9, 9, 8] + [26] * len(PARTS), "内部仕上表")
    for i, room in enumerate(project.rooms):
        g = est.takeoff.geoms.get(i)
        names = []
        for p in PARTS:
            names.append(" / ".join(f"{c} {fmap[c].name}" if c in fmap else c for c in room.finishes.get(p, [])))
        _put(ws, r, [room.floor, room.name, room.count, g.area if g else None, g.perimeter if g else None,
                     room.ceiling_height] + names, ["", "", "0", "0.00", "0.00", "0.00"])
        for c in range(7, 7 + len(PARTS)):
            ws.cell(r, c).alignment = Alignment(wrap_text=True, vertical="top")
        r += 1

    _write_masters(wb, project)
    if est.warnings:
        ws, r = _sheet(wb, "警告", ["内容"], [100])
        for w in est.warnings:
            _put(ws, r, [w])
            r += 1
    wb.save(path)


# ---------- テンプレート（入力用） ----------
FIN_HEAD = ["コード", "名称", "摘要", "単位", "科目", "層", "単価", "単価種別", "出典", "備考"]
OPN_HEAD = ["コード", "名称", "幅", "高さ", "床まで(1/0)"]
ROOM_HEAD = ["階", "室名", "形状(rect/poly/direct)", "幅", "奥行", "座標", "面積", "周長", "天井高", "幅木高",
             "室数"] + PARTS + ["建具(例 AD-1*2,AW-1)", "備考"]
EXTRA_HEAD = ["階", "室名", "仕上コード", "計算式", "控除(1/0)", "摘要"]


def _write_masters(wb: Workbook, project: Project, include_rooms: bool = False) -> None:
    ws, r = _sheet(wb, "仕上げマスタ", FIN_HEAD, [8, 28, 26, 6, 12, 8, 10, 10, 24, 16])
    for f in project.finishes:
        _put(ws, r, [f.code, f.name, f.spec, f.unit, f.kamoku, f.layer, f.unit_price, f.price_type,
                     f.price_source, f.note], [""] * 6 + ["#,##0"])
        r += 1
    ws, r = _sheet(wb, "建具マスタ", OPN_HEAD, [8, 20, 8, 8, 10])
    for o in project.openings:
        _put(ws, r, [o.code, o.name, o.width, o.height, 1 if o.at_floor else 0])
        r += 1
    if not include_rooms:
        return
    ws, r = _sheet(wb, "室", ROOM_HEAD, [6, 16, 10, 7, 7, 30, 8, 8, 7, 7, 5] + [12] * len(PARTS) + [22, 16])
    for room in project.rooms:
        ops = ",".join(f"{o.code}*{o.count}" if o.count != 1 else o.code for o in room.openings)
        _put(ws, r, [room.floor, room.name, room.shape, room.width, room.depth, room.polygon, room.area,
                     room.perimeter, room.ceiling_height, room.baseboard_height, room.count]
             + [",".join(room.finishes.get(p, [])) for p in PARTS] + [ops, room.note])
        r += 1
    ws, r = _sheet(wb, "追加控除", EXTRA_HEAD, [6, 16, 10, 40, 10, 24])
    for room in project.rooms:
        for e in room.extras:
            _put(ws, r, [room.floor, room.name, e.finish_code, e.expr, 1 if e.deduct else 0, e.note])
            r += 1


def export_template(project: Project, path: str | Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    _write_masters(wb, project, include_rooms=True)
    wb.save(path)


def _rows(ws):
    header_row = None
    for row in ws.iter_rows(min_row=1, max_row=5, values_only=True):
        header_row = (header_row or 0) + 1
        if row and row[0] in ("コード", "階"):
            break
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if row and any(v not in (None, "") for v in row):
            yield [("" if v is None else v) for v in row]


def _num(v, default=0.0):
    if v in ("", None):
        return default
    return float(v)


def _codes(v) -> list[str]:
    return [c.strip() for c in str(v or "").replace("、", ",").split(",") if c.strip()]


def import_workbook(path: str | Path, project: Project) -> list[str]:
    """テンプレート形式の Excel を読み込み、存在するシートの内容で置き換える。"""
    wb = load_workbook(path, data_only=True)
    msgs = []
    if "仕上げマスタ" in wb.sheetnames:
        items = []
        for v in _rows(wb["仕上げマスタ"]):
            v += [""] * (10 - len(v))
            items.append(FinishItem(str(v[0]), str(v[1]), str(v[2]), str(v[3] or "m2"), str(v[4] or "内外装"),
                                    str(v[5] or "主仕上"), _num(v[6]), str(v[7]), str(v[8]), str(v[9])))
        project.finishes = items
        msgs.append(f"仕上げマスタ {len(items)} 件")
    if "建具マスタ" in wb.sheetnames:
        items = []
        for v in _rows(wb["建具マスタ"]):
            v += [""] * (5 - len(v))
            items.append(OpeningType(str(v[0]), str(v[1]), _num(v[2]), _num(v[3]), str(v[4]) not in ("0", "0.0")))
        project.openings = items
        msgs.append(f"建具マスタ {len(items)} 件")
    if "室" in wb.sheetnames:
        rooms = []
        n = len(ROOM_HEAD)
        for v in _rows(wb["室"]):
            v += [""] * (n - len(v))
            ops = []
            for tok in _codes(v[11 + len(PARTS)]):
                code, _, cnt = tok.replace("×", "*").partition("*")
                ops.append(RoomOpening(code.strip(), int(_num(cnt, 1))))
            rooms.append(Room(
                floor=str(v[0]), name=str(v[1]), shape=str(v[2] or "rect"), width=_num(v[3]), depth=_num(v[4]),
                polygon=str(v[5]), area=_num(v[6]), perimeter=_num(v[7]), ceiling_height=_num(v[8], 2.5),
                baseboard_height=_num(v[9], 0.1), count=int(_num(v[10], 1)),
                finishes={p: _codes(v[11 + i]) for i, p in enumerate(PARTS)},
                openings=ops, note=str(v[12 + len(PARTS)]),
            ))
        if "追加控除" in wb.sheetnames:
            idx = {(r.floor, r.name): r for r in rooms}
            for v in _rows(wb["追加控除"]):
                v += [""] * (6 - len(v))
                room = idx.get((str(v[0]), str(v[1])))
                if room is None:
                    msgs.append(f"追加控除: 室 {v[0]} {v[1]} が見つかりません")
                    continue
                room.extras.append(ExtraLine(str(v[2]), str(v[3]), str(v[4]) in ("1", "1.0"), str(v[5])))
        project.rooms = rooms
        msgs.append(f"室 {len(rooms)} 件")
    return msgs
