"""
Fichier .zip d'un seul document, chiffré en AES-256 si un mot de passe est donné.

C'est le format de WinZip (AE-2), que 7-Zip sait ouvrir : les sauvegardes restent lisibles sans InsightBank.
"""

import hashlib
import hmac
import io
import os
import struct
import zipfile
import zlib
from datetime import datetime

import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SALT, CHECK, MAC = 16, 2, 10  # octets ajoutés autour du contenu chiffré
AES_METHOD, DEFLATE = 99, 8
AES_FIELD = struct.pack("<HHH2sBH", 0x9901, 7, 2, b"AE", 3, DEFLATE)


class WrongPassword(Exception):
    """Le fichier est chiffré, et le mot de passe manque ou ne convient pas."""


def _keys(password: str, salt: bytes) -> tuple[bytes, bytes, bytes]:
    derived = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, 1000, 64 + CHECK)
    return derived[:32], derived[32:64], derived[64:]


def _cipher(key: bytes, data: bytes) -> bytes:
    """AES en mode compteur, le compteur étant écrit à l'envers comme le veut ce format."""
    blocks = len(data) // 16 + 1
    counters = np.zeros((blocks, 2), dtype="<u8")
    counters[:, 0] = np.arange(1, blocks + 1)
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    stream = np.frombuffer(encryptor.update(counters.tobytes()), dtype=np.uint8)[: len(data)]
    return (np.frombuffer(data, dtype=np.uint8) ^ stream).tobytes()


def pack(name: str, content: bytes, password: str | None = None) -> bytes:
    if not password:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(name, content)
        return buffer.getvalue()

    deflate = zlib.compressobj(6, zlib.DEFLATED, -15)
    compressed = deflate.compress(content) + deflate.flush()
    salt = os.urandom(SALT)
    key, mac_key, check = _keys(password, salt)
    secret = _cipher(key, compressed)
    data = salt + check + secret + hmac.new(mac_key, secret, "sha1").digest()[:MAC]

    now, file_name = datetime.now(), name.encode("ascii")
    day = (now.year - 1980) << 9 | now.month << 5 | now.day
    hour = now.hour << 11 | now.minute << 5 | now.second // 2
    # Version 5.1, bit « chiffré », méthode AES ; la somme de contrôle est nulle : l'authentification la remplace
    common = struct.pack(
        "<HHHHHIIIHH", 51, 1, AES_METHOD, hour, day, 0, len(data), len(content), len(file_name), len(AES_FIELD)
    )
    local = b"PK\x03\x04" + common + file_name + AES_FIELD + data
    central = b"PK\x01\x02" + struct.pack("<H", 51) + common + bytes(14) + file_name + AES_FIELD
    end = b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 1, 1, len(central), len(local), 0)
    return local + central + end


def is_zip(data: bytes) -> bool:
    return data[:4] == b"PK\x03\x04"


def unpack(data: bytes, password: str | None = None) -> bytes:
    """Premier document. ValueError si le fichier est abîmé, WrongPassword s'il faut un autre mot de passe."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entry = archive.infolist()[0]
        if entry.compress_type != AES_METHOD:
            return archive.read(entry)
        if AES_FIELD not in entry.extra:
            raise ValueError("chiffrement inconnu")
        start = entry.header_offset + 30 + sum(struct.unpack("<HH", data[entry.header_offset + 26 :][:4]))
        block = data[start : start + entry.compress_size]
    except (zipfile.BadZipFile, IndexError, struct.error, RuntimeError) as error:
        raise ValueError("fichier abîmé") from error

    key, mac_key, check = _keys(password or "", block[:SALT])
    if not password or not hmac.compare_digest(check, block[SALT : SALT + CHECK]):
        raise WrongPassword
    secret, mac = block[SALT + CHECK : -MAC], block[-MAC:]
    if not hmac.compare_digest(hmac.new(mac_key, secret, "sha1").digest()[:MAC], mac):
        # Une fois sur 65 536, un mauvais mot de passe passe le premier contrôle : celui-ci l'arrête
        raise WrongPassword
    try:
        return zlib.decompress(_cipher(key, secret), -15)
    except zlib.error as error:
        raise ValueError("fichier abîmé") from error
