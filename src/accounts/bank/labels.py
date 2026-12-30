"""
Libellés bancaires : retrouve ce qui est utile dans le texte technique de la banque.

« VIR SEPA INST EMIS /MOTIF WERO 3C03A09D… REGLAGE MONTRE /BEN CAMILLE D /REFDO … » devient « REGLAGE MONTRE »,
avec la note « À CAMILLE D ». Le texte d'origine est toujours gardé à côté.
"""

import re
import unicodedata
from datetime import datetime

SHOP_WIDTH = 15  # BNP Paribas réserve 15 caractères au nom du magasin, puis vient la ville
FULL_MEMO = 68  # au-delà, un fichier OFX coupe le texte : la fin du dernier champ n'est pas sûre

_CARD = re.compile(r"^(?P<kind>FACTURE|REMBOURST CB|DU )?.*?\bDU (?P<day>\d{6}) (?P<shop>.+)$")
_MASK = re.compile(r"\s*\bCARTE\s+\d{4}X.*$")
_FOREIGN = re.compile(r"\s+[A-Z]{3}\s+[\d ]+,\d\d ?[A-Z]{3}$")
_TERMINAL = re.compile(r"^[A-Z0-9]{2,4}\*\s*")
_FIELDS = re.compile(r"/\s?(DE|MOTIF|BEN|REFDO|REFBEN|REF)(?=\s|/|$)")
_CIVILITY = re.compile(r"^(MR OU MME|MME OU MR|M OU MME|MADAME|MONSIEUR|MME|MLLE|MLE|MR|ME|M\.?)\s+")
# Wero efface les lettres accentuées : on remet les mots les plus courants, sans accent comme le reste du libellé
_BROKEN = {
    "RGLAGE": "REGLAGE", "RPARATION": "REPARATION", "NOL": "NOEL", "DPART": "DEPART", "MTRO": "METRO",
    "FINANCIRE": "FINANCIERE", "HBERGEMENT": "HEBERGEMENT", "DHBERGEMENT": "D HEBERGEMENT", "CINMA": "CINEMA",
    "SOIRE": "SOIREE", "LECTRICIT": "ELECTRICITE", "TLPHONE": "TELEPHONE", "VTEMENTS": "VETEMENTS", "CAF": "CAFE",
    "PICERIE": "EPICERIE", "DPENSES": "DEPENSES", "FVRIER": "FEVRIER", "DCEMBRE": "DECEMBRE",
}  # fmt: skip
_PREFIX = re.compile(
    r"^(VIR CPTE A CPTE (RECU|EMIS)|VIR SEPA (INST )?(RECU|EMIS)|VIREMENT SEPA (RECU|EMIS)"
    r"|VIREMENT FAVEUR TIERS( VR\.? ?PERMANENT)?|COMMISSIONS|PRLV SEPA)\b\s*"
)


def plain(text: str) -> str:
    """Majuscules, sans accents, espaces réduits."""
    text = unicodedata.normalize("NFKD", text.replace("œ", "oe").replace("Œ", "OE"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).upper().split())


def compact(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", plain(text))


def clean(raw: str, truncated: bool = False) -> tuple[str | None, str, str]:
    """Date réelle (paiement par carte ou retrait), libellé utile et note."""
    text = raw.strip()
    upper = text.upper()
    if upper.startswith(("FACTURE", "REMBOURST CB", "DU ")) and (found := _CARD.match(upper)):
        day = _day(found["day"], "%d%m%y")
        if day:
            shop = _shop(found["shop"])
            return day, f"REMBOURSEMENT {shop}" if found["kind"] == "REMBOURST CB" else shop, ""
    if upper.startswith("RETRAIT DAB"):
        found = re.match(r"RETRAIT DAB (\d\d/\d\d/\d\d),? (?:\d\dH\d\d )?(?:\w{6,} )?(.*)", upper)
        place = _MASK.sub("", re.sub(r"\s*\d*4\d{3}X.*$", "", found[2])) if found else ""
        return (_day(found[1], "%d/%m/%y") if found else None), "RETRAIT DAB", " ".join(place.split())
    if found := re.match(r"REMISE CHEQUES?\s*(?:BORDEREAU\s*(\d+))?", upper):
        return None, "REMISE CHEQUES", f"Bordereau {found[1]}" if found[1] else ""
    if upper.startswith("VRST ESPECES"):
        return None, "VERSEMENT ESPECES", " ".join(upper.removeprefix("VRST ESPECES").split())
    if upper.startswith("VERSEMENT PERIODIQUE"):
        return None, "VERSEMENT PERIODIQUE", " ".join(upper.removeprefix("VERSEMENT PERIODIQUE").split()).capitalize()
    if upper.startswith("PRLV SEPA"):
        return None, " ".join(re.split(r"\s+ECH/", upper.removeprefix("PRLV SEPA"))[0].split()) or "PRLV SEPA", ""

    fields = _fields(upper)
    if "MOTIF" in fields or "BEN" in fields:
        return None, *_transfer(fields, truncated)
    label = re.sub(r"\s+CARTE N\s*:.*$", "", _PREFIX.sub("", upper)) if _PREFIX.match(upper) else text
    return None, " ".join(label.split()) or " ".join(text.split()), ""


def _day(text: str, pattern: str) -> str | None:
    try:
        return datetime.strptime(text, pattern).strftime("%Y-%m-%d")
    except ValueError:
        return None


def _shop(text: str) -> str:
    aligned = re.search(r"CARTE {2,}\d{4}X", text)
    text = _FOREIGN.sub("", _MASK.sub("", text))
    if aligned and text[SHOP_WIDTH : SHOP_WIDTH + 1] == " ":
        text = text[:SHOP_WIDTH]
    return _TERMINAL.sub("", text.strip().split("  ")[0].strip()) or text.strip()


def _fields(text: str) -> dict[str, str]:
    if re.match(r"(MOTIF|DE)\s", text) and "/" in text:  # libellé déjà raccourci par une ancienne version
        text = "/" + text
    parts = _FIELDS.split(text)
    result = {}
    for name, value in zip(parts[1::2], parts[2::2], strict=False):
        result.setdefault(name, value.strip(" /"))
    return result


def _transfer(fields: dict[str, str], truncated: bool) -> tuple[str, str]:
    motif = fields.get("MOTIF", "")
    if truncated and list(fields)[-1] == "MOTIF" and len(motif) <= 4:
        motif = ""  # « JE », « WE » : le début d'un mot coupé n'apprend rien
    motif = re.sub(r"\bWERO\b(\s+[0-9A-F]{8,})?|\bPAYLIB\b\s+\w+|\b[0-9A-F]{16,}\b|\bNOT ?PROVID\w*", " ", motif)
    motif = " ".join(re.sub(r"\bENVOI (D|DE) ARGENT VERS .*", " ", motif).split())
    if "WERO" in fields.get("MOTIF", ""):
        motif = " ".join(_BROKEN.get(word, word) for word in motif.split())
    person = _CIVILITY.sub("", " ".join((fields.get("DE") or fields.get("BEN") or "").split()))
    who = f"{'De' if fields.get('DE') else 'À'} {person}" if person else ""
    if _means_something(motif):
        return motif, who
    if person:
        return person, f"Motif : {motif}" if motif else ""
    return motif or "VIREMENT", ""


def _means_something(motif: str) -> bool:
    """Faux pour une référence comme « PM26/11 BBGDFJPHAIKGK » ou un texte publicitaire trop long."""
    if len(motif) > 70:
        return False
    for word in re.split(r"[\s.\-']+", motif):
        vowels = "AEIOUY" if len(word) > 3 else "AEIOU"
        readable = any(c in vowels for c in word) and not re.search(r"[BCDFGHJKLMNPQRSTVWXZ]{5,}", word)
        if word.isalpha() and len(word) > 1 and readable:
            return True
    return False


def legacy(raw: str, kind: str) -> str:
    """Libellé tel que l'écrivaient les anciennes versions : les règles déjà créées s'y réfèrent."""
    slashes = [position for position, character in enumerate(raw) if character == "/"]
    last = {"VIR CPTE A CPTE EMIS": -2, "VIR CPTE A CPTE RECU": -1, "VIR SEPA RECU": -1}.get(kind)
    if last and len(slashes) > -last:
        raw = raw[slashes[0] + 1 : slashes[last]]
    return raw.strip().split("  ")[0].strip()


def history_key(label: str) -> str:
    """Rapproche les libellés de plusieurs versions : « UEP*SUPER U VER VERTOU » et « SUPER U VER »."""
    if len(label) > SHOP_WIDTH and label[SHOP_WIDTH] == " " and _TERMINAL.match(label):
        label = label[:SHOP_WIDTH]
    return plain(_TERMINAL.sub("", label))


def looks_raw(label: str) -> bool:
    """Vrai si le libellé est encore le texte technique de la banque."""
    return bool(re.search(r"/\s?MOTIF|/BEN |^MOTIF .*/BEN", label) or _PREFIX.match(label))
