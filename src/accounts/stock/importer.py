"""Lecture des transactions boursières. Le courtier est reconnu au contenu du fichier."""

from collections.abc import Callable
from datetime import date

import pandas as pd

from accounts import ofx
from accounts.database import Row
from accounts.files import is_empty, parse_date, parse_number, read_rows, table, text
from accounts.stock import trade_republic
from accounts.stock.stock_db import TRADES, WITH_STOCK, StockDB
from errors import UserError

COLUMNS = ("date", "devise", "type", "montant", "frais", "symbol", "prix d'achat")
TYPES = {
    "buy": "buy", "achat": "buy", "sell": "sell", "vente": "sell", "dividend": "dividend", "dividende": "dividend",
    "interest": "interest", "intérêts": "interest", "deposit": "deposit", "dépôt": "deposit",
    "withdrawal": "withdrawal", "retrait": "withdrawal",
}  # fmt: skip
ROUNDING = 1e-4  # écart de parts dû aux arrondis des fichiers
SPLIT_DAYS = 10  # une division est rarement datée du même jour chez le courtier et chez Yahoo
WORTHLESS = 1e-6  # prix d'un titre sans cours : la base exige un prix, le montant reste nul

FindTicker = Callable[[str, str], tuple[str, str]]


def read_transactions(name: str, data: bytes) -> list[Row]:
    """Comptes trouvés dans un fichier : format, key, label, currency, rows, rejected, ignored."""
    extension = name.lower().rpartition(".")[2]
    if ofx.is_ofx(data):
        return [
            {
                **account,
                "format": "Relevé OFX",
                "key": f"ofx:{account['broker']}:{account['number']}",
                "label": f"Compte {account['number'][-4:]}" if account["number"] else "Compte-titres",
            }
            for account in ofx.investments(name, data)
        ]
    if extension == "csv":
        if not trade_republic.is_export(data):
            raise UserError(
                f"Le courtier de « {name} » n'est pas reconnu. Utilisez un fichier OFX, ou recopiez vos opérations "
                "dans le modèle Excel."
            )
        return [
            {
                **account,
                "format": "Trade Republic",
                "key": f"trade_republic:{account['account']}",
                "label": trade_republic.ACCOUNTS.get(account["account"], account["account"]),
                "currency": "EUR",
            }
            for account in trade_republic.read(data)
        ]
    if extension in ("xls", "xlsx"):
        return [{**_read_excel(name, data), "format": "Fichier Excel", "key": "excel", "label": "", "currency": "EUR"}]
    raise UserError(f"« {name} » n'est pas un fichier CSV, OFX ou Excel.")


def _read_excel(name: str, data: bytes) -> Row:
    rows, rejected = [], []
    for position, line in enumerate(table(read_rows(name, data), name, COLUMNS), start=1):
        try:
            kind = TYPES.get(text(line["type"]).lower())
            if kind is None:
                raise ValueError(f"type inconnu : « {text(line['type'])} »")
            row = {
                "date": parse_date(line["date"]),
                "type": kind,
                "symbol": text(line["symbol"]) or None,
                "amount": abs(parse_number(line["montant"])),
                "price": None if is_empty(line["prix d'achat"]) else abs(parse_number(line["prix d'achat"])),
                "fee": 0.0 if is_empty(line["frais"]) else abs(parse_number(line["frais"])),
                "currency": text(line["devise"]).upper() or "EUR",
            }
            check(row)
            if kind in TRADES:
                row["shares"] = row["amount"] / row["price"]
            rows.append(row)
        except ValueError as error:
            rejected.append({"line": position, "reason": str(error)})
    return {"rows": rows, "rejected": rejected, "ignored": {}}


def check(row: Row) -> None:
    """Règles communes à la saisie et à l'import."""
    if not row["amount"] or row["amount"] <= 0:
        raise ValueError("le montant doit être supérieur à zéro")
    if row["type"] in WITH_STOCK and not (row.get("symbol") or row.get("ticker")):
        raise ValueError("il manque le titre")
    if row["type"] in TRADES and not (row.get("price") and row["price"] > 0):
        raise ValueError("il manque le prix d'une part")
    if (row.get("fee") or 0) < 0:
        raise ValueError("les frais ne peuvent pas être négatifs")


# ---------------------------------------------------------------------- mise en forme pour un placement


def to_portfolio(
    db: StockDB, rows: list[Row], currency: str, existing: list[Row], find: FindTicker
) -> tuple[list[Row], dict[str, int]]:
    """
    Prépare les lignes d'un placement : titres retrouvés, montants dans sa devise, parts vérifiées.

    Chaque ligne reçoit un `status` (new, known ou error) et parfois un `warning`. Renvoie aussi les lignes sans
    mouvement (divisions d'actions, déjà comprises dans les cours), avec leur nombre.
    """
    known_ids = {reference for row in existing for reference in (row.get("reference") or "").split()}
    remaining = [key(row) for row in existing if not row.get("reference")]
    names, warned, result, ignored = {}, set(), [], {}
    daily = _daily_totals(rows)
    holdings = Holdings(db, existing)
    # Dans une même journée, les titres reçus et achetés passent avant les ventes
    for source in sorted(rows, key=lambda row: (row["date"], row["type"] in ("sell", "removed"))):
        row = {
            "price": None,
            "comment": "",
            "reference": None,
            "warning": "",
            "status": "new",
            "shares": None,
            **source,
        }
        row["ticker"] = None
        if row["symbol"] and row["type"] not in ("deposit", "withdrawal", "interest"):
            if row["symbol"] not in names:
                names[row["symbol"]] = find(row["symbol"], row.get("name") or "")
            row["ticker"], warning = names[row["symbol"]]
            if warning and row["ticker"] not in warned:
                warned.add(row["ticker"])
                row["warning"] = warning
        rate = db.rate(row["currency"], currency, row["date"])
        if rate is None:
            row.update(status="error", warning=f"taux de change {row['currency']} vers {currency} inconnu")
            result.append(row)
            continue
        row["amount"], row["fee"] = round(row["amount"] * rate, 2), round(row["fee"] * rate, 2)
        if row["type"] in TRADES:
            row["price"] = row["amount"] / row["shares"]

        already = row["reference"] in known_ids if row["reference"] else False
        if row["type"] in ("split", "bonus", "received", "removed"):
            if already:
                result.append({**row, "type": "buy", "status": "known"})
                continue
            made, reason = _corporate(db, row, currency, holdings)
            if reason:
                ignored[reason] = ignored.get(reason, 0) + 1
            for part in made:
                if part["status"] != "error":
                    part["status"] = _status(part, remaining)
                if part["status"] == "new" and part["type"] in TRADES:
                    holdings.apply(part)
                result.append(part)
            continue
        row["status"] = "known" if already else _status(row, remaining)
        if row["status"] == "new" and _summed(row, daily, remaining):
            row["status"] = "known"
        if row["status"] == "new":
            holdings.check(row)
        result.append(row)
    return _group_orders(result), ignored


def key(row: Row) -> tuple:
    """Reconnaît une transaction enregistrée sans l'identifiant du courtier."""
    return row["date"][:10], row["type"], row.get("ticker"), round(row["amount"], 2)


def _status(row: Row, remaining: list[tuple]) -> str:
    if key(row) in remaining:
        remaining.remove(key(row))
        return "known"
    return "new"


def _daily_totals(rows: list[Row]) -> dict[tuple, Row]:
    """Ordres et dividendes d'un même titre le même jour : les anciennes versions n'en faisaient qu'une ligne."""
    totals: dict[tuple, Row] = {}
    for row in rows:
        if row["type"] in WITH_STOCK:
            total = totals.setdefault(
                (row["date"], row["type"], row["symbol"]), {"amount": 0.0, "count": 0, "known": None}
            )
            total["amount"] += row["amount"]
            total["count"] += 1
    return totals


def _summed(row: Row, daily: dict[tuple, Row], remaining: list[tuple]) -> bool:
    total = daily.get((row["date"], row["type"], row["symbol"]))
    if not total or total["count"] < 2:
        return False
    if total["known"] is None:
        found = _status({**row, "amount": total["amount"]}, remaining) == "known"
        total["known"] = found
    return total["known"]


class Holdings:
    """Parts détenues au fil du temps, comptées en parts d'aujourd'hui comme le font les cours."""

    def __init__(self, db: StockDB, existing: list[Row]) -> None:
        self._db = db
        self._splits: dict[str, pd.Series] = {}
        self._moves: dict[str, list[tuple[str, float]]] = {}
        for row in existing:
            if row["type"] in TRADES and row["shares"]:
                self.apply(row)

    def splits(self, ticker: str) -> pd.Series:
        if ticker not in self._splits:
            self._splits[ticker] = self._db.splits(ticker)
        return self._splits[ticker]

    def factor(self, ticker: str, day: str) -> float:
        splits = self.splits(ticker)
        return float(splits[splits.index > pd.Timestamp(day)].prod()) if len(splits) else 1.0

    def split_near(self, ticker: str, day: str) -> bool:
        return any(
            abs((when.date() - date.fromisoformat(day)).days) <= SPLIT_DAYS for when in self.splits(ticker).index
        )

    def held(self, ticker: str, day: str) -> float:
        return max(0.0, sum(quantity for when, quantity in self._moves.get(ticker, []) if when <= day))

    def apply(self, row: Row) -> None:
        quantity = row["shares"] * self.factor(row["ticker"], row["date"])
        self._moves.setdefault(row["ticker"], []).append((row["date"], quantity if row["type"] == "buy" else -quantity))

    def check(self, row: Row) -> None:
        """Signale une vente qui dépasse les parts détenues, puis l'enregistre."""
        if row["type"] not in TRADES:
            return
        if row["type"] == "sell":
            factor = self.factor(row["ticker"], row["date"])
            held = self.held(row["ticker"], row["date"]) / factor
            if held <= ROUNDING and row["shares"] > ROUNDING:
                row.update(status="error", warning="vente d'un titre que vous ne déteniez pas ce jour-là")
                return
            if row["shares"] - held > ROUNDING:
                row["warning"] = f"Le fichier ne contient que {held:.4g} parts achetées avant cette vente"
        self.apply(row)


def _corporate(db: StockDB, row: Row, currency: str, holdings: Holdings) -> tuple[list[Row], str | None]:
    """Opérations sur titres. Les mouvements créés ne changent pas l'argent disponible."""
    kind, ticker, day = row["type"], row["ticker"], row["date"]
    if kind in ("split", "bonus") and holdings.split_near(ticker, day):
        return [], "Divisions d'actions, déjà comprises dans les cours"
    if kind == "split":
        warning = "Division d'actions inconnue de Yahoo Finance : vérifiez le nombre de parts"
        return [{**row, "type": "buy", "status": "error", "warning": warning}], None
    price = db.rate_of(ticker, currency, day)
    amount = round(row["shares"] * price, 4) if price else 0.0
    base = {**row, "amount": amount, "fee": 0.0, "price": amount / row["shares"] if amount else WORTHLESS}
    money = {**base, "ticker": None, "price": None, "shares": None}
    if kind == "removed":
        note = "Titres retirés par le courtier"
        made = [{**base, "type": "sell", "comment": note}, {**money, "type": "withdrawal", "comment": note}]
    elif kind == "bonus":
        note = "Actions gratuites"
        made = [{**money, "type": "interest", "comment": note}, {**base, "type": "buy", "comment": note}]
    else:
        note = "Titres reçus lors d'une scission"
        made = [{**money, "type": "deposit", "comment": note}, {**base, "type": "buy", "comment": note}]
    return [part for part in made if part["type"] in TRADES or part["amount"] > 0], None


def _group_orders(rows: list[Row]) -> list[Row]:
    """Un ordre exécuté en plusieurs fois (même jour, titre, sens et prix) ne fait qu'une ligne."""
    result: list[Row] = []
    first: dict[tuple, Row] = {}
    for row in rows:
        same = (row["date"], row["type"], row["ticker"], row.get("order_price"))
        if row["status"] != "new" or row["type"] not in TRADES or not row.get("order_price") or row["comment"]:
            result.append(row)
        elif same not in first:
            first[same] = {**row, "orders": 1}
            result.append(first[same])
        else:
            order = first[same]
            order["orders"] += 1
            for column in ("shares", "amount", "fee"):
                order[column] = round(order[column] + row[column], 10)
            order["price"] = order["amount"] / order["shares"]
            order["reference"] = " ".join(filter(None, (order["reference"], row["reference"]))) or None
            order["warning"] = order["warning"] or row["warning"]
    for order in first.values():
        if order["orders"] > 1:
            order["comment"] = f"{order['orders']} ordres regroupés"
    return result
