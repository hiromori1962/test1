"""拾い計算式の安全な評価（四則演算と括弧のみ）。"""
from __future__ import annotations

import ast
import operator

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
}
_TRANS = str.maketrans({
    "×": "*", "＊": "*", "÷": "/", "／": "/", "＋": "+", "－": "-", "−": "-",
    "（": "(", "）": ")", "．": ".", "　": " ",
    **{chr(0xFF10 + i): str(i) for i in range(10)},
})


class ExprError(ValueError):
    pass


def normalize(text: str) -> str:
    return (text or "").translate(_TRANS).strip().lstrip("=")


def evaluate(text: str) -> float:
    src = normalize(text)
    if not src:
        return 0.0
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as e:
        raise ExprError(f"計算式が不正です: {text}") from e

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            r = ev(n.right)
            if isinstance(n.op, ast.Div) and r == 0:
                raise ExprError("0 で割っています")
            return _OPS[type(n.op)](ev(n.left), r)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        raise ExprError(f"使用できない要素を含みます: {text}")

    return ev(tree)
