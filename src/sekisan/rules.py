"""公共建築数量積算基準（仕上げ）にもとづく計測・計算ルール。

数値は Settings で変更可能にしてある。既定値は基準の一般的な取扱いだが、
採用する基準の版（改定年度）に合わせて必ず確認すること。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

# 公共建築工事内訳書標準書式（建築・新営）の直接工事費 科目順
KAMOKU_ORDER = [
    "直接仮設", "土工", "地業", "鉄筋", "コンクリート", "型枠", "鉄骨",
    "既製コンクリート", "防水", "石", "タイル", "木工", "屋根及びとい", "金属",
    "左官", "建具", "カーテンウォール", "塗装", "内外装", "ユニット及びその他",
    "排水", "舗装", "植栽",
]

# 室の部位（仕上表の列）
PARTS = ["床", "幅木", "壁", "天井", "廻り縁"]

# 仕上げ層: 主仕上げ / 下地
LAYER_FINISH = "主仕上"
LAYER_BASE = "下地"
LAYERS = [LAYER_FINISH, LAYER_BASE]


@dataclass
class Settings:
    # 計測・計算は m 単位、小数点以下第2位（第3位四捨五入）
    calc_decimals: int = 2
    # 内訳書記載数量の小数桁（基本は小数点以下第1位）
    estimate_decimals: int = 1
    # 数量がこの値以上は整数とする（0 で無効）
    estimate_integer_from: float = 100
    # 1か所当たり内法面積がこの値以下の開口部は主仕上げを欠除しない (m2)
    opening_min_deduct_area: float = 0.5
    # 幅木・回り縁等による仕上げの欠除が幅この値以下ならないものとする (m)
    band_min_deduct_width: float = 0.05
    # 金額の端数処理: "floor"(切捨て) / "round"(四捨五入)
    amount_rounding: str = "floor"


def rnd(x: float, decimals: int = 2) -> float:
    """四捨五入（銀行丸めでなく、基準どおりの四捨五入）。"""
    q = Decimal(1).scaleb(-decimals)
    return float(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))


def estimate_qty_decimals(qty: float, s: "Settings") -> int:
    """内訳書数量の桁数: 基本は小数点以下第1位、100 以上は整数。"""
    if s.estimate_integer_from and abs(qty) >= s.estimate_integer_from:
        return 0
    return s.estimate_decimals


def round_estimate_qty(qty: float, s: "Settings") -> float:
    q = rnd(qty, estimate_qty_decimals(qty, s))
    # 丸めで 99.95→100.0 のように閾値に達した場合も整数表記に揃える
    return rnd(q, estimate_qty_decimals(q, s))


def qty_format(qty: float, s: "Settings") -> str:
    return f"{qty:,.{estimate_qty_decimals(qty, s)}f}"


def amount(qty: float, price: float, mode: str = "floor") -> int:
    v = Decimal(str(qty)) * Decimal(str(price))
    return int(v.quantize(Decimal(1), rounding=ROUND_DOWN if mode == "floor" else ROUND_HALF_UP))


def kamoku_index(k: str) -> int:
    try:
        return KAMOKU_ORDER.index(k)
    except ValueError:
        return len(KAMOKU_ORDER)
