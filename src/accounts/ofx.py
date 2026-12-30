"""Lecture des fichiers OFX, le format commun des banques et des courtiers (versions 1 et 2)."""

import html
import re

from accounts.database import Row
from accounts.files import decode, parse_date, parse_number
from errors import UserError

BANKS = {
    "30004": "BNP Paribas", "30002": "LCL", "30003": "Société Générale", "20041": "La Banque Postale",
    "30066": "CIC", "10278": "Crédit Mutuel", "40618": "BoursoBank",
}  # fmt: skip


def is_ofx(data: bytes) -> bool:
    return b"<OFX>" in data[:4000].upper()


def field(block: str, tag: str) -> str:
    """Valeur d'une balise. En version 1, les balises ne sont pas fermées."""
    found = re.search(rf"<{tag}>([^<\r\n]*)", block, re.IGNORECASE)
    return " ".join(html.unescape(found.group(1)).split("\t")).strip() if found else ""


def blocks(text: str, tag: str) -> list[str]:
    return re.findall(rf"<{tag}>(.*?)(?=</{tag}>|<{tag}>|\Z)", text, re.IGNORECASE | re.DOTALL)


def _date(value: str) -> str:
    return parse_date(f"{value[:4]}-{value[4:6]}-{value[6:8]}")


def statements(name: str, data: bytes) -> list[Row]:
    """Comptes contenus dans le fichier : bank, number, currency, transactions."""
    text = decode(data)
    result = []
    for block in [*blocks(text, "STMTRS"), *blocks(text, "CCSTMTRS")]:
        code = field(block, "BANKID")
        result.append(
            {
                "bank": BANKS.get(code, "Relevé OFX"),
                "code": code,
                "number": field(block, "ACCTID"),
                "kind": field(block, "ACCTTYPE").upper(),
                "currency": field(block, "CURDEF").upper() or "EUR",
                "transactions": blocks(block, "STMTTRN"),
            }
        )
    if not result:
        raise UserError(f"« {name} » ne contient aucun compte bancaire.")
    return result


# ---------------------------------------------------------------------- comptes-titres


def investments(name: str, data: bytes) -> list[Row]:
    """Comptes-titres du fichier : number, currency, rows (mêmes colonnes que les autres imports de bourse)."""
    text = decode(data)
    securities = {}
    for block in blocks(text, "SECINFO"):
        code = field(block, "UNIQUEID")
        is_isin = field(block, "UNIQUEIDTYPE").upper() == "ISIN" or len(code) == 12
        securities[code] = (code if is_isin else field(block, "TICKER") or code, field(block, "SECNAME"))

    result = []
    for account in blocks(text, "INVSTMTRS"):
        currency = field(account, "CURDEF").upper() or "EUR"
        rows, rejected, ignored = [], [], {}
        for tag, reader in _READERS.items():
            for block in blocks(account, tag):
                try:
                    rows += reader(block, securities, currency)
                except ValueError as error:
                    rejected.append({"line": tag, "reason": str(error)})
        if transfers := len(blocks(account, "TRANSFER")):
            ignored["Transferts de titres"] = transfers
        result.append(
            {
                "number": field(account, "ACCTID"),
                "broker": field(account, "BROKERID"),
                "currency": currency,
                "rows": rows,
                "rejected": rejected,
                "ignored": ignored,
            }
        )
    if not result:
        raise UserError(f"« {name} » ne contient aucun compte-titres.")
    return result


def _number(block: str, tag: str) -> float:
    value = field(block, tag)
    return parse_number(value) if value else 0.0


def _base(block: str, securities: dict[str, tuple[str, str]], currency: str) -> Row:
    symbol, name = securities.get(field(block, "UNIQUEID"), (field(block, "UNIQUEID"), ""))
    return {
        "date": _date(field(block, "DTTRADE") or field(block, "DTPOSTED")),
        "symbol": symbol or None,
        "name": name,
        "currency": currency,
        "reference": field(block, "FITID") or None,
        "fee": abs(_number(block, "COMMISSION")) + abs(_number(block, "FEES")) + abs(_number(block, "TAXES")),
        "comment": field(block, "MEMO"),
    }


def _trade(kind: str):
    def read(block: str, securities: dict, currency: str) -> list[Row]:
        shares, price = abs(_number(block, "UNITS")), abs(_number(block, "UNITPRICE"))
        amount = round(shares * price, 2)
        return [{**_base(block, securities, currency), "type": kind, "shares": shares, "amount": amount}]

    return read


def _income(block: str, securities: dict, currency: str) -> list[Row]:
    kind = "interest" if field(block, "INCOMETYPE").upper() == "INTEREST" else "dividend"
    return [{**_base(block, securities, currency), "type": kind, "amount": abs(_number(block, "TOTAL"))}]


def _reinvest(block: str, securities: dict, currency: str) -> list[Row]:
    bought = _trade("buy")(block, securities, currency)[0]
    return [{**bought, "type": "dividend", "fee": 0.0}, bought]


def _money(block: str, securities: dict, currency: str) -> list[Row]:
    amount = _number(block, "TRNAMT")
    row = {**_base(block, securities, currency), "symbol": None, "amount": abs(amount)}
    return [{**row, "type": "deposit" if amount >= 0 else "withdrawal"}]


_READERS = {
    **{tag: _trade("buy") for tag in ("BUYSTOCK", "BUYMF", "BUYDEBT", "BUYOPT", "BUYOTHER")},
    **{tag: _trade("sell") for tag in ("SELLSTOCK", "SELLMF", "SELLDEBT", "SELLOPT", "SELLOTHER")},
    "INCOME": _income,
    "REINVEST": _reinvest,
    "STMTTRN": _money,
}
