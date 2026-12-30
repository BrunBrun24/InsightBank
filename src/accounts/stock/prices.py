"""Seul module qui va sur Internet : cours, titres et taux de change, via Yahoo Finance."""

import re
from datetime import date, timedelta
from typing import Any

import pandas as pd

from accounts.stock.stock_db import StockDB
from config import BENCHMARKS
from errors import UserError

OFFLINE = "Yahoo Finance ne répond pas. Vérifiez votre connexion Internet, puis réessayez."


class UnknownStock(UserError):
    """Yahoo Finance ne connaît pas ce titre."""


def _yfinance():  # chargé seulement au besoin : son import est long
    import yfinance

    return yfinance


def _pence(ticker: str, currency: str | None) -> tuple[str, float]:
    """Londres cote souvent en pence : on ramène tout en livres."""
    if currency in ("GBp", "GBX"):
        return "GBP", 0.01
    return (currency or "EUR").upper()[:3], 1.0


def search(text: str) -> list[dict[str, str]]:
    """Cherche un titre par nom, ticker ou ISIN."""
    try:
        quotes = _yfinance().Search(text, max_results=10).quotes
    except Exception as error:
        raise UserError(OFFLINE) from error
    return [
        {
            "ticker": quote["symbol"],
            "name": quote.get("longname") or quote.get("shortname") or quote["symbol"],
            "place": quote.get("exchDisp") or quote.get("exchange") or "",
        }
        for quote in quotes
        if quote.get("symbol")
    ]


def is_isin(symbol: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", symbol))


def find_stock(db: StockDB, symbol: str, name: str = "") -> tuple[str, str]:
    """
    Titre d'un import, enregistré avec ses cours s'il est nouveau. Renvoie son ticker et un éventuel avertissement.

    Cherche par code, puis par nom : Yahoo ne connaît pas tous les codes ISIN. Un titre introuvable (radié par
    exemple) est créé sans cours, pour ne pas bloquer le reste du fichier.
    """
    if symbol in db.known_tickers():
        return symbol, ""
    if known := db.ticker_by_isin(symbol):
        return known, ""
    isin = symbol if is_isin(symbol) else None
    found, warning = search(symbol), ""
    # Un titre américain est suivi à New York plutôt que sur une place étrangère
    choice = next((f["ticker"] for f in found if isin and isin.startswith("US") and "." not in f["ticker"]), None)
    choice = choice or (found[0]["ticker"] if found else None)
    plain_name = re.sub(r"\s*\([^)]*\)", "", name).strip()
    if plain_name and (not choice or (isin and isin.startswith("US") and "." in choice)):
        by_name = search(plain_name)
        home = [f["ticker"] for f in by_name if "." not in f["ticker"]] if isin and isin.startswith("US") else []
        better = home[0] if home else by_name[0]["ticker"] if by_name and not choice else None
        if better:
            choice, warning = better, f"« {name} » reconnu par son nom ({better}) : vérifiez que c'est le bon titre"
    if choice:
        try:
            add_stock(db, choice, isin)
            return choice, warning
        except UnknownStock:
            pass
    db.save_stock({"ticker": symbol, "isin": isin, "name": name or symbol, "currency": "EUR"})
    return symbol, f"Aucun cours trouvé pour « {name or symbol} » : il sera compté à votre dernier prix d'achat"


def _history(ticker: str, start: str | None) -> tuple[Any, str | None]:
    handle = _yfinance().Ticker(ticker)
    options = {"start": start} if start else {"period": "max"}
    frame = handle.history(actions=True, auto_adjust=False, **options)
    return frame, (handle.history_metadata or {}).get("currency")


def _save(db: StockDB, ticker: str, frame: Any, factor: float) -> None:
    def column(name: str, minimum: float | None = None) -> list[tuple[str, float]]:
        if name not in frame:
            return []
        values = frame[name].dropna()
        if minimum is not None:
            values = values[values > minimum]
        return [(day.strftime("%Y-%m-%d"), float(value)) for day, value in values.items()]

    db.save_history(
        ticker,
        [(day, value * factor) for day, value in column("Close")],
        column("Stock Splits", 0),
        [(day, value * factor) for day, value in column("Dividends", 0)],
    )


def _rate_history(code: str, start: str | None) -> pd.DataFrame:
    """Valeur d'un euro dans une devise. Si Yahoo n'a pas ce taux, on le calcule en passant par le dollar."""

    def closes(pair: str) -> pd.Series:
        frame, _ = _history(pair, start)
        if frame.empty:
            return pd.Series(dtype=float)
        series = frame["Close"].dropna()
        series.index = series.index.tz_localize(None).normalize()
        return series

    rates = closes(f"EUR{code}=X")
    if rates.empty and code != "USD":
        dollars, others = closes("EURUSD=X"), closes(f"{code}=X")
        if not dollars.empty and not others.empty:
            rates = (others * dollars.reindex(others.index, method="ffill")).dropna()
    return rates.to_frame("Close")


def add_currency(db: StockDB, code: str) -> None:
    """Enregistre le taux d'une devise. Sans lui, un montant en dongs serait compté comme des euros."""
    pair = f"EUR{code}=X"
    if code == "EUR" or not db.prices(pair).empty:
        return
    try:
        frame = _rate_history(code, None)
    except Exception as error:
        raise UserError(OFFLINE) from error
    if frame.empty:
        raise UnknownStock(f"Aucun taux de change trouvé pour cette devise ({code}).")
    db.save_stock({"ticker": pair, "name": f"Euro / {code}", "currency": code})
    _save(db, pair, frame, 1.0)
    db.flush()


def add_stock(db: StockDB, ticker: str, isin: str | None = None) -> None:
    """Enregistre un titre et tout son historique, s'il n'est pas déjà connu."""
    if ticker in db.known_tickers():
        return
    try:
        frame, currency = _history(ticker, None)
        info = _yfinance().Ticker(ticker).info or {}
    except Exception as error:
        raise UserError(OFFLINE) from error
    if frame.empty:
        raise UnknownStock(f"Aucun cours trouvé pour « {ticker} ».")
    currency, factor = _pence(ticker, currency or info.get("currency"))
    add_currency(db, currency)
    db.save_stock(
        {
            "ticker": ticker,
            "isin": isin,
            "name": info.get("longName") or info.get("shortName") or ticker,
            "country": (info.get("country") or "")[:12] or None,
            "currency": currency,
        }
    )
    _save(db, ticker, frame, factor)
    db.flush()


def refresh(db: StockDB, currencies: set[str] = frozenset()) -> list[str]:
    """
    Complète les cours jusqu'à aujourd'hui. Renvoie les titres qui n'ont pas pu être mis à jour.

    `currencies` : devises utilisées ailleurs qu'en bourse. Les taux des autres ne sont pas téléchargés.
    """
    used = {"USD", *currencies, *db.currencies()} - {"EUR"}
    pairs = {f"EUR{code}=X": code for code in sorted(used)}
    for ticker, currency in {**pairs, **dict.fromkeys(BENCHMARKS, "USD")}.items():
        if ticker not in db.known_tickers():
            db.save_stock(
                {
                    "ticker": ticker,
                    "name": BENCHMARKS.get(ticker, f"Euro / {currency}"),
                    "currency": "EUR" if ticker == "^FCHI" else currency,
                }
            )

    failed = []
    for ticker, last in db.last_price_dates().items():
        if is_isin(ticker):
            continue  # titre sans cours, créé par un import
        # On reprend quelques jours en arrière : le dernier cours enregistré pouvait être provisoire
        start = (date.fromisoformat(last[:10]) - timedelta(days=4)).isoformat() if last else None
        try:
            if rate := re.fullmatch(r"EUR([A-Z]{3})=X", ticker):
                frame, currency = _rate_history(rate[1], start), rate[1]
            else:
                frame, currency = _history(ticker, start)
            if frame.empty and last is None:
                failed.append(ticker)
                continue
            _save(db, ticker, frame, _pence(ticker, currency)[1])
        except Exception:
            failed.append(ticker)
    db.flush()
    return failed
