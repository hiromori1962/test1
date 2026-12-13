"""外部システムとのデータ交換（CSV）。

RIBC（営繕積算システム）連携について:
  RIBC の取込・出力ファイル仕様は未確認のため、現時点では
  - 内訳書を汎用 CSV（Shift_JIS / UTF-8 BOM）で出力
  - 単価 CSV を列名の自動判定で取り込み（列名の別名を ALIASES で定義）
  を提供する。RIBC の実ファイル（サンプル）を入手したら、ここに専用の
  変換を追加する。
"""
from __future__ import annotations

import csv
from pathlib import Path

from .estimate import Estimate
from .model import FinishItem, Project

ALIASES = {
    "code": ["コード", "仕上コード", "細目コード", "code"],
    "name": ["名称", "細目名称", "品名", "name"],
    "spec": ["摘要", "規格", "仕様", "規格・仕様", "spec"],
    "unit": ["単位", "unit"],
    "kamoku": ["科目", "kamoku"],
    "unit_price": ["単価", "採用単価", "unit_price", "price"],
    "price_type": ["単価種別", "種別"],
    "price_source": ["出典", "根拠", "資料名", "source"],
}


def _encoding(path: Path) -> str:
    raw = path.read_bytes()[:4096]
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp932"


def export_estimate_csv(project: Project, est: Estimate, path: str | Path, encoding: str = "cp932") -> None:
    with open(path, "w", newline="", encoding=encoding, errors="replace") as fp:
        w = csv.writer(fp)
        w.writerow(["種目", "科目", "コード", "名称", "摘要", "数量", "単位", "単価", "金額", "備考"])
        for g in est.groups:
            for r in g.rows:
                w.writerow(["建築", g.kamoku, r.code, r.name, r.spec, r.qty, r.unit, r.unit_price, r.amount, r.note])


def import_price_csv(project: Project, path: str | Path, add_missing: bool = False,
                     default_price_type: str = "") -> list[str]:
    """単価 CSV を取り込む。コード一致（なければ 名称+摘要 一致）で単価を更新する。"""
    path = Path(path)
    with open(path, newline="", encoding=_encoding(path)) as fp:
        rows = list(csv.reader(fp))
    if not rows:
        return ["空のファイルです"]
    head = [h.strip() for h in rows[0]]
    col = {}
    for key, names in ALIASES.items():
        for i, h in enumerate(head):
            if h in names:
                col[key] = i
                break
    if "unit_price" not in col or not ({"code", "name"} & col.keys()):
        return [f"列が判定できません（必要: 単価 と コード または 名称）: {head}"]

    def get(r, k):
        i = col.get(k)
        return r[i].strip() if i is not None and i < len(r) else ""

    by_code = project.finish_map()
    by_name = {(f.name, f.spec): f for f in project.finishes}
    updated = added = skipped = 0
    for r in rows[1:]:
        if not any(r):
            continue
        try:
            price = float(get(r, "unit_price").replace(",", ""))
        except ValueError:
            skipped += 1
            continue
        f = by_code.get(get(r, "code")) or by_name.get((get(r, "name"), get(r, "spec")))
        if f is None:
            if add_missing and get(r, "code"):
                f = FinishItem(get(r, "code"), get(r, "name"), get(r, "spec"), get(r, "unit") or "m2",
                               get(r, "kamoku") or "内外装")
                project.finishes.append(f)
                by_code[f.code] = f
                added += 1
            else:
                skipped += 1
                continue
        else:
            updated += 1
        f.unit_price = price
        f.price_type = get(r, "price_type") or default_price_type or f.price_type
        f.price_source = get(r, "price_source") or f.price_source
    return [f"単価更新 {updated} 件、追加 {added} 件、対象外 {skipped} 件"]
