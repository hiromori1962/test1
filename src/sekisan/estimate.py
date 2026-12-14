"""拾い数量を集計して内訳書（科目別内訳 → 細目）を作成する。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .model import Project
from .rules import amount, dsum, kamoku_index, rnd, round_estimate_qty
from .takeoff import TakeoffResult, takeoff


@dataclass
class EstimateRow:
    code: str
    name: str
    spec: str
    qty: float
    unit: str
    unit_price: float
    amount: float
    note: str = ""


@dataclass
class KamokuGroup:
    kamoku: str
    rows: list[EstimateRow] = field(default_factory=list)

    @property
    def total(self) -> float:
        return dsum(r.amount for r in self.rows)


@dataclass
class Estimate:
    groups: list[KamokuGroup]
    takeoff: TakeoffResult

    @property
    def total(self) -> float:
        return dsum(g.total for g in self.groups)

    @property
    def warnings(self) -> list[str]:
        return self.takeoff.warnings


def summarize(result: TakeoffResult, project: Project) -> dict[str, float]:
    sums: dict[str, float] = defaultdict(float)
    for ln in result.lines:
        sums[ln.finish_code] += ln.qty
    d = project.settings.calc_decimals
    return {k: rnd(v, d) for k, v in sums.items()}


def build_estimate(project: Project) -> Estimate:
    s = project.settings
    result = takeoff(project)
    sums = summarize(result, project)
    order = {f.code: i for i, f in enumerate(project.finishes)}
    groups: dict[str, KamokuGroup] = {}
    for f in sorted(project.finishes, key=lambda f: (kamoku_index(f.kamoku), order[f.code])):
        if f.code not in sums:
            continue
        q = round_estimate_qty(sums[f.code], s)
        if f.unit_price <= 0:
            result.warnings.append(f"{f.code} {f.name}: 単価が未設定です")
        g = groups.setdefault(f.kamoku, KamokuGroup(f.kamoku))
        g.rows.append(EstimateRow(
            f.code, f.name, f.spec, q, f.unit, f.unit_price,
            amount(q, f.unit_price, s.amount_rounding), f.note,
        ))
    return Estimate(list(groups.values()), result)
