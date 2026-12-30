"""Bilan Excel des revenus et dépenses, mois par mois."""

from pathlib import Path

import pandas as pd
import xlsxwriter


def write_bank_report(operations: pd.DataFrame, path: Path, currency_symbol: str, year: int | None = None) -> None:
    """Écrit le bilan d'une année, ou de toutes les années réunies si `year` est None."""
    if year is not None:
        operations = operations[operations["operation_date"].dt.year == year]
    data_summary = get_monthly_amounts(operations)
    structure = get_filtered_structure(data_summary)
    years = operations["operation_date"].dt.year
    header_year = str(years.min()) if years.min() == years.max() else f"{years.min()} - {years.max()}"

    wb = xlsxwriter.Workbook(str(path))
    ws = wb.add_worksheet("BUDGET PERSONNEL")
    fmt = get_excel_formats(wb, currency_symbol)

    ws.set_column("A:A", 35)
    ws.set_column("B:M", 12)
    ws.set_column("N:N", 3)
    ws.set_column("O:O", 15)
    ws.set_column("P:P", 15)

    ws.merge_range("A1:C1", "BUDGET PERSONNEL", fmt["title"])
    ws.merge_range("O1:P1", header_year, fmt["year_tag"])

    months = [
        "JAN",
        "FÉV",
        "MAR",
        "AVR",
        "MAI",
        "JUIN",
        "JUIL",
        "AOÛ",
        "SEPT",
        "OCT",
        "NOV",
        "DÉC",
        "",
        "TOTAL",
        "RÉPARTITION",
    ]
    for col, month in enumerate(months):
        ws.write(3, col + 1, month, fmt["header_month"])

    # Résultat de chaque formule, écrit avec elle : les aperçus qui ne recalculent pas affichent alors
    # les bons montants (Excel protégé en lecture, aperçu de l'explorateur, LibreOffice…).
    results: dict[tuple[int, int], float] = {}

    row = 4
    sections_totals = {"REVENUS": [], "DÉPENSES": []}
    current_main = ""

    for section in structure:
        if section["type"] == "main":
            current_main = section["name"]
            ws.write(row, 0, section["name"], fmt["main_cat"])
            for col in range(1, 16):
                ws.write(row, col, "", fmt["main_cat"])
            row += 1
        else:
            ws.write(row, 0, section["name"], fmt["sub_cat"])
            for col in range(1, 16):
                ws.write(row, col, "", fmt["sub_cat"])
            row += 1
            start_items_row = row

            for item in section["items"]:
                ws.write(row, 0, item, fmt["item_label"])
                for month_idx in range(1, 13):
                    val = data_summary[
                        (data_summary["type"] == section["flow"])
                        & (data_summary["category"] == section["key"])
                        & (data_summary["sub_category"] == item)
                        & (data_summary["month_idx"] == month_idx)
                    ]["amount"].sum()
                    cell_fmt = fmt["currency_blue"] if month_idx % 2 == 0 else fmt["currency"]
                    ws.write(row, month_idx, val, cell_fmt)
                    results[row, month_idx] = float(val)

                row_idx = row + 1
                results[row, 14] = sum(results[row, month] for month in range(1, 13))
                ws.write_formula(row, 14, f"=SUM(B{row_idx}:M{row_idx})", fmt["total_column"], results[row, 14])
                row += 1

            ws.write(row, 0, "Total", fmt["total_label"])
            for col in range(1, 15):
                if col == 13:
                    continue

                col_let = xlsxwriter.utility.xl_col_to_name(col)
                formula = f"=SUM({col_let}{start_items_row + 1}:{col_let}{row})"
                results[row, col] = sum(results[line, col] for line in range(start_items_row, row))
                ws.write_formula(row, col, formula, fmt["total_val"], results[row, col])

            if current_main in sections_totals:
                sections_totals[current_main].append(row + 1)
            row += 2

    row += 1
    row_total_recettes = row
    row_total_depenses = row + 1
    row_tresorerie = row + 2

    ws.write(row_total_recettes, 0, "Total des recettes", fmt["item_label"])
    ws.write(row_total_depenses, 0, "Total des dépenses", fmt["item_label"])
    ws.write(row_tresorerie, 0, "Déficit/excédent de trésorerie", fmt["total_label"])

    for col in range(1, 15):
        if col == 13:
            continue

        col_let = xlsxwriter.utility.xl_col_to_name(col)
        rec_f = "+".join([f"{col_let}{r}" for r in sections_totals["REVENUS"]]) if sections_totals["REVENUS"] else "0"
        dep_f = "+".join([f"{col_let}{r}" for r in sections_totals["DÉPENSES"]]) if sections_totals["DÉPENSES"] else "0"

        income = results[row_total_recettes, col] = sum(results[r - 1, col] for r in sections_totals["REVENUS"])
        expense = results[row_total_depenses, col] = sum(results[r - 1, col] for r in sections_totals["DÉPENSES"])

        is_blue_col = col % 2 == 0 and col <= 12

        f_rec = fmt["footer_rec_blue"] if is_blue_col else fmt["footer_rec"]
        ws.write_formula(row_total_recettes, col, f"={rec_f}", f_rec, income)

        f_dep = fmt["footer_dep_blue"] if is_blue_col else fmt["footer_dep"]
        ws.write_formula(row_total_depenses, col, f"={dep_f}", f_dep, expense)

        ws.write_formula(
            row_tresorerie,
            col,
            f"=({col_let}{row_total_recettes + 1})-({col_let}{row_total_depenses + 1})",
            fmt["total_val"],
            income - expense,
        )

    ws.write(row_total_recettes, 13, "", None)
    ws.write(row_total_depenses, 13, "", None)
    ws.write(row_tresorerie, 13, "", None)

    current_main = ""
    row_cursor = 4
    for section in structure:
        if section["type"] == "main":
            current_main = section["name"]
            row_cursor += 1
        else:
            row_cursor += 1
            target_row = row_total_recettes if current_main == "REVENUS" else row_total_depenses
            target_total = f"O{target_row + 1}"
            total = results[target_row, 14]

            for _ in section["items"]:
                ws.write_formula(
                    row_cursor,
                    15,
                    f"=IF({target_total}<>0, O{row_cursor + 1}/{target_total}, 0)",
                    fmt["percent_style"],
                    results[row_cursor, 14] / total if total else 0,
                )
                row_cursor += 1

            ws.write_formula(
                row_cursor,
                15,
                f"=IF({target_total}<>0, O{row_cursor + 1}/{target_total}, 0)",
                fmt["percent_bold"],
                results[row_cursor, 14] / total if total else 0,
            )
            row_cursor += 2

    wb.close()


def get_excel_formats(wb: xlsxwriter.Workbook, currency_symbol: str) -> dict:
    """Définit les formats visuels du document Excel."""
    border_thin = {"border": 1, "border_color": "#D3D3D3"}
    return {
        "title": wb.add_format(
            {"font_name": "Arial", "font_size": 24, "bold": True, "align": "center", "valign": "vcenter"}
        ),
        "year_tag": wb.add_format(
            {"bg_color": "#1f77b4", "font_color": "white", "bold": True, "align": "center", "border": 2}
        ),
        "header_month": wb.add_format({"font_color": "#7f7f7f", "align": "right", "font_size": 10, "bottom": 2}),
        "main_cat": wb.add_format(
            {
                "font_color": "#1f77b4",
                "bold": True,
                "font_size": 12,
                "top": 2,
                "top_color": "#1f77b4",
                "bottom": 1,
                "bottom_color": "#1f77b4",
            }
        ),
        "sub_cat": wb.add_format({"font_color": "#1f77b4", "bold": True, "font_size": 10, "bottom": 1}),
        "item_label": wb.add_format({"font_color": "#333333", "font_size": 10, **border_thin}),
        "currency": wb.add_format({"num_format": f'#,##0.00 "{currency_symbol}"', "font_size": 10, **border_thin}),
        "currency_blue": wb.add_format(
            {"num_format": f'#,##0.00 "{currency_symbol}"', "bg_color": "#cceeff", "font_size": 10, **border_thin}
        ),
        "total_column": wb.add_format(
            {"num_format": f'#,##0.00 "{currency_symbol}"', "font_size": 10, "bg_color": "#F9F9F9", **border_thin}
        ),
        "percent_style": wb.add_format(
            {
                "num_format": "0.00%",
                "font_size": 10,
                "align": "center",
                "font_color": "#1f77b4",
                "bg_color": "#F9F9F9",
                "italic": True,
                **border_thin,
            }
        ),
        "percent_bold": wb.add_format(
            {
                "num_format": "0.00%",
                "font_size": 10,
                "align": "center",
                "font_color": "#1f77b4",
                "bg_color": "#F9F9F9",
                "bold": True,
                "italic": True,
                "top": 1,
                "bottom": 2,
            }
        ),
        "total_label": wb.add_format(
            {"font_color": "#1f77b4", "bold": True, "bg_color": "#f2f2f2", "top": 1, "bottom": 2}
        ),
        "total_val": wb.add_format(
            {"num_format": f'#,##0.00 "{currency_symbol}"', "bold": True, "bg_color": "#f2f2f2", "top": 1, "bottom": 2}
        ),
        "footer_label": wb.add_format({"bg_color": "#f2f2f2", "font_color": "black", "bold": True}),
        "footer_val": wb.add_format(
            {"bg_color": "#cceeff", "font_color": "black", "num_format": f'#,##0.00 "{currency_symbol}"', "border": 1}
        ),
        "footer_rec": wb.add_format(
            {"num_format": f'#,##0.00 "{currency_symbol}"', "font_size": 10, "bottom": 1, "border_color": "#D3D3D3"}
        ),
        "footer_rec_blue": wb.add_format(
            {
                "num_format": f'#,##0.00 "{currency_symbol}"',
                "bg_color": "#cceeff",
                "font_size": 10,
                "bottom": 1,
                "border_color": "#D3D3D3",
            }
        ),
        "footer_dep": wb.add_format(
            {"num_format": f'#,##0.00 "{currency_symbol}"', "font_size": 10, "border": 1, "border_color": "#D3D3D3"}
        ),
        "footer_dep_blue": wb.add_format(
            {
                "num_format": f'#,##0.00 "{currency_symbol}"',
                "bg_color": "#cceeff",
                "font_size": 10,
                "border": 1,
                "border_color": "#D3D3D3",
            }
        ),
    }


def get_monthly_amounts(operations: pd.DataFrame) -> pd.DataFrame:
    """Sommes par mois et sous-catégorie. Un remboursement vient en déduction de la dépense."""
    frame = operations.assign(
        month_idx=operations["operation_date"].dt.month,
        amount=operations["amount"].where(operations["type"] == "income", -operations["amount"]),
    )
    return frame.groupby(["type", "category", "sub_category", "month_idx"], as_index=False)["amount"].sum()


def get_filtered_structure(data_summary: pd.DataFrame) -> list[dict]:
    """Catégories et sous-catégories utilisées, de la plus grosse à la plus petite."""
    structure = []
    for title, flow in (("REVENUS", "income"), ("DÉPENSES", "expense")):
        rows = data_summary[data_summary["type"] == flow]
        if rows.empty:
            continue
        structure.append({"type": "main", "name": title})
        for category in rows.groupby("category")["amount"].sum().sort_values(ascending=False).index:
            items = rows[rows["category"] == category].groupby("sub_category")["amount"].sum()
            items = items[items.round(2) != 0].sort_values(ascending=False)
            if len(items):
                structure.append(
                    {"type": "sub", "name": category.upper(), "key": category, "flow": flow, "items": list(items.index)}
                )
    return structure
