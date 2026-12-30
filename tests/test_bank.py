import base64
import sqlite3

import pytest

from accounts.files import parse_date, parse_number


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def sub(app, category, name):
    for row in app("state")["categories"]:
        if row["name"] == category:
            return next(child["id"] for child in row["children"] if child["name"] == name)
    raise KeyError(category)


def operation(account, **changes):
    base = {
        "account_id": account,
        "date": "2026-12-01",
        "label": "Test",
        "amount": -10,
        "comment": "",
        "sub_category_id": None,
    }
    return {**base, **changes}


def test_first_start_has_categories_with_distinct_colors(app):
    categories = app("state")["categories"]
    assert {c["type"] for c in categories} == {"income", "expense"}
    assert len({c["color"] for c in categories}) == len(categories)


def test_balance_includes_opening_balance(app):
    account = app("account_create", "bank", "Courant", "EUR", 100)
    app("operation_save", None, operation(account, amount=-30.55))
    assert app("state")["accounts"][0]["balance"] == 69.45


def test_names_are_unique_across_accounts_and_portfolios(app):
    app("account_create", "bank", "Courant", "EUR", 0)
    assert "déjà utilisé" in app.error("account_create", "stock", " courant ", "EUR", 0)
    assert "nom" in app.error("account_create", "bank", "   ", "EUR", 0)


def test_edit_delete_and_undo_keep_attachments(app):
    account = app("account_create", "bank", "Courant", "EUR", 0)
    first = app(
        "operation_save", None, operation(account, sub_category_id=sub(app, "Alimentation", "Courses / Supermarché"))
    )
    app("file_add", "bank", first, "ticket.pdf", b64(b"contenu"))
    before = app("operations")

    app("operation_save", first, operation(account, amount=-20))
    assert app("operations")[0]["amount"] == -20
    app("undo")
    assert app("operations") == before

    app("operations_delete", [first])
    assert app("operations") == []
    app("undo")
    assert app("operations") == before
    assert app("files", "bank", first)[0]["name"] == "ticket.pdf"
    assert "plus rien" in app.error("undo")


def test_delete_account_and_undo(app):
    account = app("account_create", "bank", "Courant", "EUR", 0)
    app("operation_save", None, operation(account))
    app("account_delete", "bank", account)
    assert app("operations") == []
    app("undo")
    assert len(app("operations")) == 1


def test_delete_category_moves_or_unclassifies(app):
    account = app("account_create", "bank", "Courant", "EUR", 0)
    courses, train = (
        sub(app, "Alimentation", "Courses / Supermarché"),
        sub(app, "Transport", "Transports en commun / Train"),
    )
    app("operation_save", None, operation(account, sub_category_id=courses))
    category = next(c["id"] for c in app("state")["categories"] if c["name"] == "Alimentation")

    app("category_delete", category, None, train)
    assert app("operations")[0]["sub_category_id"] == train
    app("undo")
    assert app("operations")[0]["sub_category_id"] == courses

    app("category_delete", category, None, None)
    row = app("operations")[0]
    assert row["sub_category_id"] is None and row["category_id"] is None


def test_categories_survive_restart(app, home):
    app("category_create", "Animaux", "expense")
    from conftest import Client

    assert "Animaux" in [c["name"] for c in Client()("state")["categories"]]


def test_renaming_a_category_updates_rules(app):
    target = sub(app, "Transport", "Transports en commun / Train")
    app("rule_save", None, [{"field": "Libellé", "operator": "contient", "values": ["SNCF"]}], target)
    category = next(c["id"] for c in app("state")["categories"] if c["name"] == "Transport")
    app("category_rename", category, "Déplacements")
    assert app("state")["settings"]["rules"][0]["target_category"] == "Déplacements"


def test_rule_classifies_existing_operations(app):
    account = app("account_create", "bank", "Courant", "EUR", 0)
    app("operation_save", None, operation(account, label="PAIEMENT SNCF PARIS"))
    app("operation_save", None, operation(account, label="Autre"))
    target = sub(app, "Transport", "Transports en commun / Train")
    assert app("rule_save", None, [{"field": "Libellé", "operator": "contient", "values": ["sncf"]}], target) == 1


@pytest.mark.parametrize(
    ("text", "value"),
    [("1 234,50", 1234.5), ("−12,99 €", -12.99), ("1.234,50", 1234.5), ("1,234.50", 1234.5), (12, 12), ("3.5", 3.5)],
)
def test_parse_number(text, value):
    assert parse_number(text) == value


def test_parse_date_is_french():
    assert parse_date("03/04/2026") == "2026-04-03"
    with pytest.raises(ValueError):
        parse_date("bientôt")


# ---------------------------------------------------------------------- ancienne version, sauvegarde


def test_old_database_is_kept_and_copied(home):
    folder = home / "data"
    folder.mkdir()
    conn = sqlite3.connect(folder / "bank_accounts.db")
    conn.executescript("""
        CREATE TABLE bank_accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, currency CHAR(3) NOT NULL);
        CREATE TABLE categories (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, type TEXT NOT NULL);
        CREATE TABLE sub_categories (id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER NOT NULL, name TEXT NOT NULL,
            UNIQUE(category_id, name));
        CREATE TABLE raw_data (id INTEGER PRIMARY KEY AUTOINCREMENT, bank_account_id INTEGER NOT NULL, category_id INTEGER,
            sub_category_id INTEGER, operation_date DATE NOT NULL, short_label TEXT, operation_type TEXT, label TEXT NOT NULL,
            amount REAL NOT NULL, comment TEXT);
        INSERT INTO bank_accounts (name, currency) VALUES ('Ancien', 'EUR');
        INSERT INTO categories (name, type) VALUES ('Perso', 'expense');
        INSERT INTO sub_categories (category_id, name) VALUES (1, 'Truc');
        INSERT INTO raw_data (bank_account_id, category_id, sub_category_id, operation_date, label, amount)
            VALUES (1, 1, 1, '2025-01-02', 'x', -5);
    """)
    conn.commit()
    conn.close()

    from conftest import Client

    app = Client()
    state = app("state")
    assert [c["name"] for c in state["categories"]] == ["Perso"]
    assert state["accounts"][0]["balance"] == -5
    assert app("operations")[0]["sub_category_id"] == 1
    assert len(list((folder / "sauvegardes").glob("bank_accounts_*.db"))) == 1


def test_rule_can_be_changed_and_restored(app):
    first, second = [s["id"] for c in app("state")["categories"] if c["type"] == "expense" for s in c["children"]][:2]
    condition = {"field": "Libellé", "operator": "contient", "values": ["sncf", " "]}
    app("rule_save", None, [condition], first)
    app("rule_save", 0, [condition, {"field": "Montant", "operator": "plus petit que", "values": ["-10"]}], second)
    (rule,) = app("state")["settings"]["rules"]
    assert len(rule["conditions"]) == 2 and rule["conditions"][0]["values"] == ["sncf"]
    assert "n'existe plus" in app.error("rule_save", 5, [condition], first)
    app("rule_delete", 0)
    assert app("state")["settings"]["rules"] == []
    app("undo")
    assert app("state")["settings"]["rules"] == [rule]


def test_backup_round_trip(demo, home):
    before = (demo("operations"), demo("transactions"), demo("state")["categories"], demo("wealth_chart"))
    name = demo("backup_export")
    content = b64((home / "exports" / name).read_bytes())
    demo("operations_delete", [row["id"] for row in before[0]])
    demo("category_create", "En trop", "expense")
    half = len(content) // 8 * 4
    demo("backup_part", content[:half], True)
    demo("backup_part", content[half:], False)
    demo("backup_import")
    assert (demo("operations"), demo("transactions"), demo("state")["categories"], demo("wealth_chart")) == before


def test_broken_backup_changes_nothing(demo):
    def restore(content):
        demo("backup_part", b64(content), True)
        return demo.error("backup_import")

    before = demo("operations")
    assert "pas une sauvegarde" in restore(b"{}")
    broken = b'{"bank_database": {"raw_data": [{"id": 1, "bank_account_id": 99, "operation_date": "x", "label": "x", "amount": 1}]}}'
    assert "abîmée" in restore(broken)
    assert demo("operations") == before


def test_unknown_or_private_methods_are_refused(app):
    assert app.error("_changed") and app.error("call", "state") and app.error("inconnue")


def test_categories_are_in_alphabetical_order(demo):
    new = demo("category_create", "Écoles", "expense")
    for name in ("Zoo", "été", "Cantine", "Garde"):
        demo("sub_category_create", new, name)
    tree = demo("state")["categories"]
    names = [category["name"] for category in tree]
    assert names[:4] == ["Abonnements", "Alimentation", "Écoles", "Impôts"]
    assert [c["name"] for c in tree[2]["children"]] == ["Cantine", "été", "Garde", "Zoo"]
