"""Lecture des fichiers importés (Excel ou CSV) et mise en forme des valeurs."""

import io
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import xlrd

from errors import UserError


def is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NaT or not str(value).strip()


def text(value: Any) -> str:
    return "" if is_empty(value) else str(value).strip()


def read_rows(name: str, data: bytes) -> list[list[Any]]:
    """Lignes de la première feuille d'un classeur Excel."""
    try:
        if name.lower().endswith(".xls"):
            sheet = xlrd.open_workbook(file_contents=data).sheet_by_index(0)
            return [sheet.row_values(i) for i in range(sheet.nrows)]
        return pd.read_excel(io.BytesIO(data), header=None, engine="openpyxl").values.tolist()
    except Exception as error:
        raise UserError(f"« {name} » n'est pas un fichier Excel lisible.") from error


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_date(value: Any) -> str:
    """Date au format AAAA-MM-JJ. Une date écrite en toutes lettres est lue à la française : jour, mois, année."""
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, (int, float)) and not pd.isna(value):
        return (datetime(1899, 12, 30) + timedelta(days=float(value))).strftime("%Y-%m-%d")
    raw = text(value)
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw[:10] if "%Y" in pattern else raw, pattern).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"date illisible : « {raw} »")


def parse_number(value: Any) -> float:
    """Nombre, qu'il soit écrit 1234.5, « 1 234,50 » ou « 1.234,50 € »."""
    if isinstance(value, (int, float)) and not pd.isna(value):
        return float(value)
    raw = "".join(text(value).split()).replace("€", "").replace("$", "").replace("−", "-").replace("'", "")
    if "," in raw and "." in raw:
        raw = raw.replace("." if raw.rfind(",") > raw.rfind(".") else ",", "")
    raw = raw.replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"montant illisible : « {text(value)} »") from None


def table(rows: list[list[Any]], name: str, required: Iterable[str]) -> list[dict[str, Any]]:
    """Transforme des lignes brutes en dictionnaires, à partir de la ligne qui porte les titres de colonnes."""
    required = list(required)
    best: list[str] = []
    for position, row in enumerate(rows):
        titles = [text(cell).lower() for cell in row]
        if required[0] not in titles:
            continue
        if missing := [column for column in required if column not in titles]:
            best = missing
            continue
        result = []
        for line in rows[position + 1 :]:
            if all(is_empty(cell) for cell in line):
                continue
            result.append({title: cell for title, cell in zip(titles, line, strict=False) if title})
        return result
    problem = ", ".join(best or required)
    raise UserError(f"Dans « {name} », il manque ces colonnes : {problem}.")
