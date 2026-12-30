"""Calculs de performance d'un portefeuille. Aucun accès à la base ni à Internet."""

from functools import cached_property

import numpy as np
import pandas as pd

TRADING_DAYS = 252
RISK_FREE_RATE = 0.02
DUST = 1e-3  # en dessous, on considère que la position est soldée


class PortfolioTracker:
    """
    Suit un portefeuille jour par jour.

    - `transactions` : colonnes date, type, ticker, amount, fee, price, shares, dans l'ordre chronologique ;
      les frais ne sont pas compris dans `amount`.
    - `prices` : cours quotidiens (une colonne par titre), déjà ajustés des divisions d'actions.
    - `splits` : pour chaque titre, les ratios de division par date.
    - `benchmark` : cours quotidiens de l'indice, ou None s'il est inconnu.
    """

    def __init__(
        self,
        transactions: pd.DataFrame,
        prices: pd.DataFrame,
        splits: dict[str, pd.Series] | None = None,
        benchmark: pd.Series | None = None,
    ) -> None:
        tx = transactions.copy()
        tx["date"] = pd.to_datetime(tx["date"])
        tx["fee"] = tx["fee"].fillna(0.0).astype(float).abs()
        tx["amount"] = tx["amount"].fillna(0.0).astype(float).abs()
        self.transactions = tx
        self.ticker_prices = prices
        self.index = prices.index
        self._splits = splits or {}
        self.benchmark_prices = None if benchmark is None or benchmark.empty else benchmark
        self._walk_positions()

    # ------------------------------------------------------------------ positions

    def _walk_positions(self) -> None:
        """Déroule achats, ventes et divisions titre par titre, au prix de revient moyen."""
        columns = self.ticker_prices.columns
        shares = pd.DataFrame(0.0, index=self.index, columns=columns)
        invested = pd.DataFrame(0.0, index=self.index, columns=columns)
        realized = pd.Series(0.0, index=self.index)

        trades = self.transactions[self.transactions["type"].isin(["buy", "sell"])]
        for ticker, rows in trades.groupby("ticker"):
            splits = self._splits.get(ticker, pd.Series(dtype=float, index=pd.DatetimeIndex([])))
            held = cost = 0.0  # en nombre d'actions d'aujourd'hui
            held_by_day, cost_by_day = {}, {}

            for _, row in rows.iterrows():
                # Le cours est ajusté des divisions : on ajuste aussi la quantité achetée avant elles
                quantity = abs(float(row["shares"])) * splits[splits.index > row["date"]].prod()
                if row["type"] == "buy":
                    held += quantity
                    cost += row["amount"] + row["fee"]
                else:
                    sold = min(quantity, held)
                    sold_cost = cost * sold / held if held > 0 else 0.0
                    realized.loc[row["date"]] += row["amount"] - row["fee"] - sold_cost
                    held, cost = held - sold, cost - sold_cost
                    if held < DUST:
                        held = cost = 0.0
                held_by_day[row["date"]], cost_by_day[row["date"]] = held, cost

            shares[ticker] = pd.Series(held_by_day).reindex(self.index).ffill().fillna(0.0)
            invested[ticker] = pd.Series(cost_by_day).reindex(self.index).ffill().fillna(0.0)

        self.ticker_shares = shares
        self.ticker_investments = invested
        self.portfolio_realized_gain = realized.cumsum()

    @cached_property
    def ticker_values(self) -> pd.DataFrame:
        return self.ticker_shares * self.ticker_prices

    @cached_property
    def portfolio_values(self) -> pd.Series:
        return self.ticker_values.sum(axis=1)

    @cached_property
    def ticker_latent_gains(self) -> pd.DataFrame:
        return self.ticker_values - self.ticker_investments

    @cached_property
    def ticker_latent_gains_pct(self) -> pd.DataFrame:
        return (self.ticker_latent_gains / self.ticker_investments.replace(0, np.nan) * 100).fillna(0.0)

    @cached_property
    def portfolio_latent_gain(self) -> pd.Series:
        return self.ticker_latent_gains.sum(axis=1)

    @cached_property
    def portfolio_total_gains(self) -> pd.Series:
        """Plus-value latente et réalisée, hors dividendes."""
        return self.portfolio_latent_gain + self.portfolio_realized_gain

    # ------------------------------------------------------------------ argent

    def _by_day(self, values: pd.Series, dates: pd.Series) -> pd.Series:
        return values.groupby(dates).sum().reindex(self.index, fill_value=0.0)

    @cached_property
    def portfolio_cash(self) -> pd.Series:
        """Argent disponible : ce qui est entré, moins ce qui est sorti, frais compris."""
        tx = self.transactions
        incoming = tx["type"].isin(["sell", "dividend", "interest", "deposit"])
        flows = tx["amount"].where(incoming, -tx["amount"]) - tx["fee"]
        return self._by_day(flows, tx["date"]).cumsum()

    @cached_property
    def portfolio_deposit(self) -> pd.Series:
        deposits = self.transactions[self.transactions["type"] == "deposit"]
        return self._by_day(deposits["amount"], deposits["date"]).cumsum()

    @cached_property
    def portfolio_gross_value(self) -> pd.Series:
        return self.portfolio_values + self.portfolio_cash

    @cached_property
    def ticker_dividends(self) -> pd.DataFrame:
        """Dividendes nets cumulés par titre."""
        result = pd.DataFrame(0.0, index=self.index, columns=self.ticker_prices.columns)
        dividends = self.transactions[self.transactions["type"] == "dividend"]
        for ticker, rows in dividends.groupby("ticker"):
            result[ticker] = self._by_day(rows["amount"] - rows["fee"], rows["date"]).cumsum()
        return result

    @cached_property
    def portfolio_dividends(self) -> pd.Series:
        return self.ticker_dividends.sum(axis=1)

    @cached_property
    def initial_invested_amount(self) -> float:
        """Argent réellement mis dans les titres : ce qui vient d'une vente précédente ne compte pas deux fois."""
        available = own_money = 0.0
        for _, row in self.transactions.iterrows():
            if row["type"] == "sell":
                available += row["amount"] - row["fee"]
            elif row["type"] == "buy":
                total = row["amount"] + row["fee"]
                own_money += max(0.0, total - available)
                available = max(0.0, available - total)
        return own_money

    # ------------------------------------------------------------------ performance

    def _in_percent(self, gains: pd.Series) -> pd.Series:
        base = self.initial_invested_amount
        return gains * 100 / base if base > 0 else gains * 0.0

    @cached_property
    def portfolio_pct(self) -> pd.Series:
        return self._in_percent(self.portfolio_total_gains)

    @cached_property
    def benchmark_gains(self) -> pd.Series | None:
        """Gains si les mêmes sommes avaient été placées sur l'indice aux mêmes dates."""
        if self.benchmark_prices is None:
            return None
        prices = self.benchmark_prices.reindex(self.index).ffill().bfill()
        held = cost = 0.0
        held_by_day, cost_by_day = {}, {}
        realized = pd.Series(0.0, index=self.index)
        for _, row in self.transactions[self.transactions["type"].isin(["buy", "sell"])].iterrows():
            price = prices.loc[row["date"]]
            if row["type"] == "buy":
                total = row["amount"] + row["fee"]
                held, cost = held + total / price, cost + total
            else:
                # Si l'indice a fait moins bien, on ne peut pas retirer plus que ce qu'il vaut
                sold = min((row["amount"] - row["fee"]) / price, held)
                sold_cost = cost * sold / held if held > 0 else 0.0
                realized.loc[row["date"]] += sold * price - sold_cost
                held, cost = held - sold, cost - sold_cost
                if held < DUST:
                    held = cost = 0.0
            held_by_day[row["date"]], cost_by_day[row["date"]] = held, cost
        shares = pd.Series(held_by_day, dtype=float).reindex(self.index).ffill().fillna(0.0)
        invested = pd.Series(cost_by_day, dtype=float).reindex(self.index).ffill().fillna(0.0)
        return shares * prices - invested + realized.cumsum()

    @cached_property
    def benchmark_pct(self) -> pd.Series | None:
        return None if self.benchmark_gains is None else self._in_percent(self.benchmark_gains)

    @cached_property
    def portfolio_monthly_returns(self) -> pd.Series:
        """Rendement de chaque mois : gain du mois rapporté au capital investi et aux versements du mois."""
        gains = self.portfolio_total_gains.resample("ME").last()
        invested = self.ticker_investments.sum(axis=1).resample("ME").last()
        flows = self.transactions[self.transactions["type"].isin(["deposit", "withdrawal"])]
        signed = flows["amount"].where(flows["type"] == "deposit", -flows["amount"])
        monthly_flows = self._by_day(signed, flows["date"]).resample("ME").sum()
        base = invested.shift(1).fillna(0.0) + monthly_flows.clip(lower=0.0)
        gain = gains - gains.shift(1).fillna(0.0)
        return (gain / base.where(base > 0) * 100).fillna(0.0)

    @cached_property
    def portfolio_repartition(self) -> dict[str, float]:
        last = self.ticker_values.iloc[-1]
        last = last[last > 0].sort_values(ascending=False)
        return (last / last.sum() * 100).round(2).to_dict()

    # ------------------------------------------------------------------ risque

    @cached_property
    def portfolio_daily_returns(self) -> pd.Series:
        """Rendement des jours ouvrés, achats et ventes neutralisés."""
        trades = self.transactions[self.transactions["type"].isin(["buy", "sell"])]
        flows = (trades["amount"] + trades["fee"]).where(trades["type"] == "buy", trades["fee"] - trades["amount"])
        previous = self.portfolio_values.shift(1)
        change = (self.portfolio_values - self._by_day(flows, trades["date"])) / previous.where(previous > 0) - 1
        # Le week-end, les cours ne bougent pas : le compter ferait paraître le portefeuille plus calme
        return change[self.index.day_of_week < 5].replace([np.inf, -np.inf], np.nan).dropna()

    @cached_property
    def volatility_portfolio(self) -> float:
        returns = self.portfolio_daily_returns
        return round(float(returns.std() * np.sqrt(TRADING_DAYS) * 100), 2) if len(returns) > 1 else 0.0

    def _risk_ratio(self, deviation: float) -> float:
        excess = self.portfolio_daily_returns.mean() - ((1 + RISK_FREE_RATE) ** (1 / TRADING_DAYS) - 1)
        return round(float(excess / deviation * np.sqrt(TRADING_DAYS)), 2) if deviation > 0 else 0.0

    @cached_property
    def sharpe_ratio(self) -> float:
        return self._risk_ratio(self.portfolio_daily_returns.std()) if len(self.portfolio_daily_returns) > 1 else 0.0

    @cached_property
    def sortino_ratio(self) -> float:
        """Comme Sharpe, mais seules les baisses comptent comme un risque."""
        returns = self.portfolio_daily_returns
        if len(returns) < 2:
            return 0.0
        below = (returns - ((1 + RISK_FREE_RATE) ** (1 / TRADING_DAYS) - 1)).clip(upper=0.0)
        return self._risk_ratio(float(np.sqrt((below**2).mean())))

    @cached_property
    def correlation(self) -> pd.DataFrame:
        """Corrélation des variations quotidiennes des titres encore détenus."""
        active = list(self.portfolio_repartition)
        if not active:
            return pd.DataFrame()
        prices = self.ticker_prices.loc[self.index.day_of_week < 5, active]
        return prices.pct_change().corr().round(2).fillna(0.0)

    @cached_property
    def weighted_average_correlation(self) -> float:
        corr = self.correlation
        if len(corr) < 2:
            return 0.0
        values = self.ticker_values.iloc[-1][corr.columns]
        weights = np.outer(values / values.sum(), values / values.sum())
        mask = ~np.eye(len(corr), dtype=bool)
        return round(float((corr.values[mask] * weights[mask]).sum() / weights[mask].sum()), 2)
