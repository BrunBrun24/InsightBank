"""Classeurs vides pour importer depuis une banque ou un courtier que l'application ne reconnaît pas."""

from datetime import date
from pathlib import Path

import xlsxwriter

TEMPLATES = {
    "bank": (
        ["Date operation", "Libelle operation", "Montant operation en euro"],
        [[date(2026, 1, 15), "Exemple : courses", -42.5], [date(2026, 1, 28), "Exemple : salaire", 1850]],
    ),
    "stock": (
        ["Date", "Devise", "Type", "Montant", "Frais", "Symbol", "Prix d'achat"],
        [
            [date(2026, 1, 5), "EUR", "dépôt", 500, 0, None, None],
            [date(2026, 1, 6), "EUR", "achat", 250, 1, "FR0000120271", 62.5],
            [date(2026, 3, 20), "EUR", "dividende", 3.2, 0, "FR0000120271", None],
        ],
    ),
}


def write_template(path: Path, columns: list[str], examples: list[list]) -> None:
    with xlsxwriter.Workbook(str(path)) as book:
        sheet = book.add_worksheet("Opérations")
        title = book.add_format({"bold": True, "bg_color": "#E4E2FA", "border": 1, "border_color": "#C9C6E4"})
        day, money = book.add_format({"num_format": "dd/mm/yyyy"}), book.add_format({"num_format": "#,##0.00"})
        sheet.set_column(0, len(columns) - 1, 26)
        sheet.freeze_panes(1, 0)
        sheet.write_row(0, 0, columns, title)
        for position, line in enumerate(examples, start=1):
            for column, value in enumerate(line):
                if isinstance(value, date):
                    sheet.write_datetime(position, column, value, day)
                elif value is not None:
                    sheet.write(position, column, value, money if isinstance(value, (int, float)) else None)
