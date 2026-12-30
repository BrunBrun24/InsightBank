"""Placements, transactions, titres et cours."""

import sqlite3

import pandas as pd

from accounts.database import Database, Row
from errors import UserError

TRADES = ("buy", "sell")
WITH_STOCK = ("buy", "sell", "dividend")
SCHEMA_VERSION = 3


class StockDB(Database):
    """Accès aux données boursières. Cette classe ne va jamais sur Internet : voir `prices.py`."""

    SCHEMA = """
        CREATE TABLE IF NOT EXISTS stock (
            ticker       VARCHAR(12) PRIMARY KEY,
            isin         VARCHAR(12),
            company_name VARCHAR(100) NOT NULL,
            country      VARCHAR(12),
            currency     CHAR(3) NOT NULL,
            CONSTRAINT check_currency_len CHECK (LENGTH(currency) = 3)
        );

        CREATE TABLE IF NOT EXISTS stock_price (
            ticker      VARCHAR(12) REFERENCES stock(ticker) ON DELETE CASCADE,
            date        DATE NOT NULL,
            close_price NUMERIC(12, 2),
            PRIMARY KEY (ticker, date)
        );

        CREATE TABLE IF NOT EXISTS stock_split (
            ticker VARCHAR(12) REFERENCES stock(ticker) ON DELETE CASCADE,
            date   DATE NOT NULL,
            ratio  FLOAT NOT NULL,
            PRIMARY KEY (ticker, date)
        );

        CREATE TABLE IF NOT EXISTS stock_dividend (
            ticker VARCHAR(12) REFERENCES stock(ticker) ON DELETE CASCADE,
            date   DATE NOT NULL,
            amount NUMERIC(12, 2) NOT NULL,
            PRIMARY KEY (ticker, date)
        );

        CREATE TABLE IF NOT EXISTS portfolio (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            name     VARCHAR(100) NOT NULL,
            currency CHAR(3) NOT NULL,
            amount   NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
            source   TEXT
        );

        CREATE TABLE IF NOT EXISTS portfolio_ticker (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            portfolio_id INT NOT NULL REFERENCES portfolio(id) ON DELETE CASCADE,
            ticker       VARCHAR(12) NOT NULL REFERENCES stock(ticker),
            CONSTRAINT uq_portfolio_ticker UNIQUE (portfolio_id, ticker)
        );

        CREATE TABLE IF NOT EXISTS portfolio_transaction (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            portfolio_id        INT NOT NULL REFERENCES portfolio(id) ON DELETE CASCADE,
            portfolio_ticker_id INT REFERENCES portfolio_ticker(id) ON DELETE CASCADE,
            type                VARCHAR(10) NOT NULL,
            date                DATE NOT NULL,
            fx_rate             NUMERIC(10, 6) DEFAULT 1.0,
            comment             TEXT,
            reference           TEXT, -- identifiants chez le courtier, séparés par des espaces

            -- Montants dans la devise du titre
            original_amount     NUMERIC(12, 2) NOT NULL,
            original_price      NUMERIC(12, 2),
            original_fee        NUMERIC(12, 2) NOT NULL DEFAULT 0,
            shares              NUMERIC(12, 6) GENERATED ALWAYS AS (
                CASE
                    WHEN type IN ('buy', 'sell') AND original_amount IS NOT NULL AND original_price > 0
                    THEN (original_amount * 1.0) / original_price
                    ELSE NULL
                END
            ) STORED,

            -- Montants dans la devise du placement, frais non compris dans `amount`
            amount              NUMERIC(12, 2),
            price               NUMERIC(12, 2),
            fee                 NUMERIC(12, 2) DEFAULT 0,

            CONSTRAINT type_choice CHECK (
                type IN ('buy', 'sell', 'dividend', 'interest', 'deposit', 'withdrawal')
            )
        );

        CREATE TABLE IF NOT EXISTS transaction_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER NOT NULL,
            file_data BLOB NOT NULL,
            file_name TEXT NOT NULL,
            file_type TEXT,
            FOREIGN KEY (transaction_id) REFERENCES portfolio_transaction(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_transaction_portfolio_date ON portfolio_transaction(portfolio_id, date);
    """

    # ------------------------------------------------------------------ évolution du schéma

    def _needs_migration(self, conn: sqlite3.Connection) -> bool:
        return conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION

    def _migrate(self, conn: sqlite3.Connection) -> None:
        # Ces index faisaient additionner deux opérations du même jour, et doubler un fichier importé deux fois
        for index in ("idx_uniq_cash", "idx_uniq_div", "idx_uniq_trade"):
            conn.execute(f"DROP INDEX IF EXISTS {index}")

        # L'ancien import Trade Republic comptait les frais d'achat dans `amount` et dans `fee`
        if conn.execute("PRAGMA user_version").fetchone()[0] < 2:
            self._remove_fees_counted_twice(conn)
        for table, column in (("portfolio", "source"), ("portfolio_transaction", "reference")):
            if column not in {row["name"] for row in conn.execute(f"PRAGMA table_info('{table}')")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _remove_fees_counted_twice(conn: sqlite3.Connection) -> None:
        query = """
            SELECT id, amount, fee, original_amount, COALESCE(NULLIF(fx_rate, 0), 1) AS fx
            FROM portfolio_transaction WHERE type = 'buy' AND fee > 0 AND amount IS NOT NULL
        """
        for row in conn.execute(query).fetchall():
            # Selon l'import, le taux multiplie ou divise : on garde la lecture la plus proche
            without_fee = min(
                (row["original_amount"] / row["fx"], row["original_amount"] * row["fx"]),
                key=lambda base: min(abs(row["amount"] - base), abs(row["amount"] - base - row["fee"])),
            )
            if abs(row["amount"] - without_fee - row["fee"]) + 1e-9 < abs(row["amount"] - without_fee):
                conn.execute(
                    "UPDATE portfolio_transaction SET amount = ROUND(amount - fee, 2) WHERE id = ?", (row["id"],)
                )

    def import_tables(self, data: dict[str, list[Row]]) -> None:
        # Une sauvegarde faite par une ancienne version doit repasser par les corrections ci-dessus
        version = (data.get("_meta") or [{"version": 1}])[0]["version"]
        with self._connect() as conn:
            conn.execute(f"PRAGMA user_version = {int(version)}")
        super().import_tables(data)

    def export_tables(self) -> dict[str, list[Row]]:
        return {**super().export_tables(), "_meta": [{"version": SCHEMA_VERSION}]}

    # ------------------------------------------------------------------ placements

    def portfolios(self) -> list[Row]:
        return self._rows(
            """
            SELECT p.id, p.name, p.currency, p.source, COUNT(t.id) AS operations, MAX(t.date) AS last_date
            FROM portfolio p
            LEFT JOIN portfolio_transaction t ON t.portfolio_id = p.id
            GROUP BY p.id ORDER BY p.id
            """
        )

    def portfolio(self, portfolio_id: int) -> Row:
        for portfolio in self.portfolios():
            if portfolio["id"] == portfolio_id:
                return portfolio
        raise UserError("Ce placement n'existe plus.")

    def add_portfolio(self, name: str, currency: str) -> int:
        return self._run("INSERT INTO portfolio (name, currency) VALUES (?, ?)", (name, currency))

    def rename_portfolio(self, portfolio_id: int, name: str) -> None:
        self._run("UPDATE portfolio SET name = ? WHERE id = ?", (name, portfolio_id))

    def set_source(self, portfolio_id: int, source: str | None) -> None:
        """Retient le compte du courtier, pour le reconnaître au prochain fichier."""
        self._run("UPDATE portfolio SET source = ? WHERE id = ?", (source, portfolio_id))

    def delete_portfolio(self, portfolio_id: int) -> None:
        self._run("DELETE FROM portfolio WHERE id = ?", (portfolio_id,))

    # ------------------------------------------------------------------ transactions

    def transactions(self, portfolio_id: int | None = None) -> list[Row]:
        """Transactions d'un placement, ou de tous, la plus ancienne d'abord."""
        where = "" if portfolio_id is None else "WHERE t.portfolio_id = ?"
        return self._rows(
            f"""
            SELECT t.id, t.portfolio_id, p.currency, t.type, substr(t.date, 1, 10) AS date,
                   k.ticker, s.company_name AS name,
                   COALESCE(t.amount, t.original_amount) AS amount,
                   COALESCE(t.price, t.original_price) AS price,
                   COALESCE(t.fee, 0) AS fee, t.shares, COALESCE(t.comment, '') AS comment, t.reference,
                   (SELECT COUNT(*) FROM transaction_attachments a WHERE a.transaction_id = t.id) AS files
            FROM portfolio_transaction t
            JOIN portfolio p ON p.id = t.portfolio_id
            LEFT JOIN portfolio_ticker k ON k.id = t.portfolio_ticker_id
            LEFT JOIN stock s ON s.ticker = k.ticker
            {where}
            ORDER BY t.date, t.id
            """,
            () if portfolio_id is None else (portfolio_id,),
        )

    def _to_columns(self, conn: sqlite3.Connection, row: Row) -> Row:
        """Complète une transaction : lien vers le titre, montants dans la devise du titre."""
        ticker_id, fx = None, 1.0
        if row["type"] in WITH_STOCK:
            stock = conn.execute("SELECT currency FROM stock WHERE ticker = ?", (row["ticker"],)).fetchone()
            if not stock:
                raise UserError(f"Le titre « {row['ticker']} » est inconnu.")
            conn.execute(
                "INSERT OR IGNORE INTO portfolio_ticker (portfolio_id, ticker) VALUES (?, ?)",
                (row["portfolio_id"], row["ticker"]),
            )
            ticker_id = conn.execute(
                "SELECT id FROM portfolio_ticker WHERE portfolio_id = ? AND ticker = ?",
                (row["portfolio_id"], row["ticker"]),
            ).fetchone()["id"]
            currency = conn.execute("SELECT currency FROM portfolio WHERE id = ?", (row["portfolio_id"],)).fetchone()[
                "currency"
            ]
            fx = self._rate(conn, currency, stock["currency"], row["date"]) or 1.0

        price = row.get("price") if row["type"] in TRADES else None
        return {
            "portfolio_id": row["portfolio_id"],
            "portfolio_ticker_id": ticker_id,
            "type": row["type"],
            "date": row["date"],
            "comment": row.get("comment") or None,
            "reference": row.get("reference") or None,
            "amount": row["amount"],
            "price": price,
            "fee": row.get("fee") or 0,
            "fx_rate": fx,
            "original_amount": row["amount"] * fx,
            "original_price": price * fx if price else None,
            "original_fee": (row.get("fee") or 0) * fx,
        }

    def add_transactions(self, rows: list[Row]) -> list[int]:
        with self._connect() as conn:
            ids = []
            for row in rows:
                values = self._to_columns(conn, row)
                query = (
                    f"INSERT INTO portfolio_transaction ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})"
                )
                ids.append(conn.execute(query, tuple(values.values())).lastrowid)
            return ids

    def update_transaction(self, transaction_id: int, row: Row) -> None:
        with self._connect() as conn:
            values = self._to_columns(conn, row)
            if "reference" not in row:
                del values["reference"]  # une modification à la main garde le lien avec le fichier importé
            assignments = ", ".join(f"{column} = ?" for column in values)
            conn.execute(
                f"UPDATE portfolio_transaction SET {assignments} WHERE id = ?", (*values.values(), transaction_id)
            )

    def delete_transactions(self, ids: list[int]) -> None:
        with self._connect() as conn:
            conn.executemany("DELETE FROM portfolio_transaction WHERE id = ?", [(i,) for i in ids])

    # ------------------------------------------------------------------ justificatifs

    def files(self, transaction_id: int) -> list[Row]:
        return self._rows(
            "SELECT id, file_name AS name FROM transaction_attachments WHERE transaction_id = ? ORDER BY id",
            (transaction_id,),
        )

    def file(self, file_id: int) -> Row | None:
        return self._one(
            "SELECT file_name AS name, file_data AS data FROM transaction_attachments WHERE id = ?", (file_id,)
        )

    def add_file(self, transaction_id: int, name: str, data: bytes) -> int:
        return self._run(
            "INSERT INTO transaction_attachments (transaction_id, file_data, file_name, file_type) VALUES (?, ?, ?, ?)",
            (transaction_id, data, name, name.rpartition(".")[2].lower()),
        )

    def delete_file(self, file_id: int) -> None:
        self._run("DELETE FROM transaction_attachments WHERE id = ?", (file_id,))

    # ------------------------------------------------------------------ titres et cours

    def stocks(self) -> list[Row]:
        """Titres utilisés dans au moins un placement (sans les devises ni les indices)."""
        return self._rows(
            """
            SELECT DISTINCT s.ticker, s.company_name AS name, s.currency
            FROM stock s JOIN portfolio_ticker k ON k.ticker = s.ticker ORDER BY s.company_name
            """
        )

    def known_tickers(self) -> set[str]:
        return {row["ticker"] for row in self._rows("SELECT ticker FROM stock")}

    def ticker_by_isin(self, isin: str) -> str | None:
        found = self._one("SELECT ticker FROM stock WHERE isin = ?", (isin,))
        return found["ticker"] if found else None

    def last_price_dates(self) -> dict[str, str | None]:
        rows = self._rows(
            "SELECT s.ticker, MAX(p.date) AS date FROM stock s LEFT JOIN stock_price p USING (ticker) GROUP BY 1"
        )
        return {row["ticker"]: row["date"] for row in rows}

    def save_stock(self, stock: Row) -> None:
        self._run(
            """
            INSERT INTO stock (ticker, isin, company_name, country, currency)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (ticker) DO UPDATE SET isin = COALESCE(excluded.isin, isin)
            """,
            (stock["ticker"], stock.get("isin"), stock["name"][:100], stock.get("country"), stock["currency"]),
        )

    def save_history(
        self,
        ticker: str,
        prices: list[tuple[str, float]],
        splits: list[tuple[str, float]] = (),
        dividends: list[tuple[str, float]] = (),
    ) -> None:
        """Appeler `flush` après le dernier titre : une base protégée n'est ainsi enregistrée qu'une fois."""
        with self._connect(late=True) as conn:
            for table, column, rows in (
                ("stock_price", "close_price", prices),
                ("stock_split", "ratio", splits),
                ("stock_dividend", "amount", dividends),
            ):
                conn.executemany(
                    f"INSERT OR REPLACE INTO {table} (ticker, date, {column}) VALUES (?, ?, ?)",
                    [(ticker, date, value) for date, value in rows],
                )

    def prices(self, ticker: str) -> pd.Series:
        """Cours de clôture connus d'un titre, dans sa devise."""
        frame = self._frame(
            "SELECT date, close_price FROM stock_price WHERE ticker = ? AND close_price IS NOT NULL ORDER BY date",
            (ticker,),
        )
        return pd.Series(frame["close_price"].astype(float).values, index=pd.to_datetime(frame["date"]), name=ticker)

    def splits(self, ticker: str) -> pd.Series:
        frame = self._frame("SELECT date, ratio FROM stock_split WHERE ticker = ? AND ratio > 0", (ticker,))
        return pd.Series(frame["ratio"].astype(float).values, index=pd.to_datetime(frame["date"]), name=ticker)

    def stock_currency(self, ticker: str) -> str | None:
        found = self._one("SELECT currency FROM stock WHERE ticker = ?", (ticker,))
        return found["currency"] if found else None

    # ------------------------------------------------------------------ taux de change

    @staticmethod
    def _rate(conn: sqlite3.Connection, source: str, target: str, date: str) -> float | None:
        """Taux au jour donné, ou au dernier jour connu avant lui, sinon le premier connu."""
        if source == target:
            return 1.0
        for pair, inverse in ((f"{source}{target}=X", False), (f"{target}{source}=X", True)):
            for query in (
                "SELECT close_price AS p FROM stock_price WHERE ticker = ? AND date <= ? ORDER BY date DESC LIMIT 1",
                "SELECT close_price AS p FROM stock_price WHERE ticker = ? AND date > ? ORDER BY date LIMIT 1",
            ):
                found = conn.execute(query, (pair, date)).fetchone()
                if found and found["p"]:
                    return 1 / found["p"] if inverse else float(found["p"])
        # Pas de paire directe (GBP vers USD par exemple) : on passe par l'euro
        if "EUR" not in (source, target):
            first = StockDB._rate(conn, source, "EUR", date)
            second = StockDB._rate(conn, "EUR", target, date)
            return first * second if first and second else None
        return None

    def currencies(self) -> set[str]:
        """Devises des titres et des placements."""
        return {
            row["currency"] for row in self._rows("SELECT currency FROM stock UNION SELECT currency FROM portfolio")
        }

    def rate(self, source: str, target: str, date: str) -> float | None:
        with self._connect() as conn:
            return self._rate(conn, source, target, date)

    def rates(self, source: str, target: str) -> pd.Series:
        """Historique du taux ; série vide s'il est inconnu."""
        for pair, inverse in ((f"{source}{target}=X", False), (f"{target}{source}=X", True)):
            series = self.prices(pair)
            if not series.empty:
                return 1 / series if inverse else series
        if "EUR" not in (source, target):
            first, second = self.rates(source, "EUR"), self.rates("EUR", target)
            if not first.empty and not second.empty:
                return (first * second.reindex(first.index).ffill().bfill()).dropna()
        return pd.Series(dtype=float)

    def rate_of(self, ticker: str, currency: str, date: str) -> float | None:
        """Cours d'un titre à une date, dans la devise demandée."""
        prices = self.prices(ticker)
        before = prices[prices.index <= pd.Timestamp(date)]
        if before.empty:
            return None
        rate = self.rate(self.stock_currency(ticker), currency, date)
        return float(before.iloc[-1]) * (rate or 1.0)
