"""Données chiffrées sur le disque quand il y a un mot de passe."""

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from conftest import Client

import api as api_module
from accounts import database as database_module
from accounts import vault as vault_module
from accounts.bank.bank_db import BankDB
from errors import UserError

SECRET = "Un secret é€ 1"
SQLITE = b"SQLite format 3"


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(api_module.time, "sleep", lambda _: None)


def everything(app):
    return app("operations"), app("transactions"), app("state")["categories"], app("wealth_chart")


def contents(home: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (home / "data").rglob("*") if p.is_file()}


def assert_encrypted(home):
    for name, data in contents(home).items():
        assert data.startswith(vault_module.MAGIC), name
        assert SQLITE not in data and b"CREATE TABLE" not in data and b"Loyer" not in data


def reopened(password=SECRET):
    app = Client()
    app("unlock", password)
    return app


def test_password_encrypts_everything_and_removing_it_decrypts(demo, home):
    demo.api._bank._backup_file()  # une ancienne copie en clair
    before = everything(demo)
    demo("password_save", SECRET, None)
    assert len(contents(home)) == 3
    assert_encrypted(home)
    assert everything(demo) == before and everything(reopened()) == before

    demo("password_remove", SECRET)
    assert all(data.startswith(SQLITE) for data in contents(home).values())
    assert not (home / "mot-de-passe.json").exists()
    assert everything(demo) == before and everything(Client()) == before


def test_every_change_is_saved_encrypted(demo, home):
    demo("password_save", SECRET, None)
    ids = [row["id"] for row in demo("operations")]
    demo("operations_delete", ids[:3])
    assert everything(reopened()) == everything(demo) and len(demo("operations")) == len(ids) - 3
    demo("undo")
    demo("category_create", "Nouvelle", "expense")
    account = demo("account_create", "bank", "Autre", "EUR", 12)
    demo("account_delete", "bank", account)
    assert everything(reopened()) == everything(demo) and len(demo("operations")) == len(ids)
    assert_encrypted(home)


def test_password_in_the_first_format_encrypts_at_next_opening(demo, home):
    before = everything(demo)
    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(SECRET.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()
    (home / "mot-de-passe.json").write_text(json.dumps({"salt": salt.hex(), "hash": digest}))
    assert "pas le bon" in Client().error("unlock", "mauvais mot")
    assert contents(home)["stock.db"].startswith(SQLITE)
    assert everything(reopened()) == before
    assert_encrypted(home)
    assert everything(reopened()) == before


def test_interrupted_encryption_ends_at_next_opening(demo, home):
    before = everything(demo)
    plain = (home / "data" / "stock.db").read_bytes()
    demo("password_save", SECRET, None)
    (home / "data" / "stock.db").write_bytes(plain)  # comme si le courant avait sauté entre les deux bases
    assert everything(reopened()) == before
    assert_encrypted(home)


def test_deleting_the_password_file_opens_nothing(demo, home):
    before = everything(demo)
    demo("password_save", "premier secret", None)
    demo("password_save", SECRET, "premier secret")
    (home / "mot-de-passe.json").unlink()
    app = Client()
    assert app("lock_state") is True
    assert "pas le bon" in app.error("unlock", "premier secret")
    assert everything(reopened()) == before


def test_failed_encryption_changes_nothing(demo, home, monkeypatch):
    before, real = everything(demo), vault_module.write_safely

    def full_disk(path, content):
        if path.name == "stock.db":
            raise OSError("disque plein")
        real(path, content)

    monkeypatch.setattr(database_module, "write_safely", full_disk)
    assert "Rien n'a changé" in demo.error("password_save", SECRET, None)
    monkeypatch.undo()
    assert not (home / "mot-de-passe.json").exists()
    assert all(data.startswith(SQLITE) for data in contents(home).values())
    assert everything(demo) == before


def test_change_that_cannot_be_saved_is_cancelled(demo, monkeypatch):
    demo("password_save", SECRET, None)
    before = everything(demo)

    def full_disk(path, content):
        raise OSError("disque plein")

    with monkeypatch.context() as patch:
        patch.setattr(database_module, "write_safely", full_disk)
        assert "annulée" in demo.error("operations_delete", [before[0][0]["id"]])
    demo.api._changed()
    assert everything(demo) == before
    demo("operations_delete", [before[0][0]["id"]])
    assert everything(reopened()) == everything(demo)


def test_second_window_never_erases_the_first(demo):
    demo("password_save", SECRET, None)
    other = reopened()
    first, second = [row["id"] for row in demo("operations")][:2]
    other("operations_delete", [first])
    assert "autre fenêtre" in demo.error("operations_delete", [second])
    demo("operations_delete", [second])
    left = {row["id"] for row in reopened()("operations")}
    assert first not in left and second not in left


def test_damaged_file_is_reported_and_kept(demo, home):
    demo("password_save", SECRET, None)
    path = home / "data" / "stock.db"
    damaged = bytearray(path.read_bytes())
    damaged[-100] ^= 1
    path.write_bytes(damaged)
    app = Client()
    assert "abîmé" in app.error("unlock", SECRET)
    assert app("lock_state") is True and path.read_bytes() == damaged


def test_database_in_wal_mode_can_be_encrypted(tmp_path):
    source = tmp_path / "ouverte.db"
    BankDB(source).add_account("Compte", "EUR", 5)
    conn = sqlite3.connect(source)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("UPDATE bank_accounts SET name = 'Dans le journal'")
    conn.commit()
    # Copie faite avant la fermeture : la modification n'est encore que dans le journal, comme après une panne
    path = tmp_path / "b.db"
    for ending in ("", "-wal"):
        shutil.copyfile(f"{source}{ending}", f"{path}{ending}")
    conn.close()
    assert Path(f"{path}-wal").stat().st_size > 0

    vault = vault_module.Vault.create(SECRET)
    BankDB(path, vault=vault)
    assert vault_module.is_encrypted(path)
    assert BankDB(path, vault=vault).accounts()[0]["name"] == "Dans le journal"


def test_file_held_by_another_program_is_kept_and_explained(tmp_path, monkeypatch):
    path = tmp_path / "b.db"
    BankDB(path).add_account("Compte", "EUR", 5)
    before = path.read_bytes()

    def refused(path, content):
        raise PermissionError("Accès refusé")

    with monkeypatch.context() as patch:
        patch.setattr(database_module, "write_safely", refused)
        with pytest.raises(UserError, match="Fermez les autres programmes"):
            BankDB(path, vault=vault_module.Vault.create(SECRET))
    assert path.read_bytes() == before
    assert BankDB(path).accounts()[0]["name"] == "Compte"


def test_prices_are_saved_once_at_the_end(demo):
    demo("password_save", SECRET, None)
    demo.api._stock.save_history("MONDE.PA", [("2026-12-30", 123.0)])
    assert reopened().api._stock.prices("MONDE.PA").iloc[-1] != 123
    demo.api._stock.flush()
    assert reopened().api._stock.prices("MONDE.PA").iloc[-1] == 123
