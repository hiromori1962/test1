"""仕上げ拾い（室別の部位数量の算出）。

公共建築数量積算基準 仕上げ編の考え方:
- 寸法は躯体又は準躯体表面の設計寸法による。
- 主仕上げは面積から建具類等開口部の内法面積を差し引く。ただし
  1か所当たり内法面積 0.5m2 以下の開口部による欠除はないものとする。
- 幅木・回り縁等による欠除は幅 0.05m 以下ならないものとする。
- 計算は m 単位、小数点以下第2位（第3位四捨五入）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .expr import ExprError, evaluate
from .model import Project, Room
from .rules import LAYER_FINISH, Settings, rnd

PART_UNIT = {"床": "m2", "壁": "m2", "天井": "m2", "幅木": "m", "廻り縁": "m"}


@dataclass
class QtyLine:
    floor: str
    room: str
    part: str            # 部位 or "追加"/"控除"
    finish_code: str
    formula: str         # 計算根拠
    qty_each: float      # 1室当たり
    count: int
    qty: float           # 合計（符号付き）
    unit: str
    room_index: int = -1


@dataclass
class RoomGeom:
    area: float
    perimeter: float
    floor_opening_width: float  # 幅木を欠除する開口幅合計
    opening_area: float         # 欠除対象の開口面積合計
    opening_formula: str
    skipped_openings: list[str] = field(default_factory=list)


@dataclass
class TakeoffResult:
    lines: list[QtyLine]
    warnings: list[str]
    geoms: dict[int, RoomGeom]


def parse_polygon(text: str) -> list[tuple[float, float]]:
    pts = []
    for chunk in (text or "").replace("；", ";").split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        x, y = chunk.replace("，", ",").split(",")
        pts.append((float(x), float(y)))
    if len(pts) < 3:
        raise ValueError("座標は3点以上必要です")
    return pts


def room_area_perimeter(room: Room, s: Settings) -> tuple[float, float, str, str]:
    d = s.calc_decimals
    if room.shape == "rect":
        a = rnd(room.width * room.depth, d)
        p = rnd((room.width + room.depth) * 2, d)
        return a, p, f"{room.width:.2f}×{room.depth:.2f}", f"({room.width:.2f}+{room.depth:.2f})×2"
    if room.shape == "poly":
        pts = parse_polygon(room.polygon)
        n = len(pts)
        s2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
        a = rnd(abs(s2) / 2, d)
        p = rnd(sum(math.dist(pts[i], pts[(i + 1) % n]) for i in range(n)), d)
        return a, p, f"{a:.2f}(多角形{n}点)", f"{p:.2f}(多角形{n}辺)"
    a, p = rnd(room.area, d), rnd(room.perimeter, d)
    return a, p, f"{a:.2f}(面積入力)", f"{p:.2f}(周長入力)"


def compute_room_geom(room: Room, project: Project, warnings: list[str]) -> RoomGeom:
    s = project.settings
    d = s.calc_decimals
    area, perim, _, _ = room_area_perimeter(room, s)
    omap = project.opening_map()
    fw = 0.0
    oa = 0.0
    parts = []
    skipped = []
    for ro in room.openings:
        o = omap.get(ro.code)
        if o is None:
            warnings.append(f"{room.label}: 建具 {ro.code} がマスタにありません")
            continue
        h = min(o.height, room.ceiling_height) if room.ceiling_height > 0 else o.height
        each = rnd(o.width * h, d)
        if o.at_floor:
            fw += o.width * ro.count
        if each <= s.opening_min_deduct_area:
            skipped.append(f"{o.code}({each:.2f}m2≦{s.opening_min_deduct_area})")
            continue
        oa += each * ro.count
        parts.append(f"{o.code} {o.width:.2f}×{h:.2f}×{ro.count}")
    return RoomGeom(area, perim, rnd(fw, d), rnd(oa, d), " + ".join(parts), skipped)


def takeoff(project: Project) -> TakeoffResult:
    s = project.settings
    d = s.calc_decimals
    fmap = project.finish_map()
    lines: list[QtyLine] = []
    warnings: list[str] = []
    geoms: dict[int, RoomGeom] = {}

    for idx, room in enumerate(project.rooms):
        try:
            g = compute_room_geom(room, project, warnings)
            _, _, af, pf = room_area_perimeter(room, s)
        except (ValueError, TypeError) as e:
            warnings.append(f"{room.label}: 形状が不正です ({e})")
            continue
        geoms[idx] = g
        n = max(int(room.count or 1), 1)
        ch = room.ceiling_height
        has_baseboard = bool(room.finishes.get("幅木"))
        bb_len = rnd(max(g.perimeter - g.floor_opening_width, 0), d)

        def add(part, code, formula, q, unit):
            q = rnd(q, d)
            lines.append(QtyLine(room.floor, room.name, part, code, formula, q, n, rnd(q * n, d), unit, idx))

        for part, codes in room.finishes.items():
            for code in codes:
                fi = fmap.get(code)
                if fi is None:
                    warnings.append(f"{room.label}: 仕上コード {code} がマスタにありません")
                    continue
                unit = PART_UNIT[part]
                if fi.unit != unit:
                    warnings.append(f"{room.label}: {code} の単位 {fi.unit} が部位 {part}({unit}) と異なります")
                if part in ("床", "天井"):
                    add(part, code, af, g.area, unit)
                elif part == "廻り縁":
                    add(part, code, pf, g.perimeter, unit)
                elif part == "幅木":
                    f = pf + (f" − 開口幅{g.floor_opening_width:.2f}" if g.floor_opening_width else "")
                    add(part, code, f, bb_len, unit)
                elif part == "壁":
                    gross = rnd(g.perimeter * ch, d)
                    q = gross - g.opening_area
                    f = f"{pf}×{ch:.2f}"
                    if g.opening_area:
                        f += f" − 開口[{g.opening_formula}]"
                    if (fi.layer == LAYER_FINISH and has_baseboard
                            and room.baseboard_height > s.band_min_deduct_width):
                        bb = rnd(bb_len * room.baseboard_height, d)
                        q -= bb
                        f += f" − 幅木{bb_len:.2f}×{room.baseboard_height:.2f}"
                    add(part, code, f, max(q, 0), unit)

        for ex in room.extras:
            fi = fmap.get(ex.finish_code)
            if fi is None:
                warnings.append(f"{room.label}: 追加行の仕上コード {ex.finish_code} がマスタにありません")
                continue
            try:
                v = evaluate(ex.expr)
            except ExprError as e:
                warnings.append(f"{room.label}: {e}")
                continue
            sign = -1 if ex.deduct else 1
            label = "控除" if ex.deduct else "追加"
            f = ex.expr + (f"（{ex.note}）" if ex.note else "")
            add(label, ex.finish_code, f, sign * v, fi.unit)

    return TakeoffResult(lines, warnings, geoms)
