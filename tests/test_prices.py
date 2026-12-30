"""Yahoo Finance est remplacé par un faux : les tests ne vont jamais sur Internet."""

import sys
import types

import pandas as pd
import pytest

from accounts.stock import prices
from accounts.stock.stock_db import StockDB
from errors import UserError


class FakeTicker:
    calls = []
    broken = set()

    def __init__(self, ticker):
        self.ticker = ticker
        self.info = {"longName": f"Société {ticker}"}
        self.history_metadata = {"currency": "GBp" if ticker.endswith(".L") else "EUR"}

    def history(self, **options):
        FakeTicker.calls.append((self.ticker, options))
        if self.ticker in self.broken:
            raise ConnectionError
        index = pd.date_range("2026-12-01", periods=3, tz="Europe/Paris")
        return pd.DataFrame(
            {"Close": [100.0, 101.0, None], "Dividends": [0, 2.0, 0], "Stock Splits": [0, 0, 2.0]}, index=index
        )


@pytest.fixture
def db(tmp_path, monkeypatch):
    FakeTicker.calls, FakeTicker.broken = [], set()
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=FakeTicker))
    return StockDB(tmp_path / "stock.db")


def test_add_stock_saves_prices_splits_and_name(db):
    prices.add_stock(db, "ABC.PA", "FR0000000000")
    assert db.prices("ABC.PA").tolist() == [100, 101]
    assert db.splits("ABC.PA").tolist() == [2]
    assert db.ticker_by_isin("FR0000000000") == "ABC.PA"


def test_london_prices_in_pence_become_pounds(db):
    prices.add_stock(db, "XYZ.L")
    assert db.stock_currency("XYZ.L") == "GBP"
    assert db.prices("XYZ.L").iloc[0] == pytest.approx(1)


def test_refresh_resumes_and_survives_a_failure(db):
    prices.add_stock(db, "ABC.PA")
    FakeTicker.calls, FakeTicker.broken = [], {"^GSPC"}
    assert prices.refresh(db) == ["^GSPC"]
    assert dict(FakeTicker.calls)["ABC.PA"]["start"] == "2026-11-28"
    assert not db.prices("^FCHI").empty


def test_offline_message_is_clear(db):
    FakeTicker.broken = {"ABC.PA"}
    with pytest.raises(UserError, match="connexion Internet"):
        prices.add_stock(db, "ABC.PA")
    assert "ABC.PA" not in db.known_tickers()


def test_only_used_currencies_are_downloaded(db):
    prices.refresh(db, {"VND"})
    pairs = {ticker for ticker, _ in FakeTicker.calls if ticker.endswith("=X")}
    assert pairs == {"EURUSD=X", "EURVND=X"}


def test_rate_goes_through_the_dollar_when_missing(db, monkeypatch):
    real = FakeTicker.history

    def history(self, **options):
        frame = real(self, **options)
        return {"EURVND=X": frame.iloc[:0], "VND=X": frame.assign(Close=25_000.0)}.get(self.ticker, frame * 1.0)

    monkeypatch.setattr(FakeTicker, "history", history)
    prices.add_currency(db, "VND")
    assert db.rate("EUR", "VND", "2026-12-01") == pytest.approx(2_500_000)
    assert db.rate("VND", "EUR", "2026-12-01") == pytest.approx(1 / 2_500_000)


def test_currency_without_rate_is_refused(app, monkeypatch):
    FakeTicker.broken = {"EURVND=X"}
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=FakeTicker))
    assert "connexion Internet" in app.error("account_create", "bank", "Hanoï", "VND", 1_000_000)
    assert "connexion Internet" in app.error("settings_save", {"currency": "VND"})
    assert app("state")["accounts"] == [] and app("state")["settings"]["currency"] == "EUR"
    FakeTicker.broken = set()
    app("account_create", "bank", "Hanoï", "VND", 1_000_000)
    app("settings_save", {"currency": "VND"})
    assert app("state")["settings"]["currency"] == "VND"


def test_every_page_works_in_dongs(demo):
    stock = demo.api._stock
    euros = demo("wealth_chart"), demo("stock_chart", None)
    stock.save_stock({"ticker": "EURVND=X", "name": "Euro / VND", "currency": "VND"})
    stock.save_history("EURVND=X", [("2020-01-01", 30_000.0)])
    demo("settings_save", {"currency": "VND"})
    dongs = demo("wealth_chart"), demo("stock_chart", None)
    assert dongs[0]["total"][-1] == pytest.approx(euros[0]["total"][-1] * 30_000, rel=0.02)
    assert dongs[1]["summary"]["value"] == pytest.approx(euros[1]["summary"]["value"] * 30_000, rel=0.02)
    assert demo("bank_chart")["currency"] == "VND"
    for kind in ("wealth", "stock"):
        assert demo("report", kind, None, None, "xlsx") and demo("report", kind, None, None, "html")
