"""動作確認用のサンプル工事（単価は仮の値。実務では必ず差し替えること）。"""
from __future__ import annotations

from .model import ExtraLine, FinishItem, OpeningType, Project, ProjectInfo, Room, RoomOpening
from .rules import LAYER_BASE, LAYER_FINISH

_SRC = "仮単価（要差替）"


def _f(code, name, spec, unit, kamoku, price, layer=LAYER_FINISH):
    return FinishItem(code, name, spec, unit, kamoku, layer, price, "サンプル", _SRC)


def _room(floor, name, w, d, ch, fin, ops=(), extras=(), count=1, bb=0.06, **kw):
    finishes = {"床": [], "幅木": [], "壁": [], "天井": [], "廻り縁": []}
    finishes.update(fin)
    return Room(floor=floor, name=name, width=w, depth=d, ceiling_height=ch, count=count,
                baseboard_height=bb, finishes=finishes,
                openings=[RoomOpening(c, n) for c, n in ops], extras=list(extras), **kw)


def sample_project() -> Project:
    p = Project(info=ProjectInfo(
        name="（サンプル）○○庁舎新築工事", client="○○市", location="○○市○○町",
        structure="RC", floors="地上2階", total_area=432.0, price_date="2026年12月",
    ))
    p.finishes = [
        _f("F-1", "ビニル床シート張り", "t2.0 熱溶接工法", "m2", "内外装", 4200),
        _f("F-2", "タイルカーペット張り", "500角 t6.5", "m2", "内外装", 5600),
        _f("F-3", "磁器質床タイル張り", "300角 圧着張り", "m2", "タイル", 9800),
        _f("F-4", "床コンクリート直均し仕上げ", "金ごて", "m2", "左官", 900),
        _f("B-1", "ビニル幅木", "H60", "m", "内外装", 850),
        _f("B-2", "ステンレス幅木", "H100 SUS304", "m", "金属", 6500),
        _f("W-1", "せっこうボード張り", "t12.5 GL工法", "m2", "内外装", 2300, LAYER_BASE),
        _f("W-2", "合成樹脂エマルションペイント塗り", "EP-G 2回", "m2", "塗装", 1300),
        _f("W-3", "陶磁器質タイル張り", "内壁 100角 改良積上げ張り", "m2", "タイル", 11000),
        _f("C-1", "せっこうボード張り", "t9.5 天井下地", "m2", "内外装", 1900, LAYER_BASE),
        _f("C-2", "ロックウール化粧吸音板張り", "t12", "m2", "内外装", 2900),
        _f("C-3", "けい酸カルシウム板張り", "t6", "m2", "内外装", 3100, LAYER_BASE),
        _f("C-4", "合成樹脂エマルションペイント塗り", "EP-G 天井", "m2", "塗装", 1400),
        _f("M-1", "塩化ビニル樹脂製廻り縁", "", "m", "内外装", 700),
        _f("X-1", "外装薄塗材E（可とう形）", "外壁 吹付け", "m2", "左官", 2600),
    ]
    p.openings = [
        OpeningType("AD-1", "アルミ框戸", 1.80, 2.10, True),
        OpeningType("SD-1", "鋼製片開き戸", 0.90, 2.10, True),
        OpeningType("WD-1", "木製片開き戸", 0.80, 2.00, True),
        OpeningType("AW-1", "アルミ引違い窓", 1.80, 1.50, False),
        OpeningType("AW-2", "アルミ滑り出し窓", 0.60, 0.60, False),
    ]
    std_office = {"床": ["F-2"], "幅木": ["B-1"], "壁": ["W-1", "W-2"], "天井": ["C-1", "C-2"]}
    p.rooms = [
        _room("1F", "事務室", 10.8, 7.2, 2.7, std_office, [("SD-1", 2), ("AW-1", 4)],
              [ExtraLine("W-1", "(0.15*2)*2.7*2", False, "独立柱型"),
               ExtraLine("W-2", "(0.15*2)*2.7*2", False, "独立柱型")]),
        _room("1F", "便所", 3.6, 2.4, 2.4,
              {"床": ["F-3"], "幅木": [], "壁": ["W-3"], "天井": ["C-3", "C-4"], "廻り縁": ["M-1"]},
              [("WD-1", 1), ("AW-2", 1)]),
        Room(floor="1F", name="廊下・ホール", shape="poly",
             polygon="0,0; 14.4,0; 14.4,2.4; 3.6,2.4; 3.6,6.0; 0,6.0",
             ceiling_height=2.6, baseboard_height=0.1,
             finishes={"床": ["F-1"], "幅木": ["B-2"], "壁": ["W-1", "W-2"], "天井": ["C-1", "C-2"], "廻り縁": []},
             openings=[RoomOpening("AD-1", 1), RoomOpening("SD-1", 2), RoomOpening("WD-1", 1)]),
        _room("2F", "会議室", 7.2, 5.4, 2.7, std_office, [("SD-1", 1), ("AW-1", 2)], count=2),
        _room("R", "機械室", 5.4, 3.6, 3.0, {"床": ["F-4"], "壁": ["W-2"], "天井": []}, [("SD-1", 1)]),
        Room(floor="外部", name="外壁", shape="direct", ceiling_height=0,
             extras=[ExtraLine("X-1", "(18.0+12.0)*2*7.8", False, "外周×高さ"),
                     ExtraLine("X-1", "1.8*1.5*8", True, "AW-1 ×8"),
                     ExtraLine("X-1", "1.8*2.1*1", True, "AD-1 ×1")]),
    ]
    return p
