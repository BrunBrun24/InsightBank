import openpyxl
import pytest


@pytest.mark.parametrize(
    ("kind", "item", "year"),
    [("bank", 1, None), ("bank", 1, 2025), ("stock", 1, None), ("stock", None, None), ("wealth", None, None)],
)
@pytest.mark.parametrize("file_format", ["xlsx", "html"])
def test_reports_are_written(demo, home, kind, item, year, file_format):
    path = home / "exports" / demo("report", kind, item, year, file_format)
    if file_format == "xlsx":
        assert openpyxl.load_workbook(path).sheetnames
    else:
        page = path.read_text(encoding="utf-8")
        assert "INSIGHT_REPORT" in page
        assert 'src="js/' not in page and 'href="style.css"' not in page and "url(fonts/" not in page


def test_bank_workbook_matches_the_app(demo, home):
    """Les totaux de chaque mois du classeur sont ceux des opérations."""
    path = home / "exports" / demo("report", "bank", 1, 2025, "xlsx")
    sheet = openpyxl.load_workbook(path).active
    in_sheet = sum(
        cell for row in sheet.iter_rows(min_row=5, min_col=2, max_col=13, values_only=True) for cell in row
        if isinstance(cell, (int, float))
    )  # fmt: skip
    rows = [r for r in demo("operations") if r["account_id"] == 1 and r["date"].startswith("2025")]
    assert in_sheet == pytest.approx(sum(abs(r["amount"]) for r in rows), abs=0.05)


def test_nothing_is_written_when_the_user_cancels(demo, home):
    demo.api._choose_file = lambda *_: None
    assert demo("report", "wealth", None, None, "xlsx") is None
    assert demo("backup_export") is None and demo("import_template", "bank") is None
    assert demo("downloads") == [] and not (home / "exports").exists()
    empty = demo("account_create", "bank", "Vide", "EUR", 0)
    assert "aucune opération" in demo.error("report", "bank", empty, None, "xlsx")


def test_last_ten_downloads_are_remembered(demo, tmp_path):
    asked = []

    def choose(folder, name, kind):
        asked.append((folder, name, kind))
        return str(tmp_path / f"bilan {len(asked)}")  # sans extension : elle est ajoutée

    demo.api._choose_file = choose
    for _ in range(12):
        demo("report", "wealth", None, None, "xlsx")
    assert asked[-1] == (str(tmp_path), "Patrimoine.xlsx", "Classeur Excel")
    rows = demo("downloads")
    assert [row["name"] for row in rows] == [f"bilan {i}.xlsx" for i in range(12, 2, -1)]

    demo("download_open", 0, True)
    (tmp_path / "bilan 12.xlsx").unlink()
    assert demo("downloads")[0]["exists"] is False
    assert "déplacé" in demo.error("download_open", 0, False) and "déplacé" in demo.error("download_open", 50, False)


def test_unwritable_file_gives_a_clear_message(demo, tmp_path):
    demo.api._choose_file = lambda *_: str(tmp_path / "absent" / "a.xlsx")
    assert "autre dossier" in demo.error("report", "wealth", None, None, "xlsx")
    assert demo("downloads") == []
