import pytest

from sekisan.estimate import build_estimate
from sekisan.expr import ExprError, evaluate
from sekisan.model import ExtraLine, FinishItem, OpeningType, Project, Room, RoomOpening
from sekisan.rules import LAYER_BASE, amount, rnd
from sekisan.sample import sample_project
from sekisan.takeoff import takeoff


def _proj(**room_kw):
    p = Project()
    p.finishes = [
        FinishItem("F", "床", unit="m2", unit_price=1000),
        FinishItem("B", "幅木", unit="m", unit_price=500),
        FinishItem("PB", "PB", unit="m2", layer=LAYER_BASE, unit_price=2000),
        FinishItem("EP", "EP", unit="m2", kamoku="塗装", unit_price=1000),
        FinishItem("C", "天井", unit="m2"),
        FinishItem("M", "廻縁", unit="m"),
    ]
    p.openings = [
        OpeningType("D", width=0.9, height=2.0, at_floor=True),
        OpeningType("W", width=1.8, height=1.5, at_floor=False),
        OpeningType("S", width=0.6, height=0.6, at_floor=False),  # 0.36m2 → 欠除しない
    ]
    kw = dict(name="室", width=5.0, depth=4.0, ceiling_height=2.5, baseboard_height=0.1,
              finishes={"床": ["F"], "幅木": ["B"], "壁": ["PB", "EP"], "天井": ["C"], "廻り縁": ["M"]},
              openings=[RoomOpening("D", 1), RoomOpening("W", 2), RoomOpening("S", 1)])
    kw.update(room_kw)
    p.rooms = [Room(**kw)]
    return p


def q(res, part, code):
    return sum(l.qty for l in res.lines if l.part == part and l.finish_code == code)


def test_rounding_half_up():
    assert rnd(2.345) == 2.35
    assert rnd(2.344) == 2.34
    assert rnd(0.125, 2) == 0.13
    assert amount(12.3, 1001) == 12312.3          # 基本: 端数処理しない
    assert amount(12.3, 1001, "floor") == 12312
    assert amount(12.5, 1001, "round") == 12513
    assert amount(47.5, 4205) == 199737.5


def test_expr():
    assert evaluate("(0.15×2)×2.7×2") == pytest.approx(1.62)
    assert evaluate("１．５＊２") == 3.0
    with pytest.raises(ExprError):
        evaluate("__import__('os')")


def test_rect_room():
    r = takeoff(_proj())
    assert r.warnings == []
    assert q(r, "床", "F") == 20.0
    assert q(r, "天井", "C") == 20.0
    assert q(r, "廻り縁", "M") == 18.0
    # 幅木: 周長18 - ドア幅0.9
    assert q(r, "幅木", "B") == 17.1
    # 壁 下地: 18*2.5=45 - D 1.8 - W 2.7*2 (S は 0.5m2 以下で欠除しない)
    assert q(r, "壁", "PB") == pytest.approx(45 - 1.8 - 5.4)
    # 壁 主仕上: さらに幅木 17.1*0.1=1.71 を控除
    assert q(r, "壁", "EP") == pytest.approx(45 - 1.8 - 5.4 - 1.71)


def test_baseboard_band_threshold():
    r = takeoff(_proj(baseboard_height=0.05))
    assert q(r, "壁", "EP") == pytest.approx(45 - 1.8 - 5.4)


def test_polygon_and_count():
    r = takeoff(_proj(shape="poly", polygon="0,0; 6,0; 6,2; 2,2; 2,5; 0,5", count=3, openings=[]))
    # L字: 6*2 + 2*3 = 18m2, 周長 22m
    assert q(r, "床", "F") == 54.0
    assert q(r, "廻り縁", "M") == 66.0


def test_extras_and_deduct():
    p = _proj(openings=[], extras=[ExtraLine("EP", "0.3*2.5*2"), ExtraLine("EP", "1*1", deduct=True)])
    r = takeoff(p)
    assert q(r, "追加", "EP") == 1.5
    assert q(r, "控除", "EP") == -1.0


def test_missing_codes_warn():
    p = _proj(openings=[RoomOpening("ZZ", 1)])
    p.rooms[0].finishes["床"].append("NONE")
    r = takeoff(p)
    assert any("ZZ" in w for w in r.warnings)
    assert any("NONE" in w for w in r.warnings)


def test_estimate_sample():
    est = build_estimate(sample_project())
    assert est.groups
    kamoku = [g.kamoku for g in est.groups]
    # 標準書式の科目順
    assert kamoku == sorted(kamoku, key=lambda k: ["タイル", "金属", "左官", "塗装", "内外装"].index(k))
    for g in est.groups:
        for row in g.rows:
            assert row.amount == amount(row.qty, row.unit_price)
    assert est.total == sum(g.total for g in est.groups)
    assert not [w for w in est.warnings if "マスタにありません" in w]


def test_save_load_roundtrip(tmp_path):
    p = sample_project()
    path = tmp_path / "a.skp.json"
    p.save(path)
    p2 = Project.load(path)
    assert p2 == p
    assert build_estimate(p2).total == build_estimate(p).total


def test_estimate_qty_digits():
    from sekisan.rules import Settings, qty_format, round_estimate_qty
    s = Settings()
    assert round_estimate_qty(8.64, s) == 8.6
    assert round_estimate_qty(99.94, s) == 99.9
    assert round_estimate_qty(99.95, s) == 100
    assert round_estimate_qty(155.52, s) == 156
    assert round_estimate_qty(302.49, s) == 302
    assert qty_format(round_estimate_qty(155.52, s), s) == "156"
    assert qty_format(round_estimate_qty(47.52, s), s) == "47.5"
    assert qty_format(1234.0, s) == "1,234"
    s.estimate_integer_from = 0
    assert round_estimate_qty(155.52, s) == 155.5


def test_estimate_uses_integer_over_100():
    est = build_estimate(sample_project())
    rows = {r.code: r for g in est.groups for r in g.rows}
    assert rows["F-2"].qty == 156       # 155.52 → 156
    assert rows["F-1"].qty == 47.5
    assert rows["F-2"].amount == 156 * 5600


def test_amount_no_rounding_and_exact_totals():
    from sekisan.rules import dsum, money_format, money_numfmt
    p = sample_project()
    p.finish_map()["F-1"].unit_price = 4205      # 47.5 × 4205 = 199,737.5
    p.finish_map()["B-1"].unit_price = 850.3     # 82.8 × 850.3 = 70,404.84
    est = build_estimate(p)
    rows = {r.code: r for g in est.groups for r in g.rows}
    assert rows["F-1"].amount == 199737.5
    assert rows["B-1"].amount == 70404.84
    assert est.total == dsum(r.amount for g in est.groups for r in g.rows)
    assert money_format(199737.5) == "199,737.5"
    assert money_format(70404.84) == "70,404.84"
    assert money_format(84280.0) == "84,280"
    assert money_numfmt(84280.0) == "#,##0" and money_numfmt(0.5) == "#,##0.0"
