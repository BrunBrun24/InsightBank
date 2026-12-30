"""Mot de passe, sauvegardes chiffrées et sauvegarde automatique."""

import json
import zipfile
from datetime import datetime, timedelta

import pytest
from conftest import Client, files

import api as api_module
import encrypted_zip

SECRET = "Un secret é€ 1"


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(api_module.time, "sleep", lambda _: None)


def send(app, data):
    app("backup_part", files(x_zip=data)[0]["data"], True)


def everything(app):
    return app("operations"), app("transactions"), app("state")["categories"], app("wealth_chart")


@pytest.mark.parametrize("content", [b"", b"x", b"bonjour" * 50_000])
def test_encrypted_file_round_trip(content):
    data = encrypted_zip.pack("a.json", content, SECRET)
    assert encrypted_zip.unpack(data, SECRET) == content
    for wrong in (None, "", "autre"):
        with pytest.raises(encrypted_zip.WrongPassword):
            encrypted_zip.unpack(data, wrong)
    assert encrypted_zip.unpack(encrypted_zip.pack("a.json", content)) == content


def test_modified_file_is_refused():
    data = bytearray(encrypted_zip.pack("a.json", b"montant : 10", SECRET))
    data[80] ^= 1
    with pytest.raises((encrypted_zip.WrongPassword, ValueError)):
        encrypted_zip.unpack(bytes(data), SECRET)
    with pytest.raises(ValueError):
        encrypted_zip.unpack(b"PK\x03\x04 pas un vrai fichier")


def test_nothing_is_readable_before_the_password(demo, home):
    assert demo("lock_state") is False
    assert "8 caractères" in demo.error("password_save", "court", None)
    demo("password_save", SECRET, None)
    assert demo("state")["settings"]["password"] is True
    assert SECRET not in (home / "mot-de-passe.json").read_text(encoding="utf-8")

    again = Client()
    assert again("lock_state") is True
    for method in ("state", "operations", "backup_export", "password_remove"):
        assert "mot de passe" in again.error(method)
    assert "pas le bon" in again.error("unlock", "mauvais mot")
    again("unlock", SECRET)
    assert again("lock_state") is False and again("operations") == demo("operations")


def test_password_is_changed_or_removed_with_the_current_one(demo):
    demo("password_save", SECRET, None)
    assert "actuel" in demo.error("password_save", "nouveau secret", "faux")
    assert "actuel" in demo.error("password_remove", "faux")
    demo("password_save", "nouveau secret", SECRET)
    Client()("unlock", "nouveau secret")
    demo("password_remove", "nouveau secret")
    assert Client()("lock_state") is False


def test_encrypted_backup_is_restored_on_another_computer(demo, home, tmp_path_factory, monkeypatch):
    before = everything(demo)
    demo("password_save", SECRET, None)
    data = (home / "exports" / demo("backup_export")).read_bytes()
    assert b"raw_data" not in data
    assert zipfile.is_zipfile(home / "exports" / next((home / "exports").iterdir()).name)

    demo("operations_delete", [row["id"] for row in before[0]])
    send(demo, data)  # même mot de passe : rien à redemander
    assert demo("backup_import") is True and everything(demo) == before

    demo("password_remove", SECRET)
    send(demo, data)
    assert demo("backup_import") is False
    assert "pas le mot de passe" in demo.error("backup_import", "faux")
    assert demo("backup_import", SECRET) is True and everything(demo) == before


def test_old_json_backups_still_work(demo):
    before = everything(demo)
    old = {"bank_database": demo.api._bank.export_tables(), "stock_database": demo.api._stock.export_tables()}
    demo("password_save", SECRET, None)
    demo("operations_delete", [row["id"] for row in before[0]])
    send(demo, json.dumps(old).encode())
    assert demo("backup_import") is True and everything(demo) == before


def test_automatic_backup_every_week(demo, tmp_path, monkeypatch):
    folder = tmp_path / "OneDrive"
    folder.mkdir()
    (folder / "InsightBank automatique - mes notes.zip").write_text("à garder")
    demo.api._choose_folder = lambda _: str(folder)
    assert "d'abord un mot de passe" in demo.error("autobackup_start")
    demo("password_save", SECRET, None)
    assert demo("autobackup_run") is None
    first = demo("autobackup_start")
    assert json.loads(encrypted_zip.unpack((folder / first).read_bytes(), SECRET))["bank_database"]
    assert demo("autobackup_run") is None  # moins d'une semaine

    start = datetime.now()
    for week in range(1, 13):

        class Later(datetime):
            @classmethod
            def now(cls, tz=None, moment=start + timedelta(days=7 * week, minutes=week)):
                return moment

        monkeypatch.setattr(api_module, "datetime", Later)
        assert demo("autobackup_run") and demo("autobackup_run") is None
    kept = sorted(p.name for p in folder.iterdir())
    assert len(kept) == 11 and "InsightBank automatique - mes notes.zip" in kept and first not in kept

    demo("autobackup_stop")
    assert demo("state")["settings"]["autobackup"] is None


def test_missing_folder_is_reported_then_retried(demo, tmp_path):
    folder = tmp_path / "cle"
    folder.mkdir()
    demo.api._choose_folder = lambda _: str(folder)
    demo("password_save", SECRET, None)
    (folder / demo("autobackup_start")).unlink()
    old = (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
    demo.api._config = api_module.update_config(autobackup={"folder": str(folder), "last": old})
    folder.rmdir()
    assert "introuvable" in demo.error("autobackup_run")
    folder.mkdir()
    assert demo("autobackup_run")

    demo("password_remove", SECRET)
    assert demo("state")["settings"]["autobackup"] is None


def test_cancelled_folder_changes_nothing(demo):
    demo.api._choose_folder = lambda _: None
    demo("password_save", SECRET, None)
    assert demo("autobackup_start") is None
    assert demo("state")["settings"]["autobackup"] is None


def test_reports_do_not_reveal_the_backup_folder(demo, tmp_path, home):
    demo.api._choose_folder = lambda _: str(tmp_path)
    demo("password_save", SECRET, None)
    demo("autobackup_start")
    page = (home / "exports" / demo("report", "wealth", None, None, "html")).read_text(encoding="utf-8")
    assert '"autobackup": null' in page
