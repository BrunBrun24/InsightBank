"""Classement automatique : la dernière fois, puis les règles, puis le nom du commerçant."""

from accounts.bank.bank_db import BankDB
from accounts.bank.guess import guess
from accounts.bank.labels import clean, history_key, legacy
from accounts.database import Row
from accounts.files import parse_number

FIELDS = {"Libellé": "label", "Libellé court": "short_label", "Type d'opération": "operation_type"}


def _condition_matches(condition: Row, operation: Row) -> bool:
    operator, values = condition.get("operator"), condition.get("values") or []
    if condition.get("field") == "Montant":
        try:
            expected = parse_number(values[0])
        except (IndexError, ValueError):
            return False
        amount = operation["amount"]
        return {
            "égal": amount == expected,
            "plus petit que": amount < expected,
            "plus grand que": amount > expected,
        }.get(operator, False)

    test = {
        "contient": lambda found, value: value in found,
        "commence par": str.startswith,
        "termine par": str.endswith,
        "est exactement": str.__eq__,
    }.get(operator)
    wanted = [str(value).strip().lower() for value in values if str(value).strip()]
    return bool(test) and any(test(found, value) for found in _candidates(condition, operation) for value in wanted)


def _candidates(condition: Row, operation: Row) -> set[str]:
    """Textes où chercher. Pour le libellé : le nôtre, celui de la banque et celui des anciennes versions."""
    column = FIELDS.get(condition.get("field"), "label")
    texts = [operation.get(column)]
    if column == "label" and (raw := operation.get("raw_label")):
        texts += [raw, legacy(raw, operation.get("operation_type") or "")]
    return {str(text).strip().lower() for text in texts if text}


def rule_matches(rule: Row, operation: Row) -> bool:
    # Les toutes premières règles n'avaient qu'une condition, écrite directement dedans
    conditions = rule.get("conditions") or ([rule] if "field" in rule else [])
    return bool(conditions) and all(_condition_matches(condition, operation) for condition in conditions)


class Classifier:
    """Trouve la sous-catégorie d'une opération, et dit comment : « history », « rule » ou « guess »."""

    def __init__(self, db: BankDB, rules: list[Row], use_history: bool) -> None:
        self._rules, self._categories = rules, db.categories()
        self._targets = {
            (category["name"], child["name"]): child["id"]
            for category in self._categories
            for child in category["children"]
        }
        # La plus récente l'emporte ; ce compte passe avant les autres
        self._history: dict[tuple, int] = {}
        for row in db.classified() if use_history else ():
            label = clean(row["raw_label"])[1] if row["raw_label"] else row["label"]
            for name in {row["label"], label}:
                for account in (row["account_id"], None):
                    self._history[account, history_key(name), row["amount"] >= 0] = row["sub_category_id"]

    def find(self, account_id: int | None, operation: Row) -> tuple[int | None, str | None]:
        name, income = history_key(operation["label"]), operation["amount"] >= 0
        for account in (account_id, None):
            if known := self._history.get((account, name, income)):
                return known, "history"
        for rule in self._rules:
            if rule_matches(rule, operation):
                target = self._targets.get((rule.get("target_category"), rule.get("target_subcategory")))
                if target:
                    return target, "rule"
        found = guess(operation["label"], operation["amount"], self._categories)
        return found, "guess" if found else None
