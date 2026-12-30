"""Socle commun aux deux bases SQLite."""

import base64
import shutil
import sqlite3
import threading
import traceback
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from accounts.vault import Vault, is_encrypted, write_safely
from errors import UserError, log_error

Row = dict[str, Any]


class Database:
    """Connexion, lecture et sauvegarde d'une base SQLite. Les classes filles fournissent le schéma."""

    SCHEMA = ""

    def __init__(self, path: str | Path, vault: Vault | None = None) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # Avec un coffre, la base vit en mémoire et chaque écriture enregistre le fichier chiffré
        self._vault: Vault | None = None
        self._memory: sqlite3.Connection | None = None
        self._stamp: tuple[int, int] | None = None
        self._busy = self._late = False
        already_there = self._path.exists() and self._path.stat().st_size > 0
        if vault:
            self.protect(vault)
        if already_there:
            with self._connect() as conn:
                old = self._needs_migration(conn)
            if old:
                self._backup_file()
        with self._connect() as conn:
            conn.executescript(self.SCHEMA)
            self._migrate(conn)

    def _needs_migration(self, conn: sqlite3.Connection) -> bool:
        return False

    def _migrate(self, conn: sqlite3.Connection) -> None:
        """Adapte une base créée par une version précédente."""

    def _backup_file(self) -> None:
        """Copie la base avant de la modifier, pour pouvoir revenir en arrière. Chiffrée si la base l'est."""
        folder = self._path.parent / "sauvegardes"
        folder.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.flush()
        shutil.copy2(self._path, folder / f"{self._path.stem}_{stamp}{self._path.suffix}")

    # ------------------------------------------------------------------ connexion

    @contextmanager
    def _session(self) -> Generator[sqlite3.Connection, None, None]:
        """La base en mémoire si elle est protégée, sinon une connexion au fichier."""
        with self._lock:
            if self._memory:
                yield self._memory
                return
            conn = sqlite3.connect(self._path, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA foreign_keys = ON")
                yield conn
            finally:
                conn.close()

    @contextmanager
    def _connect(self, late: bool = False) -> Generator[sqlite3.Connection, None, None]:
        """
        Valide à la fin, et annule tout en cas d'erreur.

        `late` : une base protégée attend `flush` pour enregistrer ces écritures sur le disque.
        """
        with self._session() as conn:
            if self._busy:  # déjà dans une transaction de la base en mémoire : elle se chargera de tout
                yield conn
                return
            self._busy = self._memory is not None
            before = self._version(conn)
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                self._busy = False
            if self._memory and self._version(conn) != before:
                self._late = True
                if not late:
                    self.flush()

    @staticmethod
    def _version(conn: sqlite3.Connection) -> tuple[int, ...]:
        """Change à chaque écriture, dans les lignes comme dans le schéma."""
        pragmas = (conn.execute(f"PRAGMA {name}").fetchone()[0] for name in ("schema_version", "user_version"))
        return (conn.total_changes, *pragmas)

    # ------------------------------------------------------------------ protection par mot de passe

    def protect(self, vault: Vault) -> None:
        """Chiffre la base et ses anciennes copies. Le fichier d'origine n'est remplacé qu'une fois relu."""
        with self._lock:
            encrypted = is_encrypted(self._path)
            memory = self._open_memory(self._decrypted(vault) if encrypted else self._plain_content())
            self._vault, self._memory = vault, memory
            self._stamp = self._file_stamp()
            if not encrypted:
                try:
                    self._late = True
                    self.flush()
                except BaseException:
                    self._vault = self._memory = None
                    self._late = False
                    raise
        for copy in self._old_copies():
            try:
                if not is_encrypted(copy):
                    write_safely(copy, vault.encrypt(copy.read_bytes()))
            except OSError:
                log_error(traceback.format_exc())  # n'empêche pas d'ouvrir : nouvel essai la prochaine fois

    def unprotect(self) -> None:
        """Remet la base et ses anciennes copies en clair."""
        with self._lock:
            if not self._memory:
                return
            vault = self._vault
            self.flush()
            for copy in self._old_copies():
                if is_encrypted(copy):
                    try:
                        content = vault.decrypt(copy.read_bytes())
                    except ValueError:
                        continue  # copie abîmée, ou d'un autre coffre
                    write_safely(copy, content)
            write_safely(self._path, self._memory.serialize())
            self._memory.close()
            self._vault = self._memory = None

    def flush(self, force: bool = False) -> None:
        """Enregistre une base protégée sur le disque. En cas d'échec, revient au dernier état enregistré."""
        with self._lock:
            if not self._memory or not (self._late or force):
                return
            self._late = False
            if self._file_stamp() != self._stamp:
                self._reload()
                raise UserError(
                    "InsightBank est ouvert dans une autre fenêtre, qui a modifié vos données. Elles viennent d'être "
                    "relues : fermez l'autre fenêtre, puis recommencez."
                )
            content = self._memory.serialize()
            data = self._vault.encrypt(content)
            if self._vault.decrypt(data) != content:
                raise ValueError("chiffrement incorrect")
            try:
                write_safely(self._path, data)
            except OSError:
                if is_encrypted(self._path):
                    self._reload()
                raise UserError(
                    f"« {self._path.name} » n'a pas pu être enregistré : cette modification est annulée. "
                    "Fermez les autres programmes qui l'utilisent, vérifiez la place libre sur le disque, "
                    "puis recommencez."
                ) from None
            self._stamp = self._file_stamp()

    def _file_stamp(self) -> tuple[int, int] | None:
        """Reconnaît une modification du fichier faite par un autre programme."""
        if not self._path.exists():
            return None
        stat = self._path.stat()
        return stat.st_mtime_ns, stat.st_size

    def _reload(self) -> None:
        if not is_encrypted(self._path):
            raise UserError(
                "Vos données ont été modifiées en dehors de cette fenêtre. Fermez InsightBank et rouvrez-le."
            )
        memory = self._open_memory(self._decrypted(self._vault))
        self._memory.close()
        self._memory, self._stamp = memory, self._file_stamp()

    def _decrypted(self, vault: Vault) -> bytes:
        try:
            return vault.decrypt(self._path.read_bytes())
        except ValueError:
            raise UserError(
                f"« {self._path.name} » est abîmé ou vient d'une autre installation. Remettez le bon fichier, "
                "ou écartez-le puis restaurez une sauvegarde."
            ) from None

    def _plain_content(self) -> bytes | None:
        """Contenu d'une base en clair, lu par SQLite pour ne rien manquer de ses fichiers annexes."""
        if not self._path.exists():
            return None
        source, target = sqlite3.connect(self._path, timeout=30), sqlite3.connect(":memory:")
        try:
            source.backup(target)
            return target.serialize()
        finally:
            source.close()
            target.close()

    @staticmethod
    def _open_memory(content: bytes | None) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        if content:
            # Une base en mode « WAL » ne s'ouvre pas en mémoire : ces deux octets la remettent en mode normal
            conn.deserialize(content[:18] + b"\x01\x01" + content[20:])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _old_copies(self) -> list[Path]:
        return sorted((self._path.parent / "sauvegardes").glob(f"{self._path.stem}_*{self._path.suffix}"))

    # ------------------------------------------------------------------ requêtes

    def _rows(self, query: str, params: Iterable[Any] = ()) -> list[Row]:
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(query, tuple(params))]

    def _one(self, query: str, params: Iterable[Any] = ()) -> Row | None:
        rows = self._rows(query, params)
        return rows[0] if rows else None

    def _frame(self, query: str, params: Iterable[Any] = ()) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(query, conn, params=tuple(params))

    def _run(self, query: str, params: Iterable[Any] = ()) -> int:
        """Exécute une écriture et renvoie l'identifiant créé."""
        with self._connect() as conn:
            return conn.execute(query, tuple(params)).lastrowid or 0

    # ------------------------------------------------------------------ copies de lignes

    @staticmethod
    def _writable_columns(conn: sqlite3.Connection, table: str) -> list[str]:
        """Colonnes de la table, sans celles que SQLite calcule."""
        return [row["name"] for row in conn.execute(f"PRAGMA table_xinfo('{table}')") if row["hidden"] == 0]

    def snapshot(self, table: str, where: str, params: Iterable[Any] = ()) -> list[Row]:
        """Copie des lignes, pour pouvoir les remettre avec `restore`."""
        return self._rows(f"SELECT * FROM {table} WHERE {where}", params)

    def restore(self, table: str, rows: list[Row]) -> None:
        """Remet des lignes : recrée celles qui ont disparu, rétablit les autres."""
        if not rows:
            return
        with self._connect() as conn:
            self._write_rows(conn, table, rows)

    def _write_rows(self, conn: sqlite3.Connection, table: str, rows: list[Row]) -> None:
        columns = [column for column in self._writable_columns(conn, table) if column in rows[0]]
        key = [r["name"] for r in conn.execute(f"PRAGMA table_info('{table}')") if r["pk"]]
        others = [column for column in columns if column not in key]
        updates = ", ".join(f'"{column}" = excluded."{column}"' for column in others)
        names = ", ".join(f'"{column}"' for column in columns)
        marks = ", ".join("?" * len(columns))
        action = f"DO UPDATE SET {updates}" if updates else "DO NOTHING"
        conn.executemany(
            f"INSERT INTO {table} ({names}) VALUES ({marks}) ON CONFLICT ({', '.join(key)}) {action}",
            [tuple(row.get(column) for column in columns) for row in rows],
        )

    # ------------------------------------------------------------------ sauvegarde complète

    def _tables(self, conn: sqlite3.Connection) -> list[str]:
        query = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        return [row["name"] for row in conn.execute(query)]

    def export_tables(self) -> dict[str, list[Row]]:
        """Toutes les tables, les fichiers joints étant encodés en base64."""
        with self._connect() as conn:
            return {
                table: [
                    {
                        key: base64.b64encode(value).decode("ascii") if isinstance(value, bytes) else value
                        for key, value in dict(row).items()
                    }
                    for row in conn.execute(f"SELECT * FROM {table}")
                ]
                for table in self._tables(conn)
            }

    def import_tables(self, data: dict[str, list[Row]]) -> None:
        """Remplace tout le contenu de la base par celui d'une sauvegarde."""
        self._backup_file()
        with self._session() as conn:
            normal, conn.isolation_level = conn.isolation_level, None
            try:
                self._replace_all(conn, data)
            finally:
                conn.isolation_level = normal
                conn.execute("PRAGMA foreign_keys = ON")
            self.flush(force=True)
        # Une sauvegarde d'une ancienne version peut elle aussi avoir besoin d'être adaptée
        with self._connect() as conn:
            self._migrate(conn)

    def _replace_all(self, conn: sqlite3.Connection, data: dict[str, list[Row]]) -> None:
        try:
            # Le réglage des clés étrangères n'a d'effet qu'en dehors d'une transaction
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("BEGIN")
            tables = self._tables(conn)
            for table in tables:
                conn.execute(f"DELETE FROM {table}")
            for table in tables:
                rows = data.get(table) or []
                blobs = {
                    row["name"]
                    for row in conn.execute(f"PRAGMA table_info('{table}')")
                    if "BLOB" in row["type"].upper()
                }
                for row in rows:
                    for column in blobs & row.keys():
                        if isinstance(row[column], str):
                            row[column] = base64.b64decode(row[column])
                if rows:
                    self._write_rows(conn, table, rows)
            problems = conn.execute("PRAGMA foreign_key_check").fetchall()
            if problems:
                raise ValueError("La sauvegarde est incomplète : certaines lignes renvoient à des données absentes.")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
