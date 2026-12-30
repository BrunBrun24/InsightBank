"""
Coffre : chiffre les bases sur le disque. Elles ne sont lisibles qu'en mémoire, une fois le mot de passe donné.

Une clé tirée au hasard chiffre les fichiers, et le mot de passe chiffre cette clé : le changer ne demande pas
de tout refaire. Chaque fichier contient aussi sa « serrure », pour rester ouvrable si `mot-de-passe.json` se perd.
"""

import hashlib
import json
import os
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"InsightBank chiffre 1\n"
NONCE = 12


def _password_key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)


class Vault:
    def __init__(self, key: bytes, lock: str) -> None:
        self._key = key
        self.lock = lock

    @classmethod
    def create(cls, password: str) -> "Vault":
        vault = cls(AESGCM.generate_key(256), "")
        vault.change_password(password)
        return vault

    @classmethod
    def open(cls, lock: str, password: str) -> "Vault | None":
        """None si le mot de passe n'est pas le bon. ValueError ou KeyError si la serrure est abîmée."""
        parts = {name: bytes.fromhex(value) for name, value in json.loads(lock).items()}
        try:
            key = AESGCM(_password_key(password, parts["salt"])).decrypt(parts["nonce"], parts["key"], MAGIC)
        except InvalidTag:
            return None
        return cls(key, lock)

    def change_password(self, password: str) -> None:
        salt, nonce = os.urandom(16), os.urandom(NONCE)
        secret = AESGCM(_password_key(password, salt)).encrypt(nonce, self._key, MAGIC)
        self.lock = json.dumps({"salt": salt.hex(), "nonce": nonce.hex(), "key": secret.hex()})

    def encrypt(self, content: bytes) -> bytes:
        lock, nonce = self.lock.encode("ascii"), os.urandom(NONCE)
        head = MAGIC + len(lock).to_bytes(4, "big") + lock
        return head + nonce + AESGCM(self._key).encrypt(nonce, content, head)

    def decrypt(self, data: bytes) -> bytes:
        """ValueError si le fichier est abîmé ou vient d'un autre coffre."""
        start = len(MAGIC) + 4
        start += int.from_bytes(data[len(MAGIC) : start], "big")
        try:
            return AESGCM(self._key).decrypt(data[start : start + NONCE], data[start + NONCE :], data[:start])
        except (InvalidTag, ValueError):
            raise ValueError("fichier chiffré illisible") from None


def is_encrypted(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open("rb") as file:
        return file.read(len(MAGIC)) == MAGIC


def read_lock(path: Path) -> str:
    """Serrure d'un fichier chiffré."""
    with path.open("rb") as file:
        file.seek(len(MAGIC))
        return file.read(int.from_bytes(file.read(4), "big")).decode("ascii")


def write_safely(path: Path, content: bytes) -> None:
    """Remplace un fichier d'un seul coup : une coupure de courant laisse l'ancien ou le nouveau, jamais un mélange."""
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    for attempt in range(10):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            # Sous Windows, un antivirus ou OneDrive peut tenir le fichier un court instant
            if attempt == 9:
                raise
            time.sleep(0.1)
