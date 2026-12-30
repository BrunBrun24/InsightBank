"""Prépare un `PortfolioTracker` à partir de la base : conversions, cours manquants, calendrier."""

from datetime import date

import pandas as pd

from accounts.stock.stock_db import TRADES, StockDB
from accounts.stock.tracker import PortfolioTracker


def _convert(series: pd.Series, rates: pd.Series) -> pd.Series:
    """Multiplie chaque cours par le taux du jour, ou par le dernier taux connu."""
    if rates.empty:
        return series
    aligned = rates.reindex(rates.index.union(series.index)).ffill().bfill()
    return series * aligned.reindex(series.index)


def build_tracker(
    db: StockDB, benchmark: str, portfolio_id: int | None = None, currency: str = "EUR"
) -> tuple[PortfolioTracker | None, list[str]]:
    """
    Construit le suivi d'un placement (dans sa devise), ou de tous les placements réunis (dans `currency`).

    Renvoie aussi les titres sans cours : ils sont valorisés à leur dernier prix d'achat ou de vente.
    """
    rows = db.transactions(portfolio_id)
    if not rows:
        return None, []
    if portfolio_id is not None:
        currency = db.portfolio(portfolio_id)["currency"]

    tx = pd.DataFrame(rows)
    tx = tx.astype({"amount": float, "price": float, "fee": float, "shares": float})
    for position, row in tx.iterrows():
        if row["currency"] != currency:
            rate = db.rate(row["currency"], currency, row["date"]) or 1.0
            for column in ("amount", "price", "fee"):
                if pd.notna(row[column]):
                    tx.loc[position, column] = row[column] * rate

    start = pd.Timestamp(tx["date"].min())
    end = max(pd.Timestamp(date.today()), pd.Timestamp(tx["date"].max()))
    index = pd.date_range(start, end, freq="D")

    tickers = sorted(tx["ticker"].dropna().unique())
    prices, splits, missing = {}, {}, []
    for ticker in tickers:
        series, splits[ticker] = db.prices(ticker), db.splits(ticker)
        if series.empty:
            trades = tx[(tx["ticker"] == ticker) & tx["type"].isin(TRADES)]
            series = pd.Series(trades["price"].values, index=pd.to_datetime(trades["date"])).groupby(level=0).last()
            missing.append(ticker)
        else:
            stock_currency = db.stock_currency(ticker)
            if stock_currency != currency:
                series = _convert(series, db.rates(stock_currency, currency))
        # On garde le dernier cours connu avant le début, pour ne pas partir de rien un jour férié
        prices[ticker] = series.reindex(series.index.union(index)).ffill().bfill().reindex(index)

    index_prices = db.prices(benchmark)
    if not index_prices.empty:
        benchmark_currency = db.stock_currency(benchmark) or "USD"
        if benchmark_currency != currency:
            index_prices = _convert(index_prices, db.rates(benchmark_currency, currency))
        index_prices = index_prices.reindex(index_prices.index.union(index)).ffill().bfill().reindex(index)

    frame = pd.DataFrame(prices, index=index, columns=tickers, dtype=float)
    return PortfolioTracker(tx, frame, splits, index_prices), missing
