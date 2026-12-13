"""データモデル。プロジェクトは JSON（*.skp.json）で保存する。"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .rules import LAYER_FINISH, PARTS, Settings


@dataclass
class ProjectInfo:
    name: str = ""          # 工事名
    client: str = ""        # 発注者
    location: str = ""      # 工事場所
    structure: str = "RC"   # RC / S / W / SRC
    floors: str = ""        # 階数
    total_area: float = 0.0  # 延べ面積
    price_date: str = ""    # 単価適用年月
    author: str = ""        # 作成者
    note: str = ""


@dataclass
class FinishItem:
    """仕上げ細目＝単価マスタ。内訳書の1細目に対応する。"""
    code: str
    name: str               # 名称 例) せっこうボード張り
    spec: str = ""          # 摘要 例) t12.5 GL工法
    unit: str = "m2"
    kamoku: str = "内外装"   # 科目
    layer: str = LAYER_FINISH  # 主仕上 / 下地
    unit_price: float = 0.0
    price_type: str = ""    # 市場単価 / 物価資料 / 見積 / 複合単価 / RIBC
    price_source: str = ""  # 出典（資料名・号・頁 等）
    note: str = ""


@dataclass
class OpeningType:
    """建具（開口部）。寸法は内法。"""
    code: str               # AD-1 等
    name: str = ""
    width: float = 0.0
    height: float = 0.0
    at_floor: bool = True   # 床面から立ち上がる（ドア等）→幅木を欠除


@dataclass
class RoomOpening:
    code: str
    count: int = 1


@dataclass
class ExtraLine:
    """追加・控除の手拾い行（柱型・梁型、外部仕上げなど）。"""
    finish_code: str
    expr: str               # 例) 0.6*2.7*4
    deduct: bool = False
    note: str = ""


@dataclass
class Room:
    floor: str = "1F"
    name: str = ""
    shape: str = "rect"     # rect / poly / direct
    width: float = 0.0
    depth: float = 0.0
    polygon: str = ""       # "x,y; x,y; ..." (m, 躯体面)
    area: float = 0.0       # shape=direct 時
    perimeter: float = 0.0  # shape=direct 時
    ceiling_height: float = 2.5
    baseboard_height: float = 0.1
    count: int = 1          # 同一形状の室数
    finishes: dict[str, list[str]] = field(default_factory=lambda: {p: [] for p in PARTS})
    openings: list[RoomOpening] = field(default_factory=list)
    extras: list[ExtraLine] = field(default_factory=list)
    note: str = ""

    @property
    def label(self) -> str:
        return f"{self.floor} {self.name}"


@dataclass
class Project:
    info: ProjectInfo = field(default_factory=ProjectInfo)
    settings: Settings = field(default_factory=Settings)
    finishes: list[FinishItem] = field(default_factory=list)
    openings: list[OpeningType] = field(default_factory=list)
    rooms: list[Room] = field(default_factory=list)

    def finish_map(self) -> dict[str, FinishItem]:
        return {f.code: f for f in self.finishes}

    def opening_map(self) -> dict[str, OpeningType]:
        return {o.code: o for o in self.openings}

    # ---- 保存・読込 ----
    def to_dict(self) -> dict:
        return {"format": "sekisan-project", "version": 1, **asdict(self)}

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        def mk(c, data):
            names = {f.name for f in fields(c)}
            return c(**{k: v for k, v in (data or {}).items() if k in names})

        rooms = []
        for r in d.get("rooms", []):
            room = mk(Room, {k: v for k, v in r.items() if k not in ("openings", "extras")})
            fin = {p: list(room.finishes.get(p, [])) for p in PARTS}
            room.finishes = fin
            room.openings = [mk(RoomOpening, o) for o in r.get("openings", [])]
            room.extras = [mk(ExtraLine, e) for e in r.get("extras", [])]
            rooms.append(room)
        return cls(
            info=mk(ProjectInfo, d.get("info")),
            settings=mk(Settings, d.get("settings")),
            finishes=[mk(FinishItem, x) for x in d.get("finishes", [])],
            openings=[mk(OpeningType, x) for x in d.get("openings", [])],
            rooms=rooms,
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
