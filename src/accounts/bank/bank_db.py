"""Comptes bancaires, opérations et catégories."""

import random
import sqlite3
import unicodedata

import pandas as pd

from accounts.bank.labels import clean, looks_raw
from accounts.database import Database, Row
from accounts.vault import Vault
from errors import UserError

PALETTE = [
    "#4540CC", "#F5B93A", "#1E8A66", "#FF8A66", "#8E8AF0", "#D9538A", "#2D8FD5", "#A5752F",
    "#6CC9A3", "#5D5878", "#3FA7A0", "#7B5EA7", "#B8433A", "#C98BD9", "#7FA93B", "#E0A07A",
]  # fmt: skip


def _alphabetical(row: Row) -> str:
    """Sans accents ni majuscules : « Énergie » se range avec les E, et non après le Z."""
    return "".join(c for c in unicodedata.normalize("NFD", row["name"]) if not unicodedata.combining(c)).casefold()


class BankDB(Database):
    """Accès aux données bancaires. Les catégories vivent dans la base, plus dans `config.json`."""

    SCHEMA = """
        CREATE TABLE IF NOT EXISTS bank_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            currency CHAR(3) NOT NULL,
            opening_balance REAL NOT NULL DEFAULT 0,
            source TEXT
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            type TEXT NOT NULL CHECK(type IN ('income', 'expense')),
            color TEXT
        );

        CREATE TABLE IF NOT EXISTS sub_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE,
            UNIQUE(category_id, name)
        );

        CREATE TABLE IF NOT EXISTS raw_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bank_account_id INTEGER NOT NULL,
            category_id INTEGER,
            sub_category_id INTEGER,
            operation_date DATE NOT NULL,
            short_label TEXT,
            operation_type TEXT,
            label TEXT NOT NULL,
            amount REAL NOT NULL,
            comment TEXT,
            raw_label TEXT,
            FOREIGN KEY (bank_account_id) REFERENCES bank_accounts(id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL,
            FOREIGN KEY (sub_category_id) REFERENCES sub_categories(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS operation_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_data_id INTEGER NOT NULL,
            file_data BLOB NOT NULL,
            file_name TEXT NOT NULL,
            file_type TEXT,
            FOREIGN KEY (raw_data_id) REFERENCES raw_data(id) ON DELETE CASCADE
        );

        -- Opérations importées puis supprimées à la main : elles ne reviennent pas au prochain import
        CREATE TABLE IF NOT EXISTS deleted_operations (
            id INTEGER PRIMARY KEY,
            bank_account_id INTEGER NOT NULL,
            operation_date DATE NOT NULL,
            label TEXT NOT NULL,
            raw_label TEXT NOT NULL,
            amount REAL NOT NULL,
            FOREIGN KEY (bank_account_id) REFERENCES bank_accounts(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_raw_data_account_date ON raw_data(bank_account_id, operation_date);

        CREATE TRIGGER IF NOT EXISTS force_category_null_on_sub_null
        AFTER UPDATE OF sub_category_id ON raw_data
        FOR EACH ROW
        WHEN NEW.sub_category_id IS NULL AND OLD.sub_category_id IS NOT NULL
        BEGIN
            UPDATE raw_data SET category_id = NULL WHERE id = NEW.id;
        END;
    """

    def __init__(
        self, path: str, default_categories: dict[str, dict[str, list[str]]] | None = None, vault: Vault | None = None
    ) -> None:
        self._default_categories = default_categories or {}
        super().__init__(path, vault)

    # ------------------------------------------------------------------ évolution du schéma

    def _needs_migration(self, conn: sqlite3.Connection) -> bool:
        columns = {row[1] for row in conn.execute("PRAGMA table_info('raw_data')")}
        return bool(columns) and "raw_label" not in columns

    def _migrate(self, conn: sqlite3.Connection) -> None:
        def columns(table: str) -> set[str]:
            return {row["name"] for row in conn.execute(f"PRAGMA table_info('{table}')")}

        if "opening_balance" not in columns("bank_accounts"):
            conn.execute("ALTER TABLE bank_accounts ADD COLUMN opening_balance REAL NOT NULL DEFAULT 0")
        if "source" not in columns("bank_accounts"):
            conn.execute("ALTER TABLE bank_accounts ADD COLUMN source TEXT")
        if "raw_label" not in columns("raw_data"):
            conn.execute("ALTER TABLE raw_data ADD COLUMN raw_label TEXT")
        self._clean_old_labels(conn)
        if "color" not in columns("categories"):
            conn.execute("ALTER TABLE categories ADD COLUMN color TEXT")

        if not conn.execute("SELECT 1 FROM categories LIMIT 1").fetchone():
            for flow_type, tree in self._default_categories.items():
                for name, children in tree.items():
                    category_id = conn.execute(
                        "INSERT OR IGNORE INTO categories (name, type) VALUES (?, ?)", (name, flow_type)
                    ).lastrowid
                    conn.executemany(
                        "INSERT OR IGNORE INTO sub_categories (category_id, name) VALUES (?, ?)",
                        [(category_id, child) for child in children],
                    )

        for row in conn.execute("SELECT id FROM categories WHERE color IS NULL ORDER BY id").fetchall():
            conn.execute("UPDATE categories SET color = ? WHERE id = ?", (self._free_color(conn), row["id"]))

    @staticmethod
    def _clean_old_labels(conn: sqlite3.Connection) -> None:
        """Raccourcit les libellés encore techniques, en gardant l'original. Ceux des magasins ne changent pas."""
        rows = conn.execute("SELECT id, label, comment FROM raw_data WHERE raw_label IS NULL").fetchall()
        for row in rows:
            if looks_raw(row["label"]):
                _, label, note = clean(row["label"])
                conn.execute(
                    "UPDATE raw_data SET raw_label = label, label = ?, comment = COALESCE(NULLIF(comment, ''), ?) "
                    "WHERE id = ?",
                    (label, note or None, row["id"]),
                )

    @staticmethod
    def _free_color(conn: sqlite3.Connection) -> str:
        """Couleur au hasard, parmi celles qu'aucune catégorie n'utilise encore."""
        used = [row["color"] for row in conn.execute("SELECT color FROM categories WHERE color IS NOT NULL")]
        free = [color for color in PALETTE if color not in used]
        return random.choice(free or PALETTE)

    # ------------------------------------------------------------------ comptes

    def accounts(self) -> list[Row]:
        return self._rows(
            """
            SELECT b.id, b.name, b.currency, b.opening_balance, b.source,
                   COUNT(r.id) AS operations,
                   MAX(r.operation_date) AS last_date,
                   ROUND(b.opening_balance + COALESCE(SUM(r.amount), 0), 2) AS balance
            FROM bank_accounts b
            LEFT JOIN raw_data r ON r.bank_account_id = b.id
            GROUP BY b.id
            ORDER BY b.id
            """
        )

    def account(self, account_id: int) -> Row:
        for account in self.accounts():
            if account["id"] == account_id:
                return account
        raise UserError("Ce compte n'existe plus.")

    def add_account(self, name: str, currency: str, opening_balance: float = 0) -> int:
        return self._run(
            "INSERT INTO bank_accounts (name, currency, opening_balance) VALUES (?, ?, ?)",
            (name, currency, opening_balance),
        )

    def rename_account(self, account_id: int, name: str) -> None:
        self._run("UPDATE bank_accounts SET name = ? WHERE id = ?", (name, account_id))

    def delete_account(self, account_id: int) -> None:
        self._run("DELETE FROM bank_accounts WHERE id = ?", (account_id,))

    # ------------------------------------------------------------------ opérations

    def operations(self) -> list[Row]:
        """Toutes les opérations, la plus récente d'abord."""
        return self._rows(
            """
            SELECT r.id, r.bank_account_id AS account_id, r.operation_date AS date, r.label, r.amount,
                   r.category_id, r.sub_category_id, COALESCE(r.comment, '') AS comment,
                   COALESCE(r.raw_label, '') AS raw_label,
                   (SELECT COUNT(*) FROM operation_attachments a WHERE a.raw_data_id = r.id) AS files
            FROM raw_data r
            ORDER BY r.operation_date DESC, r.id DESC
            """
        )

    def add_operations(self, rows: list[Row]) -> list[int]:
        """Ajoute des opérations et renvoie leurs identifiants."""
        columns = (
            "bank_account_id", "category_id", "sub_category_id", "operation_date",
            "short_label", "operation_type", "label", "raw_label", "amount", "comment",
        )  # fmt: skip
        query = f"INSERT INTO raw_data ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})"
        with self._connect() as conn:
            return [conn.execute(query, tuple(row.get(c) for c in columns)).lastrowid for row in rows]

    def update_operation(self, operation_id: int, changes: Row) -> None:
        allowed = {
            "bank_account_id", "category_id", "sub_category_id", "operation_date", "label", "amount", "comment",
        }  # fmt: skip
        if unknown := changes.keys() - allowed:
            raise ValueError(f"Colonnes inconnues : {unknown}")
        assignments = ", ".join(f"{column} = ?" for column in changes)
        self._run(f"UPDATE raw_data SET {assignments} WHERE id = ?", (*changes.values(), operation_id))

    def delete_operations(self, ids: list[int]) -> None:
        with self._connect() as conn:
            conn.executemany("DELETE FROM raw_data WHERE id = ?", [(i,) for i in ids])

    def remember_deleted(self, ids: list[int]) -> None:
        """À appeler quand l'utilisateur supprime des opérations importées, avant de les effacer."""
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO deleted_operations
                SELECT id, bank_account_id, operation_date, label, raw_label, amount FROM raw_data
                WHERE id = ? AND raw_label IS NOT NULL
                """,
                [(i,) for i in ids],
            )

    def forget_deleted(self, ids: list[int]) -> None:
        with self._connect() as conn:
            conn.executemany("DELETE FROM deleted_operations WHERE id = ?", [(i,) for i in ids])

    def set_source(self, account_id: int, source: str | None) -> None:
        """Retient le numéro du compte à la banque, pour le reconnaître au prochain relevé."""
        self._run("UPDATE bank_accounts SET source = ? WHERE id = ?", (source, account_id))

    def set_category(self, ids: list[int], sub_category_id: int | None) -> None:
        """Classe des opérations. La catégorie se déduit de la sous-catégorie."""
        category_id = None
        if sub_category_id is not None:
            found = self._one("SELECT category_id FROM sub_categories WHERE id = ?", (sub_category_id,))
            if not found:
                raise UserError("Cette sous-catégorie n'existe plus.")
            category_id = found["category_id"]
        with self._connect() as conn:
            conn.executemany(
                "UPDATE raw_data SET sub_category_id = ?, category_id = ? WHERE id = ?",
                [(sub_category_id, category_id, i) for i in ids],
            )

    def unclassified(self) -> list[Row]:
        return self._rows("SELECT * FROM raw_data WHERE sub_category_id IS NULL ORDER BY operation_date, id")

    def existing(self, account_id: int) -> list[Row]:
        """Opérations du compte, et celles que l'utilisateur a supprimées, pour repérer les doublons."""
        return self._rows(
            """
            SELECT substr(operation_date, 1, 10) AS date, label, raw_label, amount, 0 AS deleted
            FROM raw_data WHERE bank_account_id = ?
            UNION ALL
            SELECT substr(operation_date, 1, 10), label, raw_label, amount, 1
            FROM deleted_operations WHERE bank_account_id = ?
            """,
            (account_id, account_id),
        )

    def classified(self) -> list[Row]:
        """Opérations déjà classées, la plus ancienne d'abord."""
        return self._rows(
            """
            SELECT bank_account_id AS account_id, label, raw_label, amount, sub_category_id FROM raw_data
            WHERE sub_category_id IS NOT NULL ORDER BY operation_date, id
            """
        )

    # ------------------------------------------------------------------ justificatifs

    def files(self, operation_id: int) -> list[Row]:
        return self._rows(
            "SELECT id, file_name AS name FROM operation_attachments WHERE raw_data_id = ? ORDER BY id",
            (operation_id,),
        )

    def file(self, file_id: int) -> Row | None:
        return self._one(
            "SELECT file_name AS name, file_data AS data FROM operation_attachments WHERE id = ?", (file_id,)
        )

    def add_file(self, operation_id: int, name: str, data: bytes) -> int:
        return self._run(
            "INSERT INTO operation_attachments (raw_data_id, file_data, file_name, file_type) VALUES (?, ?, ?, ?)",
            (operation_id, data, name, name.rpartition(".")[2].lower()),
        )

    def delete_file(self, file_id: int) -> None:
        self._run("DELETE FROM operation_attachments WHERE id = ?", (file_id,))

    # ------------------------------------------------------------------ catégories

    def categories(self) -> list[Row]:
        """Catégories et sous-catégories par ordre alphabétique, avec le nombre d'opérations de ces dernières."""
        children = self._rows(
            """
            SELECT s.id, s.category_id, s.name, COUNT(r.id) AS operations
            FROM sub_categories s
            LEFT JOIN raw_data r ON r.sub_category_id = s.id
            GROUP BY s.id
            """
        )
        children.sort(key=_alphabetical)
        result = sorted(self._rows("SELECT id, name, type, color FROM categories"), key=_alphabetical)
        for category in result:
            category["children"] = [
                {key: child[key] for key in ("id", "name", "operations")}
                for child in children
                if child["category_id"] == category["id"]
            ]
        return result

    def add_category(self, name: str, flow_type: str) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO categories (name, type, color) VALUES (?, ?, ?)",
                (name, flow_type, self._free_color(conn)),
            ).lastrowid

    def rename_category(self, category_id: int, name: str) -> None:
        self._run("UPDATE categories SET name = ? WHERE id = ?", (name, category_id))

    def add_sub_category(self, category_id: int, name: str) -> int:
        return self._run("INSERT INTO sub_categories (category_id, name) VALUES (?, ?)", (category_id, name))

    def rename_sub_category(self, sub_category_id: int, name: str) -> None:
        self._run("UPDATE sub_categories SET name = ? WHERE id = ?", (name, sub_category_id))

    def delete_category(self, category_id: int) -> None:
        # Les sous-catégories d'abord : ce sont elles qui remettent les opérations « à classer »
        with self._connect() as conn:
            conn.execute("DELETE FROM sub_categories WHERE category_id = ?", (category_id,))
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    def delete_sub_category(self, sub_category_id: int) -> None:
        self._run("DELETE FROM sub_categories WHERE id = ?", (sub_category_id,))

    # ------------------------------------------------------------------ calculs et rapports

    def monthly_totals(self) -> pd.DataFrame:
        """Somme signée par compte, mois et sous-catégorie. Les opérations à classer sont comprises."""
        return self._frame(
            """
            SELECT r.bank_account_id AS account_id, b.currency,
                   CAST(substr(r.operation_date, 1, 4) AS INTEGER) AS year,
                   CAST(substr(r.operation_date, 6, 2) AS INTEGER) AS month,
                   CASE WHEN r.sub_category_id IS NULL
                        THEN CASE WHEN r.amount >= 0 THEN 'income' ELSE 'expense' END
                        ELSE c.type END AS type,
                   r.category_id, r.sub_category_id, SUM(r.amount) AS amount
            FROM raw_data r
            JOIN bank_accounts b ON b.id = r.bank_account_id
            LEFT JOIN categories c ON c.id = r.category_id
            GROUP BY 1, 2, 3, 4, 5, 6, 7
            """
        )

    def daily_amounts(self) -> pd.DataFrame:
        return self._frame(
            """
            SELECT bank_account_id AS account_id, substr(operation_date, 1, 10) AS date, SUM(amount) AS amount
            FROM raw_data GROUP BY 1, 2 ORDER BY 2
            """
        )

    def operations_frame(self, account_id: int) -> pd.DataFrame:
        """Opérations d'un compte pour le bilan Excel, avec le nom des catégories."""
        frame = self._frame(
            """
            SELECT r.operation_date, r.label, r.amount, c.type,
                   COALESCE(c.name, 'À classer') AS category,
                   COALESCE(s.name, CASE WHEN r.amount >= 0 THEN 'Revenus à classer' ELSE 'Dépenses à classer' END)
                       AS sub_category
            FROM raw_data r
            LEFT JOIN categories c ON c.id = r.category_id
            LEFT JOIN sub_categories s ON s.id = r.sub_category_id
            WHERE r.bank_account_id = ?
            ORDER BY r.operation_date, r.id
            """,
            (account_id,),
        )
        frame["operation_date"] = pd.to_datetime(frame["operation_date"])
        frame["type"] = frame["type"].where(
            frame["type"].notna(), frame["amount"].map(lambda amount: "income" if amount >= 0 else "expense")
        )
        return frame
