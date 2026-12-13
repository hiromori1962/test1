from openpyxl import load_workbook

from sekisan.estimate import build_estimate
from sekisan.excel import export_report, export_template, import_workbook
from sekisan.exchange import export_estimate_csv, import_price_csv
from sekisan.model import Project
from sekisan.sample import sample_project


def test_template_roundtrip(tmp_path):
    p = sample_project()
    path = tmp_path / "t.xlsx"
    export_template(p, path)
    p2 = Project()
    msgs = import_workbook(path, p2)
    assert any("室" in m for m in msgs)
    assert p2.finishes == p.finishes
    assert p2.openings == p.openings
    assert len(p2.rooms) == len(p.rooms)
    assert build_estimate(p2).total == build_estimate(p).total


def test_report(tmp_path):
    p = sample_project()
    path = tmp_path / "r.xlsx"
    export_report(p, path)
    wb = load_workbook(path)
    assert {"表紙", "内訳書", "拾い表", "仕上表", "数量集計", "仕上げマスタ"} <= set(wb.sheetnames)
    assert wb["表紙"]["B11"].value == build_estimate(p).total


def test_csv(tmp_path):
    p = sample_project()
    est = build_estimate(p)
    out = tmp_path / "e.csv"
    export_estimate_csv(p, est, out)
    assert "内外装" in out.read_text(encoding="cp932")

    prices = tmp_path / "p.csv"
    prices.write_text("コード,名称,単価,出典\nF-1,x,\"5,000\",建設物価 2026.12\nZZ,y,1,\n", encoding="cp932")
    msgs = import_price_csv(p, prices)
    f1 = p.finish_map()["F-1"]
    assert f1.unit_price == 5000 and f1.price_source == "建設物価 2026.12"
    assert "更新 1 件" in msgs[0] and "対象外 1 件" in msgs[0]
