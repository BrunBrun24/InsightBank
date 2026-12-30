"""Patrimoine : comptes bancaires et placements réunis, jour par jour, dans une seule devise."""

from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from accounts.bank.bank_db import BankDB
from accounts.stock.service import build_tracker
from accounts.stock.stock_db import StockDB


def compute_wealth(bank: BankDB, stock: StockDB, currency: str, benchmark: str) -> dict[str, Any] | None:
    """Valeur quotidienne de chaque compte. Les devises sont converties au dernier taux connu."""
    today = date.today().isoformat()
    columns: dict[str, pd.Series] = {}
    opening: dict[str, float] = {}

    daily = bank.daily_amounts()
    for account in bank.accounts():
        rate = stock.rate(account["currency"], currency, today) or 1.0
        rows = daily[daily["account_id"] == account["id"]]
        moves = pd.Series(rows["amount"].values, index=pd.to_datetime(rows["date"]), dtype=float)
        if moves.empty:
            if not account["opening_balance"]:
                continue
            moves = pd.Series([0.0], index=[pd.Timestamp(today)])
        columns[account["name"]] = (moves.cumsum() + account["opening_balance"]) * rate
        opening[account["name"]] = account["opening_balance"] * rate

    for portfolio in stock.portfolios():
        tracker, _ = build_tracker(stock, benchmark, portfolio["id"])
        if tracker is None:
            continue
        rate = stock.rate(portfolio["currency"], currency, today) or 1.0
        # Sans dépôts saisis, l'argent disponible est négatif : il ne doit pas diminuer le patrimoine
        columns[portfolio["name"]] = (tracker.portfolio_values + tracker.portfolio_cash.clip(lower=0)) * rate

    if not columns:
        return None
    start = min(series.index[0] for series in columns.values())
    end = max(pd.Timestamp(today), *(series.index[-1] for series in columns.values()))
    index = pd.date_range(start, end, freq="D")
    accounts = pd.DataFrame({name: series.reindex(index).ffill() for name, series in columns.items()})
    # L'argent déjà là avant le premier relevé n'est pas un gain : on le compte dès le début
    accounts = accounts.fillna({name: value for name, value in opening.items() if value}).round(2)
    total = accounts.sum(axis=1).round(2)
    return {
        "all_accounts_df": accounts,
        "heritage_series": total,
        "account_distribution": _distribution(accounts),
        "yearly_growth": _yearly_growth(total),
    }


def _distribution(accounts: pd.DataFrame) -> dict[str, dict[str, float]]:
    last = accounts.iloc[-1].fillna(0.0)
    total = last.sum()
    return {
        name: {"amount": round(float(amount), 2), "percentage": round(float(amount / total * 100), 2) if total else 0.0}
        for name, amount in last.items()
    }


def _yearly_growth(total: pd.Series) -> pd.DataFrame:
    """Gain de chaque année. La première part du premier jour connu."""
    frame = total.resample("YE").last().to_frame("end_balance")
    before = frame["end_balance"].shift(1)
    before.iloc[0] = total.iloc[0]
    frame["gain_loss"] = (frame["end_balance"] - before).round(2)
    frame["percentage_change"] = (frame["gain_loss"] / before.where(before > 0) * 100).round(2).astype(float)
    frame["percentage_change"] = frame["percentage_change"].replace([np.inf, -np.inf], np.nan)
    frame.index = frame.index.year.astype(str)
    return frame
