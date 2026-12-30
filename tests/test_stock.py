import sqlite3

import pandas as pd
import pytest

from accounts.stock.stock_db import StockDB
from accounts.stock.tracker import PortfolioTracker


def tracker(transactions, prices, splits=None, benchmark=None):
    """`prices` : cours quotidiens à partir du 1er janvier 2026 (un jeudi)."""
    index = pd.date_range("2026-01-01", periods=len(next(iter(prices.values()))), freq="D")
    frame = pd.DataFrame(transactions).reindex(columns=["date", "type", "ticker", "amount", "fee", "price"])
    frame["shares"] = frame["amount"] / frame["price"]
    bench = None if benchmark is None else pd.Series(benchmark, index=index, dtype=float)
    return PortfolioTracker(frame, pd.DataFrame(prices, index=index, dtype=float), splits, bench)


def tx(day, kind, amount, price=None, ticker="A", fee=0):
    ticker = ticker if kind in ("buy", "sell", "dividend") else None
    return {"date": f"2026-01-{day:02d}", "type": kind, "ticker": ticker, "amount": amount, "price": price, "fee": fee}


def test_partial_sale_only_counts_the_cost_of_what_is_sold():
    # 100 parts à 10 €, on en vend 50 à 14 € : gain réalisé 200 €, et 200 € latents
    t = tracker([tx(1, "buy", 1000, 10), tx(3, "sell", 700, 14)], {"A": [10, 10, 14, 14]})
    assert t.portfolio_realized_gain.iloc[-1] == pytest.approx(200)
    assert t.ticker_investments["A"].iloc[-1] == pytest.approx(500)
    assert t.portfolio_total_gains.iloc[-1] == pytest.approx(400)
    assert t.portfolio_pct.iloc[-1] == pytest.approx(40)


def test_fees_are_taken_from_cash_once():
    t = tracker(
        [tx(1, "deposit", 1000), tx(1, "buy", 500, 10, fee=2), tx(2, "sell", 100, 10, fee=1), tx(3, "withdrawal", 50)],
        {"A": [10, 10, 10]},
    )
    assert t.portfolio_cash.tolist() == [498, 597, 547]


def test_split_does_not_create_a_gain():
    # Division par 2 le 3 janvier : Yahoo donne des cours déjà ajustés (10 € devient 5 €)
    splits = {"A": pd.Series([2.0], index=[pd.Timestamp("2026-01-03")])}
    t = tracker([tx(1, "buy", 1000, 10), tx(4, "sell", 500, 5)], {"A": [5, 5, 5, 5]}, splits)
    assert t.ticker_shares["A"].tolist() == [200, 200, 200, 100]
    assert t.portfolio_total_gains.tolist() == pytest.approx([0, 0, 0, 0])


def test_money_reused_after_a_sale_is_not_counted_twice():
    t = tracker([tx(1, "buy", 1000, 10), tx(2, "sell", 1200, 12), tx(3, "buy", 1200, 12)], {"A": [10, 12, 12]})
    assert t.initial_invested_amount == 1000
    assert t.portfolio_pct.iloc[-1] == pytest.approx(20)


def test_same_investment_in_the_index_gives_the_same_gain():
    prices = [100, 104, 99, 120]
    t = tracker([tx(1, "buy", 1000, 100), tx(3, "sell", 300, 99)], {"A": prices}, benchmark=prices)
    assert t.benchmark_gains.tolist() == pytest.approx(t.portfolio_total_gains.tolist())


def test_buying_is_not_a_return():
    t = tracker([tx(1, "buy", 100, 10), tx(6, "buy", 900, 10)], {"A": [10] * 8})
    assert t.volatility_portfolio == 0
    assert (t.portfolio_daily_returns.abs() < 1e-12).all()


def test_portfolio_through_the_app(demo):
    chart = demo("stock_chart", None)
    summary, rows = chart["summary"], demo("transactions")
    flows = {k: sum(r["amount"] for r in rows if r["type"] == k) for k in ("deposit", "buy", "sell", "dividend")}
    fees = sum(r["fee"] for r in rows)
    assert summary["cash"] == pytest.approx(flows["deposit"] + flows["sell"] + flows["dividend"] - flows["buy"] - fees)
    assert summary["value"] == pytest.approx(sum(t["value"] for t in chart["tickers"]) + summary["cash"], abs=0.01)
    assert chart["missing"] == []
    lengths = {len(chart[key]) for key in ("gross", "values", "deposits", "gains", "benchmark_pct", "dividends")}
    assert len(lengths) == 1


def test_wealth_adds_up(demo):
    wealth, state = demo("wealth_chart"), demo("state")
    expected = sum(a["balance"] for a in state["accounts"]) + state["portfolios"][0]["value"]
    assert wealth["total"][-1] == pytest.approx(expected, abs=0.05)
    assert sum(year["gain"] for year in wealth["years"]) == pytest.approx(
        wealth["total"][-1] - wealth["total"][0], abs=0.1
    )


def test_manual_entry_edit_and_undo(demo):
    portfolio = demo("state")["portfolios"][0]["id"]
    values = {
        "portfolio_id": portfolio, "type": "buy", "date": "2026-12-01", "ticker": "MONDE.PA",
        "amount": 500, "price": 100, "fee": 1, "comment": "",
    }  # fmt: skip
    before = demo("transactions")
    new_id = demo("transaction_save", None, values)
    assert next(r for r in demo("transactions") if r["id"] == new_id)["shares"] == pytest.approx(5)
    demo("undo")
    assert demo("transactions") == before
    assert "prix" in demo.error("transaction_save", None, {**values, "price": 0})
    assert "montant" in demo.error("transaction_save", None, {**values, "amount": -1})


def test_two_deposits_the_same_day_stay_two(app):
    portfolio = app("account_create", "stock", "PEA", "EUR", 0)
    values = {
        "portfolio_id": portfolio,
        "type": "deposit",
        "date": "2026-12-01",
        "ticker": None,
        "amount": 100,
        "price": 0,
        "fee": 0,
        "comment": "",
    }  # noqa: E501
    app("transaction_save", None, values)
    app("transaction_save", None, values)
    assert [r["amount"] for r in app("transactions")] == [100, 100]


def test_title_without_prices_uses_the_purchase_price(app):
    portfolio = app("account_create", "stock", "PEA", "EUR", 0)
    app.api._stock.save_stock({"ticker": "RARE", "name": "Rare", "currency": "EUR"})
    app(
        "transaction_save",
        None,
        {
            "portfolio_id": portfolio,
            "type": "buy",
            "date": "2026-12-01",
            "ticker": "RARE",
            "amount": 100,
            "price": 10,
            "fee": 0,
            "comment": "",
        },
    )  # noqa: E501
    chart = app("stock_chart", portfolio)
    assert chart["missing"] == ["Rare"] and chart["summary"]["value"] == 100
    assert chart["summary"]["benchmark_gain"] is None


def test_currency_conversion(demo):
    stock = demo.api._stock
    rate = stock.rate("USD", "EUR", "2026-06-15")
    assert rate == pytest.approx(1 / stock.rate("EUR", "USD", "2026-06-15"))
    energy = next(t for t in demo("stock_chart", None)["tickers"] if t["ticker"] == "ENERGIE")
    dollars, last = stock.prices("ENERGIE").iloc[-1], stock.prices("EURUSD=X").iloc[-1]
    assert energy["prices"][-1] == pytest.approx(dollars / last, abs=0.001)


def test_old_trade_republic_fees_are_repaired_once(tmp_path):
    path = tmp_path / "stock.db"
    StockDB(path)
    conn = sqlite3.connect(path)
    conn.executescript("""
        PRAGMA user_version = 0;
        INSERT INTO portfolio (id, name, currency) VALUES (1, 'P', 'EUR');
        INSERT INTO portfolio_transaction (portfolio_id, type, date, original_amount, original_price, amount, price, fee)
            VALUES (1, 'buy', '2026-01-01', 500, 10, 501, 10, 1), (1, 'buy', '2026-01-02', 300, 10, 300, 10, 1);
    """)
    conn.commit()
    conn.close()
    for _ in range(2):
        assert [row["amount"] for row in StockDB(path).transactions()] == [500, 300]
