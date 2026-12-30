"""Mot de passe demandé à l'ouverture. Il ouvre le coffre dont la serrure est dans `mot-de-passe.json`."""

import hashlib
import hmac
import json
from pathlib import Path

from accounts.vault import Vault, is_encrypted, read_lock, write_safely
from errors import UserError

MIN_LENGTH = 8


class PasswordFile:
    def __init__(self, path: Path, databases: list[Path]) -> None:
        self._path = path
        if not path.exists():
            # Fichier perdu ou supprimé : on reprend la serrure recopiée dans les bases
            for database in databases:
                if is_encrypted(database):
                    write_safely(path, read_lock(database).encode("ascii"))
                    break

    def exists(self) -> bool:
        return self._path.exists()

    def open(self, password: str) -> Vault | None:
        """Le coffre, ou None si ce n'est pas le bon mot de passe."""
        try:
            text = self._path.read_text(encoding="utf-8")
            saved = json.loads(text)
            if "hash" not in saved:
                return Vault.open(text, password)
            # Premier format de ce fichier : le mot de passe ne chiffrait pas encore les données
            salt = bytes.fromhex(saved["salt"])
            digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()
            if not hmac.compare_digest(digest, saved["hash"]):
                return None
        except (ValueError, KeyError, TypeError, AttributeError):
            raise UserError("Le fichier « mot-de-passe.json » est abîmé.") from None
        return self.create(password)

    def create(self, password: str) -> Vault:
        self._check(password)
        vault = Vault.create(password)
        self._save(vault)
        return vault

    def change(self, vault: Vault, password: str) -> None:
        self._check(password)
        vault.change_password(password)
        self._save(vault)

    def remove(self) -> None:
        self._path.unlink(missing_ok=True)

    def _save(self, vault: Vault) -> None:
        write_safely(self._path, vault.lock.encode("ascii"))

    @staticmethod
    def _check(password: str) -> None:
        if len(password) < MIN_LENGTH:
            raise UserError(f"Choisissez un mot de passe d'au moins {MIN_LENGTH} caractères.")
