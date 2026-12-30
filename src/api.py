"""
Tout ce que l'interface peut demander à l'application.

Chaque méthode sans tiret bas initial peut être appelée depuis la page web, avec des valeurs JSON.
"""

import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pandas as pd
from xlsxwriter.exceptions import FileCreateError

import encrypted_zip
from accounts.bank import duplicates
from accounts.bank import importer as bank_importer
from accounts.bank.bank_db import BankDB
from accounts.bank.excel import write_bank_report
from accounts.bank.rules import Classifier, rule_matches
from accounts.stock import importer as stock_importer
from accounts.stock import prices
from accounts.stock.excel import StockExcelGenerator
from accounts.stock.service import build_tracker
from accounts.stock.stock_db import TRADES, WITH_STOCK, StockDB
from accounts.templates import TEMPLATES, write_template
from accounts.vault import Vault
from accounts.wealth.excel import write_wealth_report
from accounts.wealth.service import compute_wealth
from config import BENCHMARKS, CURRENCIES, currency_symbol, initial_categories, load_config, update_config
from errors import UserError, log_error
from password import PasswordFile
from paths import in_home
from reports import safe_name, write_html_report

VERSION = "2.0.0"
BACKUP_FORMAT = 2
MAX_DOWNLOADS = 10
MAX_BACKUPS = 10
BACKUP_EVERY = timedelta(days=7)
AUTO_NAME = re.compile(r"InsightBank automatique \d{4}-\d\d-\d\d \d\d-\d\d-\d\d\.zip")
FILE_TYPES = {"html": "Page web", "xlsx": "Classeur Excel", "zip": "Sauvegarde"}
# Internet peut être lent, et le choix d'un dossier aussi : ces méthodes ne bloquent pas les autres
UNLOCKED = (
    "search_stock", "refresh_status", "report", "backup_export", "import_template",
    "autobackup_start", "autobackup_run", "unlock",
)  # fmt: skip
MAX_FILE_SIZE = 25 * 1024 * 1024

Row = dict[str, Any]
ChooseFile = Callable[[str, str, str], str | None]  # dossier proposé, nom proposé, type de fichier


def _clean(value: Any) -> Any:
    """Rend une valeur acceptable en JSON : pas de NaN, pas de types numpy."""
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _series(series: pd.Series | None) -> list[float | None] | None:
    return None if series is None else series.astype(float).round(2).tolist()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _in_exports(_folder: str, name: str, _kind: str) -> str:
    """Sans fenêtre (développement et tests), on enregistre dans `exports/` sans rien demander."""
    folder = in_home("exports")
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder / name)


class Api:
    def __init__(
        self, choose_file: ChooseFile | None = None, choose_folder: Callable[[str], str | None] | None = None
    ) -> None:
        self._config = load_config()
        self._choose_file: ChooseFile = choose_file or _in_exports
        self._choose_folder = choose_folder or (lambda _folder: str(in_home("exports")))
        self._paths = [in_home(self._config["database"][key]) for key in ("db_bank_path", "db_stock_path")]
        self._password_file = PasswordFile(in_home("mot-de-passe.json"), self._paths)
        self._vault: Vault | None = None
        self._locked = self._password_file.exists()
        if not self._locked:
            self._open_databases()
        self._password: str | None = None  # connu une fois l'application déverrouillée, jamais enregistré
        self._backing_up = threading.Lock()
        self._lock = threading.RLock()
        self._undo: Callable[[], None] | None = None
        self._imports: dict[str, Row] = {}
        self._cache: dict[Any, Any] = {}
        self._received = bytearray()
        self._refresh = {"running": False, "failed": [], "done": 0}
        # Justificatifs ouverts les fois précédentes : ces copies temporaires ne sont pas chiffrées
        for folder in Path(tempfile.gettempdir()).glob("insightbank_justificatif_*"):
            shutil.rmtree(folder, ignore_errors=True)

    def _open_databases(self) -> None:
        self._bank = BankDB(self._paths[0], initial_categories(self._config), self._vault)
        self._stock = StockDB(self._paths[1], self._vault)

    # ------------------------------------------------------------------ point d'entrée unique

    def call(self, method: str, arguments: str = "[]") -> str:
        """Appelle une méthode et renvoie toujours du JSON : {"ok": …} ou {"error": "message"}."""
        try:
            handler = None if method.startswith("_") or method == "call" else getattr(self, method, None)
            if not callable(handler):
                raise UserError("Action inconnue.")
            if self._locked and method not in ("lock_state", "unlock"):
                raise UserError("Donnez d'abord votre mot de passe.")
            if method in UNLOCKED:
                result = handler(*json.loads(arguments))
            else:
                with self._lock:
                    result = handler(*json.loads(arguments))
            return json.dumps({"ok": _clean(result)}, ensure_ascii=False, allow_nan=False)
        except UserError as error:
            return json.dumps({"error": str(error)}, ensure_ascii=False)
        except Exception:
            log_error(traceback.format_exc())
            return json.dumps({"error": "Une erreur inattendue est survenue. Le détail est dans erreurs.log."})

    def _changed(self, undo: Callable[[], None] | None = None) -> None:
        """À appeler après chaque écriture : oublie les calculs gardés et retient comment annuler."""
        self._cache.clear()
        self._undo = undo

    def _cached(self, key: Any, compute: Callable[[], Any]) -> Any:
        key = (key, date.today())
        if key not in self._cache:
            self._cache[key] = compute()
        return self._cache[key]

    def undo(self) -> None:
        if self._undo is None:
            raise UserError("Il n'y a plus rien à annuler.")
        undo = self._undo
        undo()
        self._changed()

    # ------------------------------------------------------------------ état général

    def state(self) -> Row:
        """Ce dont toutes les pages ont besoin."""
        return {
            "version": VERSION,
            "accounts": self._bank.accounts(),
            "portfolios": self._portfolios(),
            "categories": self._bank.categories(),
            "stocks": self._stock.stocks(),
            "settings": {
                "currency": self._config["currency"],
                "benchmark": self._config["benchmark"],
                "smart": self._config["smart_categorization_enabled"],
                "rules": self._config["custom_rules"],
                "password": self._password_file.exists(),
                "autobackup": self._config["autobackup"],
            },
            "benchmarks": BENCHMARKS,
            "currencies": {code: {"symbol": symbol, "name": name} for code, (symbol, name) in CURRENCIES.items()},
            "today": date.today().isoformat(),
        }

    def _portfolios(self) -> list[Row]:
        result = self._stock.portfolios()
        for portfolio in result:
            tracker, _ = self._tracker(portfolio["id"])
            portfolio["value"] = 0.0
            if tracker:
                portfolio["value"] = float(tracker.portfolio_values.iloc[-1] + max(0, tracker.portfolio_cash.iloc[-1]))
        return result

    def _tracker(self, portfolio_id: int | None):
        return self._cached(
            ("tracker", portfolio_id),
            lambda: build_tracker(self._stock, self._config["benchmark"], portfolio_id, self._config["currency"]),
        )

    # ------------------------------------------------------------------ comptes et placements

    def _check_name(self, name: str, kind: str = "", current: int = 0) -> str:
        name = " ".join(str(name).split())
        if not name:
            raise UserError("Donnez un nom.")
        used = [("bank", row) for row in self._bank.accounts()] + [("stock", row) for row in self._stock.portfolios()]
        for other_kind, row in used:
            if row["name"].casefold() == name.casefold() and (other_kind, row["id"]) != (kind, current):
                raise UserError("Ce nom est déjà utilisé.")
        return name

    def account_create(self, kind: str, name: str, currency: str, amount: float) -> int:
        """`amount` : solde de départ d'un compte, ou argent déjà disponible sur un placement."""
        name = self._check_name(name)
        if currency not in CURRENCIES:
            raise UserError("Cette devise n'est pas prise en charge.")
        prices.add_currency(self._stock, currency)
        if kind == "bank":
            new_id = self._bank.add_account(name, currency, round(float(amount), 2))
        else:
            if amount < 0:
                raise UserError("L'argent disponible ne peut pas être négatif.")
            new_id = self._stock.add_portfolio(name, currency)
            if amount:
                self._stock.add_transactions(
                    [
                        {
                            "portfolio_id": new_id,
                            "type": "deposit",
                            "date": date.today().isoformat(),
                            "amount": round(float(amount), 2),
                            "comment": "Argent disponible au départ",
                        }
                    ]
                )
        self._changed()
        return new_id

    def account_rename(self, kind: str, account_id: int, name: str) -> None:
        name = self._check_name(name, kind, account_id)
        if kind == "bank":
            self._bank.rename_account(account_id, name)
        else:
            self._stock.rename_portfolio(account_id, name)
        self._changed()

    def account_delete(self, kind: str, account_id: int) -> None:
        if kind == "bank":
            db = self._bank
            copies = [
                ("bank_accounts", db.snapshot("bank_accounts", "id = ?", [account_id])),
                ("raw_data", db.snapshot("raw_data", "bank_account_id = ?", [account_id])),
                (
                    "operation_attachments",
                    db.snapshot(
                        "operation_attachments",
                        "raw_data_id IN (SELECT id FROM raw_data WHERE bank_account_id = ?)",
                        [account_id],
                    ),
                ),
            ]
            db.delete_account(account_id)
        else:
            db = self._stock
            copies = [
                ("portfolio", db.snapshot("portfolio", "id = ?", [account_id])),
                ("portfolio_ticker", db.snapshot("portfolio_ticker", "portfolio_id = ?", [account_id])),
                ("portfolio_transaction", db.snapshot("portfolio_transaction", "portfolio_id = ?", [account_id])),
                (
                    "transaction_attachments",
                    db.snapshot(
                        "transaction_attachments",
                        "transaction_id IN (SELECT id FROM portfolio_transaction WHERE portfolio_id = ?)",
                        [account_id],
                    ),
                ),
            ]
            db.delete_portfolio(account_id)
        self._changed(lambda: self._restore(db, copies))

    @staticmethod
    def _restore(db: BankDB | StockDB, copies: list[tuple[str, list[Row]]]) -> None:
        for table, rows in copies:
            db.restore(table, rows)

    # ------------------------------------------------------------------ opérations bancaires

    def operations(self) -> list[Row]:
        return self._bank.operations()

    @staticmethod
    def _check_date(value: str) -> str:
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError:
            raise UserError("Choisissez une date valide.") from None

    def operation_save(self, operation_id: int | None, values: Row) -> int:
        """Crée ou modifie une opération. Le montant est négatif pour une dépense."""
        amount = round(float(values["amount"] or 0), 2)
        if not amount:
            raise UserError("Indiquez un montant.")
        self._bank.account(values["account_id"])
        changes = {
            "bank_account_id": values["account_id"],
            "operation_date": self._check_date(values["date"]),
            "label": values["label"].strip() or "Sans libellé",
            "amount": amount,
            "comment": values["comment"].strip() or None,
        }
        if operation_id is None:
            operation_id = self._bank.add_operations([changes])[0]
            self._bank.set_category([operation_id], values["sub_category_id"])
            created = operation_id
            self._changed(lambda: self._bank.delete_operations([created]))
        else:
            before = self._bank.snapshot("raw_data", "id = ?", [operation_id])
            self._bank.update_operation(operation_id, changes)
            self._bank.set_category([operation_id], values["sub_category_id"])
            self._changed(lambda: self._bank.restore("raw_data", before))
        return operation_id

    def operations_classify(self, ids: list[int], sub_category_id: int | None) -> None:
        before = self._copies(self._bank, "raw_data", "id", ids)
        self._bank.set_category(ids, sub_category_id)
        self._changed(lambda: self._bank.restore("raw_data", before))

    @staticmethod
    def _copies(db: BankDB | StockDB, table: str, column: str, ids: list[int]) -> list[Row]:
        """Copie les lignes demandées, par paquets : SQLite limite le nombre de paramètres."""
        rows = []
        for start in range(0, len(ids), 500):
            part = ids[start : start + 500]
            rows += db.snapshot(table, f"{column} IN ({', '.join('?' * len(part))})", part)
        return rows

    def operations_delete(self, ids: list[int]) -> None:
        copies = [
            ("raw_data", self._copies(self._bank, "raw_data", "id", ids)),
            ("operation_attachments", self._copies(self._bank, "operation_attachments", "raw_data_id", ids)),
        ]
        self._bank.remember_deleted(ids)
        self._bank.delete_operations(ids)

        def undo() -> None:
            self._restore(self._bank, copies)
            self._bank.forget_deleted(ids)

        self._changed(undo)

    # ------------------------------------------------------------------ opérations en bourse

    def transactions(self) -> list[Row]:
        rows = self._stock.transactions()
        for row in rows:
            row["name"] = row["name"] or row["ticker"]
        return rows[::-1]

    def transaction_save(self, transaction_id: int | None, values: Row) -> int:
        """Crée ou modifie une transaction. Montants positifs, dans la devise du placement."""
        kind = values["type"]
        self._stock.portfolio(values["portfolio_id"])
        row = {
            "portfolio_id": values["portfolio_id"],
            "type": kind,
            "date": self._check_date(values["date"]),
            "ticker": values["ticker"] if kind in WITH_STOCK else None,
            "amount": round(float(values["amount"] or 0), 2),
            "price": float(values["price"] or 0) if kind in TRADES else None,
            "fee": round(float(values["fee"] or 0), 2),
            "comment": values["comment"].strip(),
        }
        try:
            stock_importer.check(row)
        except ValueError as error:
            message = str(error)
            raise UserError(message[0].upper() + message[1:] + ".") from None

        if row["ticker"] and row["ticker"] not in self._stock.known_tickers():
            prices.add_stock(self._stock, row["ticker"])

        if transaction_id is None:
            transaction_id = self._stock.add_transactions([row])[0]
            created = transaction_id
            self._changed(lambda: self._stock.delete_transactions([created]))
        else:
            before = self._stock.snapshot("portfolio_transaction", "id = ?", [transaction_id])
            self._stock.update_transaction(transaction_id, row)
            self._changed(lambda: self._stock.restore("portfolio_transaction", before))
        return transaction_id

    def transactions_delete(self, ids: list[int]) -> None:
        copies = [
            ("portfolio_transaction", self._copies(self._stock, "portfolio_transaction", "id", ids)),
            ("transaction_attachments", self._copies(self._stock, "transaction_attachments", "transaction_id", ids)),
        ]
        self._stock.delete_transactions(ids)
        self._changed(lambda: self._restore(self._stock, copies))

    def search_stock(self, text: str) -> list[Row]:
        return prices.search(text.strip()) if len(text.strip()) >= 2 else []

    # ------------------------------------------------------------------ justificatifs

    def _files_db(self, kind: str) -> BankDB | StockDB:
        return self._bank if kind == "bank" else self._stock

    def files(self, kind: str, owner_id: int) -> list[Row]:
        return self._files_db(kind).files(owner_id)

    def file_add(self, kind: str, owner_id: int, name: str, content: str) -> None:
        data = base64.b64decode(content)
        if len(data) > MAX_FILE_SIZE:
            raise UserError("Ce fichier dépasse 25 Mo.")
        self._files_db(kind).add_file(owner_id, Path(name).name, data)
        self._changed()

    def file_delete(self, kind: str, file_id: int) -> None:
        table = "operation_attachments" if kind == "bank" else "transaction_attachments"
        db = self._files_db(kind)
        before = db.snapshot(table, "id = ?", [file_id])
        db.delete_file(file_id)
        self._changed(lambda: db.restore(table, before))

    def file_open(self, kind: str, file_id: int) -> None:
        """Ouvre une copie temporaire du justificatif avec le logiciel habituel."""
        found = self._files_db(kind).file(file_id)
        if not found:
            raise UserError("Ce justificatif n'existe plus.")
        name = safe_name(found["name"])
        # Un justificatif est un document : on n'ouvre jamais un programme
        if name.rpartition(".")[2].lower() not in {
            "pdf", "png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff", "heic", "txt", "csv",
            "doc", "docx", "odt", "xls", "xlsx", "ods", "eml", "msg",
        }:  # fmt: skip
            raise UserError("Ce type de fichier ne peut pas être ouvert depuis InsightBank.")
        path = Path(tempfile.mkdtemp(prefix="insightbank_justificatif_")) / name
        path.write_bytes(found["data"])
        self._open(path)

    # ------------------------------------------------------------------ catégories

    def _category(self, category_id: int) -> Row:
        for category in self._bank.categories():
            if category["id"] == category_id:
                return category
        raise UserError("Cette catégorie n'existe plus.")

    @staticmethod
    def _check_free(name: str, others: list[Row], current: int = 0) -> str:
        name = " ".join(str(name).split())
        if not name:
            raise UserError("Donnez un nom.")
        if any(row["name"].casefold() == name.casefold() and row["id"] != current for row in others):
            raise UserError(f"« {name} » existe déjà.")
        return name

    def category_create(self, name: str, flow_type: str) -> int:
        name = self._check_free(name, self._bank.categories())
        new_id = self._bank.add_category(name, flow_type)
        self._changed()
        return new_id

    def category_rename(self, category_id: int, name: str) -> None:
        old = self._category(category_id)["name"]
        name = self._check_free(name, self._bank.categories(), category_id)
        self._bank.rename_category(category_id, name)
        self._rename_in_rules(lambda rule: rule.get("target_category") == old, {"target_category": name})
        self._changed()

    def sub_category_create(self, category_id: int, name: str) -> int:
        name = self._check_free(name, self._category(category_id)["children"])
        new_id = self._bank.add_sub_category(category_id, name)
        self._changed()
        return new_id

    def sub_category_rename(self, category_id: int, sub_category_id: int, name: str) -> None:
        category = self._category(category_id)
        old = next((child["name"] for child in category["children"] if child["id"] == sub_category_id), None)
        name = self._check_free(name, category["children"], sub_category_id)
        self._bank.rename_sub_category(sub_category_id, name)
        self._rename_in_rules(
            lambda rule: rule.get("target_category") == category["name"] and rule.get("target_subcategory") == old,
            {"target_subcategory": name},
        )
        self._changed()

    def _rename_in_rules(self, concerned: Callable[[Row], bool], changes: Row) -> None:
        rules = [{**rule, **changes} if concerned(rule) else rule for rule in self._config["custom_rules"]]
        if rules != self._config["custom_rules"]:
            self._config = update_config(custom_rules=rules)

    def category_delete(self, category_id: int, sub_category_id: int | None, move_to: int | None) -> None:
        """Supprime une catégorie, ou une seule de ses sous-catégories. Ses opérations vont dans `move_to`."""
        category = self._category(category_id)
        removed = [child["id"] for child in category["children"] if sub_category_id in (None, child["id"])]
        if move_to in removed:
            raise UserError("Choisissez une autre catégorie pour ces opérations.")
        operations = self._copies(self._bank, "raw_data", "sub_category_id", removed)
        copies = [
            ("categories", self._bank.snapshot("categories", "id = ?", [category_id])),
            ("sub_categories", self._bank.snapshot("sub_categories", "category_id = ?", [category_id])),
            ("raw_data", operations),
        ]
        if move_to is not None:
            self._bank.set_category([row["id"] for row in operations], move_to)
        if sub_category_id is None:
            self._bank.delete_category(category_id)
        else:
            self._bank.delete_sub_category(sub_category_id)
        self._changed(lambda: self._restore(self._bank, copies))

    # ------------------------------------------------------------------ règles et réglages

    def settings_save(self, changes: Row) -> None:
        allowed = {}
        if changes.get("currency") in CURRENCIES:
            prices.add_currency(self._stock, changes["currency"])
            allowed["currency"] = changes["currency"]
        if changes.get("benchmark") in BENCHMARKS:
            allowed["benchmark"] = changes["benchmark"]
        if isinstance(changes.get("smart"), bool):
            allowed["smart_categorization_enabled"] = changes["smart"]
        self._config = update_config(**allowed)
        self._cache.clear()

    def rule_save(self, position: int | None, conditions: list[Row], sub_category_id: int | None) -> int:
        """
        Ajoute une règle, ou remplace celle qui est à `position`.

        L'applique aux opérations à classer, et renvoie combien elle en a classé.
        """
        conditions = [
            {**condition, "values": [str(v).strip() for v in condition["values"] if str(v).strip()]}
            for condition in conditions
        ]
        if not conditions or not all(condition["values"] for condition in conditions):
            raise UserError("Indiquez le texte ou le montant à reconnaître.")
        target = next(
            (
                (category["name"], child["name"])
                for category in self._bank.categories()
                for child in category["children"]
                if child["id"] == sub_category_id
            ),
            None,
        )
        if not target:
            raise UserError("Choisissez une catégorie.")
        rule = {"conditions": conditions, "target_category": target[0], "target_subcategory": target[1]}
        rules = list(self._config["custom_rules"])
        if position is None:
            rules.append(rule)
        elif 0 <= position < len(rules):
            rules[position] = rule
        else:
            raise UserError("Cette règle n'existe plus.")
        self._config = update_config(custom_rules=rules)
        ids = [row["id"] for row in self._bank.unclassified() if rule_matches(rule, row)]
        self._bank.set_category(ids, sub_category_id)
        self._changed()
        return len(ids)

    def rule_delete(self, position: int) -> None:
        before = list(self._config["custom_rules"])
        self._config = update_config(custom_rules=[rule for i, rule in enumerate(before) if i != position])

        def undo() -> None:
            self._config = update_config(custom_rules=before)

        self._changed(undo)

    # ------------------------------------------------------------------ import de fichiers

    def import_read(self, kind: str, files: list[Row]) -> Row:
        """
        Lit les fichiers et reconnaît leur origine, sans rien enregistrer.

        Renvoie une section par compte trouvé : un export Trade Republic peut contenir un compte-titres et un PEA.
        """
        sections: dict[str, Row] = {}
        for file in files:
            data = base64.b64decode(file["data"])
            read = bank_importer.read_statement if kind == "bank" else stock_importer.read_transactions
            for found in read(file["name"], data):
                if kind == "bank":
                    known = {"BNP Paribas": "bnp"}.get(found["format"], found["format"])
                    found["key"] = f"{known}:{found['number']}" if found["number"] else "excel"
                    found["name"] = found["product"] or found["format"]
                    ending = f"{found['product'] or 'compte'} se terminant par {found['number']}"
                    found["label"] = ending if found["number"] else ""
                else:
                    found["name"] = found["label"] or found["format"]
                section = sections.setdefault(
                    found["key"],
                    {
                        **{key: found[key] for key in ("key", "format", "label", "currency", "name")},
                        "parts": [],
                        "rejected": [],
                        "ignored": {},
                    },
                )
                section["parts"].append(found["rows"])
                section["rejected"] += [{**row, "file": file["name"]} for row in found["rejected"]]
                for reason, count in found.get("ignored", {}).items():
                    section["ignored"][reason] = section["ignored"].get(reason, 0) + count
        self._merge_unnumbered(sections)
        token = uuid.uuid4().hex
        self._imports = {token: {"kind": kind, "sections": sections}}
        single = len(sections) == 1
        return {
            "token": token,
            "sections": [
                self._import_section(kind, s, self._import_target(kind, s, single)) for s in sections.values()
            ],
        }

    @staticmethod
    def _merge_unnumbered(sections: dict[str, Row]) -> None:
        """Un relevé sans numéro de compte, déposé avec ceux d'un seul compte de la même banque, en fait partie."""
        alone = sections.get("excel")
        same = [s for s in sections.values() if alone and s is not alone and s["format"] == alone["format"]]
        if len(same) == 1:
            same[0]["parts"] += alone["parts"]
            same[0]["rejected"] += alone["rejected"]
            del sections["excel"]

    def import_target(self, token: str, section_key: str, target: int | str | None) -> Row:
        """Change la destination d'une section : un compte, `new` pour en créer un, ou `skip`."""
        pending = self._pending_import(token)
        return self._import_section(pending["kind"], pending["sections"][section_key], target)

    def _pending_import(self, token: str) -> Row:
        if token not in self._imports:
            raise UserError("Cet import a expiré. Choisissez à nouveau vos fichiers.")
        return self._imports[token]

    def _import_target(self, kind: str, section: Row, single: bool) -> int | str | None:
        """Destination proposée ; None si on ne peut pas deviner."""
        places = self._bank.accounts() if kind == "bank" else self._stock.portfolios()
        if not places:
            return "new"
        for place in places:
            if place["source"] == section["key"] != "excel":
                return place["id"]
        free = [place for place in places if not place["source"] or section["key"] == "excel"]
        if kind == "bank":
            # Le compte qui contient déjà des opérations de ce relevé
            for place in free:
                rows = [dict(row) for part in section["parts"] for row in part]
                duplicates.mark(rows, self._bank.existing(place["id"]))
                if any(row["status"] == "known" for row in rows):
                    return place["id"]
            # Sinon on ne devine que si le doute n'est pas permis : un livret irait dans le compte courant
            sure = len(places) == 1 and single and (not places[0]["operations"] or section["key"] == "excel")
            return places[0]["id"] if sure else None
        if section["key"].startswith("trade_republic"):
            wants_pea = section["key"].endswith(":PEA")
            free = [p for p in free if ("PEA" in re.split(r"\W+", p["name"].upper())) == wants_pea]
        return free[0]["id"] if len(free) == 1 else None

    def _import_section(self, kind: str, section: Row, target: int | str | None) -> Row:
        section["target"] = target
        ignored, rows = dict(section["ignored"]), []
        if target not in (None, "skip"):
            if kind == "bank":
                rows = self._bank_section(section, target)
            else:
                rows, more = self._stock_section(section, target)
                ignored |= more
        section["rows"] = rows
        shown = (
            "date", "label", "raw_label", "comment", "amount", "status", "known_date", "warning", "sub_category_id",
            "found_by", "type", "ticker", "price", "fee", "name",
        )  # fmt: skip
        return {
            "key": section["key"],
            "format": section["format"],
            "label": section["label"],
            "currency": section["currency"],
            "count": sum(map(len, section["parts"])),
            "target": target,
            "suggested_name": self._free_name(section["name"]),
            "rows": [{"index": i, **{key: row.get(key) for key in shown}} for i, row in enumerate(rows)],
            "rejected": section["rejected"],
            "ignored": ignored,
        }

    def _free_name(self, name: str) -> str:
        used = {row["name"].casefold() for row in [*self._bank.accounts(), *self._stock.portfolios()]}
        return next(n for n in (name, *(f"{name} {i}" for i in range(2, 100))) if n.casefold() not in used)

    def _bank_section(self, section: Row, target: int | str) -> list[Row]:
        account_id = target if isinstance(target, int) else None
        existing = self._bank.existing(account_id) if account_id else []
        classifier = Classifier(self._bank, self._config["custom_rules"], self._config["smart_categorization_enabled"])
        rows: list[Row] = []
        for part in section["parts"]:  # le deuxième fichier peut répéter des opérations du premier
            part = [dict(row) for row in part]
            duplicates.mark(part, [*existing, *rows])
            rows += part
        for row in rows:
            row["sub_category_id"], row["found_by"] = classifier.find(account_id, row)
        return sorted(rows, key=lambda row: row["date"], reverse=True)

    def _stock_section(self, section: Row, target: int | str) -> tuple[list[Row], dict[str, int]]:
        portfolio_id = target if isinstance(target, int) else None
        currency = self._stock.portfolio(portfolio_id)["currency"] if portfolio_id else section["currency"]
        existing = self._stock.transactions(portfolio_id) if portfolio_id else []
        rows, ignored = stock_importer.to_portfolio(
            self._stock,
            [row for part in section["parts"] for row in part],
            currency,
            existing,
            lambda symbol, name: prices.find_stock(self._stock, symbol, name),
        )
        return rows[::-1], ignored

    def import_apply(self, token: str, choices: dict[str, Row]) -> Row:
        """
        Enregistre les lignes choisies. `choices` donne pour chaque section `rows` (positions), `name` si le compte
        est à créer, et `categories` (position vers sous-catégorie) pour la banque.
        """
        pending = self._pending_import(token)
        kind, added, to_classify, undo = pending["kind"], 0, 0, []
        chosen = []
        for key, choice in choices.items():
            section = pending["sections"][key]
            if section["target"] is None:
                raise UserError("Choisissez où ranger chaque compte du fichier.")
            if section["target"] == "skip":
                continue
            wanted = sorted({i for i in choice["rows"] if 0 <= i < len(section["rows"])}, reverse=True)
            rows = [{**section["rows"][i], "index": i} for i in wanted]
            rows = [row for row in rows if row["status"] != "error"]
            if rows:
                name = self._check_name(choice.get("name") or "") if section["target"] == "new" else None
                chosen.append((section, choice, rows, name))
        if not chosen:
            raise UserError("Aucune opération n'est cochée.")
        names = [name.casefold() for *_, name in chosen if name]
        if len(set(names)) < len(names):
            raise UserError("Donnez un nom différent à chaque compte.")

        db = self._bank if kind == "bank" else self._stock
        for section, choice, rows, name in chosen:
            place = section["target"]
            if name:
                place = (self._bank.add_account if kind == "bank" else self._stock.add_portfolio)(
                    name, section["currency"]
                )
                delete = self._bank.delete_account if kind == "bank" else self._stock.delete_portfolio
                undo.append(partial(delete, place))
            elif section["key"] != "excel":
                table = "bank_accounts" if kind == "bank" else "portfolio"
                undo.append(partial(db.restore, table, db.snapshot(table, "id = ?", [place])))
            if section["key"] != "excel":
                db.set_source(place, section["key"])
            if kind == "bank":
                ids = self._add_bank_rows(place, rows, choice.get("categories") or {})
                to_classify += sum(1 for row in rows if not row["sub_category_id"])
                undo.insert(0, partial(self._bank.delete_operations, ids))
            else:
                ids = self._stock.add_transactions([{**row, "portfolio_id": place} for row in rows])
                undo.insert(0, partial(self._stock.delete_transactions, ids))
            added += len(ids)
        self._imports = {}

        def undo_all() -> None:
            for step in undo:
                step()

        self._changed(undo_all)
        return {"added": added, "to_classify": to_classify}

    def _add_bank_rows(self, account_id: int, rows: list[Row], categories: dict[str, int | None]) -> list[int]:
        ids = self._bank.add_operations(
            [
                {**row, "bank_account_id": account_id, "operation_date": row["date"], "sub_category_id": None}
                for row in rows
            ]
        )
        by_target: dict[int, list[int]] = {}
        for row, new_id in zip(rows, ids, strict=True):
            row["sub_category_id"] = categories.get(str(row["index"]), row["sub_category_id"])
            if row["sub_category_id"]:
                by_target.setdefault(row["sub_category_id"], []).append(new_id)
        for target, concerned in by_target.items():
            self._bank.set_category(concerned, target)
        return ids

    def import_template(self, kind: str) -> str | None:
        """Enregistre et ouvre un classeur vide avec les bonnes colonnes, pour une banque ou un courtier inconnu."""
        path = self._save_as(f"Modèle import {'banque' if kind == 'bank' else 'bourse'}", "xlsx")
        if path is None:
            return None
        self._write(path, lambda target: write_template(target, *TEMPLATES[kind]))
        self._open(path)
        return path.name

    # ------------------------------------------------------------------ graphiques

    def bank_chart(self) -> Row:
        """Totaux mensuels de chaque compte, convertis dans la devise choisie. Dépenses et revenus positifs."""
        return self._cached("bank_chart", self._bank_chart)

    def _bank_chart(self) -> Row:
        target, rates, rows = self._config["currency"], {}, []
        for row in self._bank.monthly_totals().to_dict("records"):
            month = f"{row['year']}-{row['month']:02d}-28"
            key = (row["currency"], month)
            if key not in rates:
                rates[key] = self._stock.rate(row["currency"], target, month) or 1.0
            sign = 1 if row["type"] == "income" else -1
            ids = [None if pd.isna(row[key]) else int(row[key]) for key in ("category_id", "sub_category_id")]
            amount = round(sign * row["amount"] * rates[key], 2)
            rows.append([row["account_id"], row["type"], *ids, row["year"], row["month"], amount])
        return {"currency": target, "rows": rows}

    def stock_chart(self, portfolio_id: int | None) -> Row | None:
        """Toutes les courbes d'un placement, ou de l'ensemble si `portfolio_id` est vide."""
        return self._cached(("stock_chart", portfolio_id), lambda: self._stock_chart(portfolio_id))

    def _stock_chart(self, portfolio_id: int | None) -> Row | None:
        tracker, missing = self._tracker(portfolio_id)
        if tracker is None or not len(tracker.ticker_prices.columns):
            return None
        names = {row["ticker"]: row["name"] for row in self._stock.stocks()}
        currency = self._stock.portfolio(portfolio_id)["currency"] if portfolio_id else self._config["currency"]
        values, invested = tracker.ticker_values.iloc[-1], tracker.ticker_investments.iloc[-1]
        cash = float(tracker.portfolio_cash.iloc[-1])
        trades = tracker.transactions[tracker.transactions["type"].isin(TRADES)]
        monthly = tracker.portfolio_monthly_returns
        dividends = tracker.transactions[tracker.transactions["type"] == "dividend"]
        this_year = dividends[dividends["date"].dt.year == date.today().year]
        return {
            "currency": currency,
            "benchmark": BENCHMARKS.get(self._config["benchmark"], self._config["benchmark"]),
            "start": tracker.index[0].strftime("%Y-%m-%d"),
            "missing": [names.get(ticker, ticker) for ticker in missing],
            "summary": {
                "value": float(values.sum()) + max(0.0, cash),
                "stocks": float(values.sum()),
                "cash": cash,
                "invested": float(invested.sum()),
                "gain": float(tracker.portfolio_total_gains.iloc[-1]),
                "gain_pct": float(tracker.portfolio_pct.iloc[-1]),
                "benchmark_gain": None if tracker.benchmark_gains is None else tracker.benchmark_gains.iloc[-1],
                "dividends": float(tracker.portfolio_dividends.iloc[-1]),
                "dividends_year": float((this_year["amount"] - this_year["fee"]).sum()),
            },
            "risk": {
                "volatility": tracker.volatility_portfolio,
                "sharpe": tracker.sharpe_ratio,
                "sortino": tracker.sortino_ratio,
                "correlation": tracker.weighted_average_correlation,
            },
            "gross": _series(tracker.portfolio_values + tracker.portfolio_cash.clip(lower=0)),
            "values": _series(tracker.portfolio_values),
            "deposits": _series(tracker.portfolio_deposit),
            "gains": _series(tracker.portfolio_total_gains),
            "gains_pct": _series(tracker.portfolio_pct),
            "benchmark_gains": _series(tracker.benchmark_gains),
            "benchmark_pct": _series(tracker.benchmark_pct),
            "benchmark_prices": _series(tracker.benchmark_prices),
            "dividends": _series(tracker.portfolio_dividends),
            "monthly": [[day.strftime("%Y-%m-01"), round(float(value), 2)] for day, value in monthly.items()],
            "correlation": {
                "names": [names.get(ticker, ticker) for ticker in tracker.correlation.columns],
                "values": tracker.correlation.values.tolist(),
            },
            "tickers": [
                {
                    "ticker": ticker,
                    "name": names.get(ticker, ticker),
                    "open": bool(values[ticker] > 0),
                    "value": float(values[ticker]),
                    "invested": float(invested[ticker]),
                    "shares": float(tracker.ticker_shares[ticker].iloc[-1]),
                    "values": _series(tracker.ticker_values[ticker]),
                    "investments": _series(tracker.ticker_investments[ticker]),
                    "dividends": _series(tracker.ticker_dividends[ticker]),
                    "prices": tracker.ticker_prices[ticker].astype(float).round(4).tolist(),
                }
                for ticker in tracker.ticker_prices.columns
            ],
            "trades": [
                {
                    "ticker": row["ticker"],
                    "type": row["type"],
                    "date": row["date"].strftime("%Y-%m-%d"),
                    "amount": row["amount"],
                }
                for _, row in trades.iterrows()
            ],
        }

    def _wealth(self) -> Row | None:
        return self._cached(
            "wealth",
            lambda: compute_wealth(self._bank, self._stock, self._config["currency"], self._config["benchmark"]),
        )

    def wealth_chart(self) -> Row | None:
        data = self._wealth()
        if data is None:
            return None
        accounts, total, growth = data["all_accounts_df"], data["heritage_series"], data["yearly_growth"]
        year_start = total[total.index < pd.Timestamp(date.today().year, 1, 1)]
        return {
            "currency": self._config["currency"],
            "start": total.index[0].strftime("%Y-%m-%d"),
            "total": _series(total),
            "since_january": float(total.iloc[-1] - (year_start.iloc[-1] if len(year_start) else total.iloc[0])),
            "accounts": [
                {"name": name, "values": _series(accounts[name]), **data["account_distribution"][name]}
                for name in accounts.columns
            ],
            "years": [
                {"year": year, "gain": row["gain_loss"], "pct": row["percentage_change"]}
                for year, row in growth.iterrows()
            ],
        }

    # ------------------------------------------------------------------ cours de bourse

    def refresh_start(self) -> None:
        """Met à jour les cours en arrière-plan."""
        if self._refresh["running"]:
            return
        self._refresh["running"] = True

        currencies = {self._config["currency"], *(account["currency"] for account in self._bank.accounts())}

        def task() -> None:
            failed: list[str] = []
            try:
                failed = prices.refresh(self._stock, currencies)
            except Exception:
                log_error(traceback.format_exc())
                failed = ["tous"]
            finally:
                with self._lock:
                    self._cache.clear()
                    self._refresh = {"running": False, "failed": failed, "done": self._refresh["done"] + 1}

        threading.Thread(target=task, daemon=True).start()

    def refresh_status(self) -> Row:
        return dict(self._refresh)

    # ------------------------------------------------------------------ bilans

    def _save_as(self, name: str, extension: str) -> Path | None:
        """Demande où enregistrer un fichier ; None si l'utilisateur annule. L'application n'en garde pas de copie."""
        folder = next((str(p.parent) for d in self._config["downloads"] if (p := Path(d["path"])).parent.is_dir()), "")
        if not folder and (Path.home() / "Downloads").is_dir():
            folder = str(Path.home() / "Downloads")
        chosen = self._choose_file(folder, f"{safe_name(name)}.{extension}", FILE_TYPES[extension])
        if not chosen:
            return None
        path = Path(chosen)
        return path if path.suffix.lower() == f".{extension}" else path.with_name(f"{path.name}.{extension}")

    @staticmethod
    def _write(path: Path, write: Callable[[Path], None]) -> None:
        try:
            write(path)
        except (OSError, FileCreateError):
            raise UserError(
                f"« {path.name} » n'a pas pu être enregistré. Fermez-le s'il est ouvert, ou prenez un autre dossier."
            ) from None

    def report(self, kind: str, item_id: int | None, year: int | None, file_format: str) -> str | None:
        """Crée un bilan (`xlsx` ou `html`) à l'endroit choisi, et renvoie son nom ; None si l'utilisateur annule."""
        with self._lock:
            create = {"bank": self._bank_report, "stock": self._stock_report, "wealth": self._wealth_report}[kind]
            name, write = create(item_id, year, file_format)
        path = self._save_as(name, file_format)  # hors du verrou : la fenêtre peut rester ouverte longtemps
        if path is None:
            return None
        with self._lock:
            self._write(path, write)
            others = [d for d in self._config["downloads"] if d["path"] != str(path)]
            entry = {"path": str(path), "date": datetime.now().isoformat(timespec="minutes")}
            self._config = update_config(downloads=[entry, *others][:MAX_DOWNLOADS])
        return path.name

    def _html(self, title: str, route: str, responses: Row) -> Callable[[Path], None]:
        state = self.state()
        state["settings"]["autobackup"] = None  # ce dossier ne regarde pas ceux à qui le bilan est envoyé
        responses = _clean({"state": state, **responses})
        return lambda path: write_html_report(path, title, route, responses)

    def _bank_report(self, account_id: int, year: int | None, file_format: str):
        account = self._bank.account(account_id)
        name = f"{account['name']} {year or 'toutes les années'}"
        if file_format == "html":
            chart = self.bank_chart()
            rows = [row for row in chart["rows"] if row[0] == account_id and year in (None, row[4])]
            route = f"banque?compte={account_id}" + (f"&annee={year}" if year else "")
            return name, self._html(name, route, {"bank_chart": {**chart, "rows": rows}})
        frame = self._bank.operations_frame(account_id)
        if frame.empty or (year and not (frame["operation_date"].dt.year == year).any()):
            raise UserError("Il n'y a aucune opération sur cette période.")
        return name, lambda path: write_bank_report(frame, path, currency_symbol(account["currency"]), year)

    def _stock_report(self, portfolio_id: int | None, year: int | None, file_format: str):
        name = self._stock.portfolio(portfolio_id)["name"] if portfolio_id else "Tous les placements"
        chart = self.stock_chart(portfolio_id)
        if chart is None:
            raise UserError("Il n'y a encore aucun titre dans ce placement.")
        if file_format == "html":
            return name, self._html(name, f"bourse?placement={portfolio_id or ''}", {"stock_chart": chart})
        tracker, _ = self._tracker(portfolio_id)
        symbol = currency_symbol(chart["currency"])
        return name, lambda path: StockExcelGenerator(tracker, path, symbol, name).generate_report()

    def _wealth_report(self, _item: None, _year: None, file_format: str):
        data = self._wealth()
        if data is None:
            raise UserError("Ajoutez d'abord des opérations.")
        if file_format == "html":
            return "Patrimoine", self._html("Patrimoine", "patrimoine", {"wealth_chart": self.wealth_chart()})
        return "Patrimoine", lambda path: write_wealth_report(data, path, currency_symbol(self._config["currency"]))

    def downloads(self) -> list[Row]:
        """Derniers bilans téléchargés. Seul leur emplacement est retenu : ils ont pu être déplacés depuis."""
        return [
            {"name": path.name, "folder": str(path.parent), "date": entry["date"], "exists": path.is_file()}
            for entry in self._config["downloads"]
            for path in [Path(entry["path"])]
        ]

    def download_open(self, position: int, in_folder: bool) -> None:
        """Ouvre un bilan téléchargé, ou le montre dans son dossier."""
        entries = self._config["downloads"]
        path = Path(entries[position]["path"]) if 0 <= position < len(entries) else None
        if path is None or not path.is_file():
            raise UserError("Ce fichier a été déplacé ou supprimé.")
        if not in_folder:
            self._open(path)
        elif sys.platform == "win32" and not os.environ.get("INSIGHTBANK_NO_OPEN"):
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            self._open(path.parent)

    @staticmethod
    def _open(path: Path) -> None:
        """Ouvre un fichier avec le logiciel habituel de l'ordinateur."""
        if os.environ.get("INSIGHTBANK_NO_OPEN"):
            return
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])

    # ------------------------------------------------------------------ sauvegarde

    def _backup_content(self) -> bytes:
        """Toutes les données et les règles, dans un fichier compressé, et chiffré s'il y a un mot de passe."""
        with self._lock:
            content = {
                "format": BACKUP_FORMAT,
                "bank_database": self._bank.export_tables(),
                "stock_database": self._stock.export_tables(),
                "settings": {
                    key: self._config[key]
                    for key in ("custom_rules", "smart_categorization_enabled", "benchmark", "currency")
                },
            }
        text = json.dumps(content, ensure_ascii=False).encode("utf-8")
        return encrypted_zip.pack("sauvegarde.json", text, self._password)

    def backup_export(self) -> str | None:
        """Enregistre une sauvegarde à l'endroit choisi."""
        path = self._save_as(f"Sauvegarde InsightBank {datetime.now():%Y-%m-%d %H-%M}", "zip")
        if path is None:
            return None
        content = self._backup_content()
        self._write(path, lambda target: target.write_bytes(content))
        return path.name

    def autobackup_start(self) -> str | None:
        """Choisit le dossier des sauvegardes automatiques et y fait la première. Il faut un mot de passe."""
        if not self._password:
            raise UserError("Choisissez d'abord un mot de passe : il protège ces sauvegardes.")
        current = self._config["autobackup"]
        folder = self._choose_folder(current["folder"] if current else os.environ.get("ONEDRIVE", ""))
        if not folder:
            return None
        name = self._autobackup_write(Path(folder))
        with self._lock:
            self._config = update_config(autobackup={"folder": str(folder), "last": _now()})
        return name

    def autobackup_stop(self) -> None:
        self._config = update_config(autobackup=None)

    def autobackup_run(self) -> str | None:
        """Appelée à l'ouverture puis de temps en temps : fait la sauvegarde si la dernière a plus d'une semaine."""
        settings = self._config["autobackup"]
        if not settings or not self._password:
            return None
        age = datetime.now() - datetime.fromisoformat(settings["last"])
        if timedelta(0) <= age < BACKUP_EVERY or not self._backing_up.acquire(blocking=False):
            return None
        try:
            name = self._autobackup_write(Path(settings["folder"]))
            with self._lock:
                self._config = update_config(autobackup={**settings, "last": _now()})
            return name
        finally:
            self._backing_up.release()

    def _autobackup_write(self, folder: Path) -> str:
        if not folder.is_dir():
            raise UserError(f"Sauvegarde automatique impossible : le dossier « {folder} » est introuvable.")
        path = folder / f"InsightBank automatique {datetime.now():%Y-%m-%d %H-%M-%S}.zip"
        temporary = path.with_suffix(".tmp")
        content = self._backup_content()
        try:
            temporary.write_bytes(content)
            temporary.replace(path)
            # Les dates du nom se rangent dans l'ordre ; on ne touche à aucun autre fichier du dossier
            mine = sorted(p for p in folder.iterdir() if AUTO_NAME.fullmatch(p.name))
            for old in mine[:-MAX_BACKUPS]:
                old.unlink()
        except OSError:
            raise UserError(f"Sauvegarde automatique impossible : « {folder} » ne se laisse pas modifier.") from None
        return path.name

    # ------------------------------------------------------------------ mot de passe

    def lock_state(self) -> bool:
        """Vrai tant que le mot de passe n'a pas été donné."""
        return self._locked

    def unlock(self, password: str) -> None:
        with self._lock:
            if not self._locked:
                return
            vault = self._password_file.open(str(password))
            if vault:
                self._vault = vault
                self._open_databases()  # chiffre aussi ce qui ne l'est pas encore
                self._password, self._locked = str(password), False
                return
        time.sleep(1)  # décourage les essais en série
        raise UserError("Ce n'est pas le bon mot de passe.")

    def password_save(self, password: str, current: str | None) -> None:
        """Crée le mot de passe et chiffre les données, ou le change si l'ancien est le bon."""
        self._check_current(current)
        password = str(password)
        if self._vault:
            self._password_file.change(self._vault, password)
            self._password = password
            for database in (self._bank, self._stock):
                database.flush(force=True)  # y recopie la nouvelle serrure
            return
        vault = self._password_file.create(password)
        try:
            for database in (self._bank, self._stock):
                database.protect(vault)
        except Exception as error:
            self._unprotect()
            log_error(traceback.format_exc())
            raise UserError("Vos données n'ont pas pu être chiffrées. Rien n'a changé.") from error
        self._vault, self._password = vault, password

    def _unprotect(self) -> None:
        for database in (self._bank, self._stock):
            database.unprotect()
        self._password_file.remove()  # en dernier : tant qu'un fichier est chiffré, il faut pouvoir l'ouvrir

    def password_remove(self, current: str) -> None:
        """Remet les données en clair. Les sauvegardes automatiques s'arrêtent : il leur faut un mot de passe."""
        self._check_current(current)
        self._unprotect()
        self._vault = self._password = None
        self._config = update_config(autobackup=None)

    def _check_current(self, current: str | None) -> None:
        if self._password_file.exists() and not self._password_file.open(str(current or "")):
            time.sleep(1)
            raise UserError("Le mot de passe actuel n'est pas le bon.")

    # ------------------------------------------------------------------ restauration

    def backup_part(self, content: str, first: bool) -> None:
        """Reçoit un morceau de sauvegarde : le fichier entier peut être trop gros pour un seul message."""
        if first:
            self._received.clear()
        self._received += base64.b64decode(content)

    def backup_import(self, password: str | None = None) -> bool:
        """
        Remplace toutes les données par celles de la sauvegarde reçue. L'état actuel est copié avant.

        Accepte les fichiers .zip, et les .json des anciennes versions. Renvoie False s'il faut un mot de passe.
        """
        content = bytes(self._received)
        try:
            if encrypted_zip.is_zip(content):
                content = encrypted_zip.unpack(content, password or self._password)
            data = json.loads(content)
            bank, stock = data["bank_database"], data.get("stock_database") or {}
        except encrypted_zip.WrongPassword:
            if password:
                raise UserError("Ce n'est pas le mot de passe de cette sauvegarde.") from None
            return False
        except (ValueError, KeyError, TypeError):
            raise UserError("Ce fichier n'est pas une sauvegarde d'InsightBank.") from None
        self._received = bytearray()
        before = self._bank.export_tables()
        try:
            self._bank.import_tables(bank)
            self._stock.import_tables(stock)
        except Exception as error:
            self._bank.import_tables(before)
            log_error(traceback.format_exc())
            raise UserError("La sauvegarde est abîmée. Vos données actuelles n'ont pas changé.") from error
        if settings := data.get("settings"):
            self._config = update_config(**settings)
        self._changed()
        return True
