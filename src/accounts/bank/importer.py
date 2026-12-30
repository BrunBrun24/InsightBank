"""Lecture des relevés bancaires. La banque est reconnue au contenu du fichier."""

import csv
import html
import io
import re
from typing import Any

from accounts import ofx
from accounts.bank.labels import FULL_MEMO, clean
from accounts.database import Row
from accounts.files import decode, is_empty, parse_date, parse_number, read_rows, table, text
from errors import UserError

BNP = "BNP Paribas"
COLUMNS = ("date operation", "libelle operation", "montant operation en euro")
BNP_COLUMNS = ("date operation", "libelle court", "type operation", "libelle operation", "montant operation en euro")
# Le fichier OFX ne donne pas le « libellé court » du fichier CSV ; des règles peuvent s'en servir
SHORT_LABELS = {
    "FACTURE CARTE": "PAIEMENT CB", "VIR CPTE A CPTE RECU": "VIREMENT", "VIR SEPA RECU": "VIREMENT",
    "VIR CPTE A CPTE EMIS": "VIREMENT INTERNE", "VIR SEPA INST RECU": "VIREMENT INSTANTANE RECU",
    "VIR SEPA INST EMIS": "VIREMENT INSTANTANE EMIS", "VIREMENT SEPA EMIS": "VIREMENT",
    "VIREMENT FAVEUR TIERS": "VIREMENT", "COMMISSIONS": "COMMISSIONS", "REMISE CHEQUES": "REMISE CHEQUES",
    "PRLV SEPA": "PRELEVEMENT", "RETRAIT DAB": "RETRAIT DISTRIBUTEUR", "VRST ESPECES AUTOMATE": "VERSEMENT ESPECES",
}  # fmt: skip


def read_statement(name: str, data: bytes) -> list[Row]:
    """
    Comptes trouvés dans un relevé : format, product, number (4 derniers chiffres ou None), currency, rows, rejected.

    Une ligne illisible est mise de côté avec sa raison ; elle n'empêche pas d'importer les autres.
    """
    extension = name.lower().rpartition(".")[2]
    if ofx.is_ofx(data):
        found = [_from_ofx(statement) for statement in ofx.statements(name, data)]
    elif extension == "csv":
        found = [_from_bnp_csv(name, data)]
    elif extension in ("xls", "xlsx"):
        found = [_from_excel(name, data)]
    else:
        raise UserError(f"« {name} » n'est pas un fichier CSV, OFX ou Excel.")
    found = [statement for statement in found if statement["rows"] or statement["rejected"]]
    if not found:
        raise UserError(f"« {name} » ne contient aucune opération.")
    if not any(statement["rows"] for statement in found):
        raise UserError(
            f"Aucune ligne de « {name} » n'est lisible. Première erreur : {found[0]['rejected'][0]['reason']}."
        )
    return found


def _operation(day: Any, raw: str, amount: Any, short: str = "", kind: str = "", truncated: bool = False) -> Row:
    raw = raw.strip()
    paid_on, label, note = clean(raw, truncated)
    value = round(parse_number(amount), 2)
    if value == 0:
        raise ValueError("montant nul")
    return {
        "date": paid_on or parse_date(day),
        # Une carte porte la date d'achat ; un retrait a longtemps été enregistré au jour de son passage en banque
        "exact_date": paid_on is not None and label != "RETRAIT DAB",
        "label": label or "Sans libellé",
        "raw_label": raw,
        "comment": note,
        "amount": value,
        "short_label": short or None,
        "operation_type": kind or None,
    }


def _collect(lines: list[tuple[Any, tuple]]) -> tuple[list[Row], list[Row]]:
    rows, rejected = [], []
    for position, values in lines:
        try:
            rows.append(_operation(*values))
        except ValueError as error:
            rejected.append({"line": position, "reason": str(error)})
    return rows, rejected


def _product(cell: Any) -> str:
    """« Compte de ch&amp;egrave;ques » devient « Compte de chèques » : BNP Paribas code les accents plusieurs fois."""
    name = text(cell)
    for _ in range(4):
        name = html.unescape(name)
    return " ".join(name.split())


def _digits(number: Any) -> str | None:
    found = re.search(r"\d{4}$", text(number))
    return found[0] if found else None


def _from_ofx(statement: Row) -> Row:
    bnp = statement["bank"] == BNP
    lines = []
    for position, block in enumerate(statement["transactions"], start=1):
        name, memo = ofx.field(block, "NAME"), ofx.field(block, "MEMO")
        raw = memo if name and memo.upper().startswith(name.upper()) else f"{name} {memo}".strip()
        day = ofx.field(block, "DTPOSTED")
        day = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
        short = SHORT_LABELS.get(name, "") if bnp else ""
        amount = ofx.field(block, "TRNAMT")
        lines.append((position, (day, raw, amount, short, name if bnp else "", len(memo) >= FULL_MEMO)))
    rows, rejected = _collect(lines)
    return {
        "format": statement["bank"],
        "product": {"CHECKING": "Compte de chèques", "SAVINGS": "Compte d'épargne"}.get(statement["kind"], ""),
        "number": _digits(statement["number"]),
        "currency": statement["currency"],
        "rows": rows,
        "rejected": rejected,
    }


def _from_bnp_csv(name: str, data: bytes) -> Row:
    """Le CSV de BNP Paribas : une ligne sur le compte, puis cinq colonnes sans titre."""
    lines = [
        line for line in csv.reader(io.StringIO(decode(data)), delimiter=";") if any(cell.strip() for cell in line)
    ]
    body = [(i, line) for i, line in enumerate(lines[1:], start=2)]
    sample = [line for _, line in body[:20]]
    if not sample or sum(map(_is_bnp_line, sample)) < 0.8 * len(sample):
        raise UserError(
            f"La banque de « {name} » n'est pas reconnue. Téléchargez plutôt un fichier OFX depuis votre banque, "
            "ou recopiez vos opérations dans le modèle Excel."
        )
    rows, rejected = _collect(
        [(i, (line[0], line[3], line[4], line[1].strip(), line[2].strip())) for i, line in body if len(line) >= 5]
    )
    rejected += [{"line": i, "reason": "colonnes manquantes"} for i, line in body if len(line) < 5]
    number = next((_digits(cell) for cell in lines[0] if re.fullmatch(r"\*+\d{4}", cell.strip())), None)
    return {
        "format": BNP,
        "product": _product(lines[0][0]) if number else "",
        "number": number,
        "currency": "EUR",
        "rows": rows,
        "rejected": rejected,
    }


def _is_bnp_line(line: list[str]) -> bool:
    if len(line) < 5 or not re.fullmatch(r"\d\d/\d\d/\d{4}", line[0].strip()):
        return False
    try:
        parse_number(line[4])
    except ValueError:
        return False
    return bool(line[1].strip() and line[2].strip())


def _from_excel(name: str, data: bytes) -> Row:
    """Le classeur de BNP Paribas, ou celui de l'utilisateur avec nos trois colonnes."""
    raw = read_rows(name, data)
    lines = table(raw, name, COLUMNS)
    bnp = bool(lines) and "type operation" in lines[0]
    values = []
    for i, line in enumerate(lines, start=1):
        if all(is_empty(line.get(column)) for column in COLUMNS):
            continue
        short, kind = text(line.get("libelle court")), text(line.get("type operation"))
        values.append((i, (line[COLUMNS[0]], text(line[COLUMNS[1]]), line[COLUMNS[2]], short, kind)))
    rows, rejected = _collect(values)
    number = next((_digits(cell) for row in raw[:2] for cell in row if re.fullmatch(r"\*+\d{4}", text(cell))), None)
    return {
        "format": BNP if bnp else "Fichier Excel",
        "product": _product(raw[0][0]) if bnp and number else "",
        "number": number,
        "currency": "EUR",
        "rows": rows,
        "rejected": rejected,
    }
