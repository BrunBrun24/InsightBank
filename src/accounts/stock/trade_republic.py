"""
Lecture de l'export Trade Republic.

Un seul fichier contient le compte-titres (`account_type` DEFAULT) et le PEA (PEA) : chaque partie est lue à part.
"""

import csv
import io
from collections import Counter, defaultdict

from accounts.database import Row
from accounts.files import decode, is_empty, parse_date, parse_number, text

HEADERS = {"datetime", "date", "account_type", "category", "type", "symbol", "shares", "amount", "fee", "tax"}
ACCOUNTS = {"DEFAULT": "Compte-titres", "PEA": "PEA"}

DEPOSITS = {"CUSTOMER_INPAYMENT": "", "TRANSFER_INBOUND": "Virement reçu", "GIFT": "Cadeau reçu"}
WITHDRAWALS = {
    "CUSTOMER_OUTPAYMENT": "",
    "TRANSFER_OUTBOUND": "Virement émis",
    "CARD_TRANSACTION": "Paiement par carte",
}
FREE_SHARES = {"STOCK_DIVIDEND", "CAPITAL_INCR_CORP_FUNDS"}  # titres offerts par l'entreprise elle-même
SPLITS = {"SPLIT", "REVERSE_SPLIT"}


def is_export(data: bytes) -> bool:
    first = decode(data[:4000]).splitlines()[:1]
    return bool(first) and {cell.strip().lower() for cell in next(csv.reader(first), [])} >= HEADERS


def read(data: bytes) -> list[Row]:
    """Comptes trouvés : account (DEFAULT ou PEA), rows, rejected, ignored."""
    accounts = defaultdict(list)
    for position, line in enumerate(csv.DictReader(io.StringIO(decode(data))), start=2):
        accounts[text(line["account_type"]).upper() or "DEFAULT"].append({**line, "line": position})
    return [{"account": account, **_movements(lines)} for account, lines in sorted(accounts.items())]


def _number(line: Row, column: str) -> float:
    return 0.0 if is_empty(line.get(column)) else parse_number(line[column])


def _movements(lines: list[Row]) -> Row:
    lines = sorted(lines, key=lambda line: (line["date"], line["datetime"]))
    rows, rejected, ignored = [], [], Counter()
    lines, cancelled = _drop_cancelled(lines)
    if cancelled:
        ignored["Opérations annulées"] = cancelled
    renamed, events = _new_isins(lines)
    if events:
        ignored["Changements de code ISIN"] = len(events)
    for line in lines:
        if line["line"] in events:
            continue
        try:
            row = _movement(line)
        except ValueError as error:
            rejected.append({"line": line["line"], "reason": str(error)})
            continue
        if isinstance(row, str):
            ignored[row] += 1
            continue
        while row["symbol"] in renamed:
            row["symbol"] = renamed[row["symbol"]]
        rows.append(row)
    return {"rows": rows, "rejected": rejected, "ignored": dict(ignored)}


def _drop_cancelled(lines: list[Row]) -> tuple[list[Row], int]:
    """Retire chaque opération sur titres avec son annulation, que Trade Republic date parfois avant elle."""
    dropped: set[int] = set()
    for line in lines:
        kind = line["type"].upper()
        if not kind.endswith("_CANCELLED"):
            continue
        for other in lines:
            if (
                other["line"] not in dropped
                and other["type"].upper() == kind.removesuffix("_CANCELLED")
                and other["symbol"] == line["symbol"]
                and abs(_number(other, "shares")) == abs(_number(line, "shares"))
            ):
                dropped |= {line["line"], other["line"]}
                break
    return [line for line in lines if line["line"] not in dropped], len(dropped)


def _new_isins(lines: list[Row]) -> tuple[dict[str, str], set[int]]:
    """Un titre retiré et le même titre reçu le même jour sous un autre code : le nouveau code vaut pour tout."""
    renamed: dict[str, str] = {}
    used: set[int] = set()
    actions = [line for line in lines if line["category"].upper() == "CORPORATE_ACTION"]
    for old in actions:
        for new in actions:
            same_event = old["date"] == new["date"] and old["type"] == new["type"] and old["symbol"] != new["symbol"]
            if not same_event or _number(old, "shares") >= 0 or _number(new, "shares") <= 0:
                continue
            same_stock = text(old.get("name")).casefold() == text(new.get("name")).casefold()
            if used & {old["line"], new["line"]} or not (same_stock or old["type"].upper() in SPLITS):
                continue
            renamed[text(old["symbol"])] = text(new["symbol"])
            used |= {old["line"], new["line"]}
    return renamed, used


def _movement(line: Row) -> Row | str:
    """Mouvement d'une ligne, ou la raison pour laquelle elle est laissée de côté."""
    category, kind = line["category"].upper(), line["type"].upper()
    amount, shares = _number(line, "amount"), _number(line, "shares")
    row = {
        "date": parse_date(line["date"]),
        "type": "",
        "symbol": text(line["symbol"]).upper() or None,
        "name": text(line.get("name")),
        "shares": abs(shares),
        "amount": abs(amount),
        "fee": abs(_number(line, "fee")) + abs(_number(line, "tax")),
        "order_price": text(line.get("price")),
        "currency": text(line.get("currency")).upper() or "EUR",
        "comment": "",
        "reference": text(line.get("transaction_id")) or None,
    }

    if category == "DELIVERY" and kind == "MIGRATION":
        return "Transferts internes de Trade Republic"
    if category in ("CORPORATE_ACTION", "DELIVERY"):
        if not shares:
            return "Lignes sans effet"
        if not row["symbol"]:
            raise ValueError("il manque le code ISIN")
        base = kind.removesuffix("_CANCELLED")
        action = "split" if base in SPLITS else "bonus" if base in FREE_SHARES else "received"
        return {**row, "type": action if shares > 0 else "removed", "amount": 0.0, "fee": 0.0}

    if category == "TRADING":
        if not shares or not amount:
            raise ValueError("quantité ou montant nul")
        if not row["symbol"]:
            raise ValueError("il manque le code ISIN")
        return {**row, "type": "sell" if kind == "SELL" or shares < 0 and kind != "BUY" else "buy"}

    if category != "CASH":
        raise ValueError(f"opération inconnue : « {line['category']} »")
    if not amount and not row["fee"]:
        return "Lignes sans effet"
    if kind == "DIVIDEND" and amount > 0:
        return {**row, "type": "dividend"}
    if kind == "DIVIDEND":
        return {
            **row,
            "type": "withdrawal",
            "symbol": None,
            "comment": f"Correction de dividende {row['name']}".strip(),
        }
    row["symbol"] = None
    if kind == "INTEREST_PAYMENT" and amount > 0:
        return {**row, "type": "interest"}
    if kind == "PEA_MARKETING" and amount > 0:
        return {**row, "type": "interest", "comment": "Prime d'ouverture du PEA"}
    if kind == "EXCHANGE":
        return {**row, "type": "interest" if amount > 0 else "withdrawal", "comment": "Ajustement en espèces"}
    if not amount:
        return {**row, "type": "withdrawal", "amount": row["fee"], "fee": 0.0, "comment": "Frais de carte"}
    known = DEPOSITS if amount > 0 else WITHDRAWALS
    comment = known.get(kind, f"Type « {line['type']} »")
    if kind == "CARD_TRANSACTION" and row["name"]:
        comment = f"Carte : {row['name']}"
    return {
        **row,
        "type": "deposit" if amount > 0 else "withdrawal",
        "comment": comment,
        "warning": "" if kind in known else f"Type « {line['type']} » inconnu, compté d'après le signe du montant",
    }
