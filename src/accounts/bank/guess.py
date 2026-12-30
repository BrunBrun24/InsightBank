"""Devine la catégorie d'un commerçant courant, parmi les sous-catégories de l'utilisateur."""

import re

from accounts.bank.labels import plain
from accounts.database import Row

# Commerçants, puis mots cherchés dans le nom des sous-catégories, du plus précis au plus général
SHOPS = [
    (r"\bDAC\b|STATION|\bTOTAL ?ENERGIES|\bESSO\b|\bSHELL\b|CARBURANT|ESSENCE", ("CARBURANT", "ESSENCE")),
    (r"KFC|BURGER|MC ?DO|TACOS|DOMINO|SUBWAY|PIZZ|SUSHI|KEBAB|RESTO|RESTAU|BRASSERIE|POULET|TEA$|UBER ?EAT|DELIVEROO",
     ("FAST-FOOD", "RESTAURANT", "RESTAURATION")),
    (r"BOULANG|\bPAIN\b|KAYSER|PAUL$|BRIOCHE|PATISS", ("BOULANGERIE",)),
    (r"CARREFOUR|\bLIDL\b|\bALDI\b|INTERMARCHE|LECLERC|AUCHAN|MONOPRIX|CASINO|FRANPRIX|SUPER U|U EXPRESS|HYPER U"
     r"|ALIM SUPER|BOUCH\.|PICARD|BIOCOOP", ("COURSES", "SUPERMARCHE")),
    (r"SNCF|TGV|OUIGO|TRAINLINE", ("TRAIN", "TRANSPORTS EN COMMUN")),
    (r"ILEVIA|NAVIGO|RATP|METRO|IRIGO|\bTAN\b|TISSEO|\bTCL\b", ("TRANSPORTS EN COMMUN",)),
    (r"\bUBER\b|\bBOLT\b|TAXI|HEETCH", ("TAXI",)),
    (r"\bASF\b|\bAPRR\b|COFIROUTE|\bVINCI AUTO|SANEF|PEAGE", ("PEAGE",)),
    (r"EFFIA|INDIGO|HORODATEUR|PARKING|\bPARC\b.*AUTO", ("PARKING", "STATIONNEMENT")),
    (r"PHARMA", ("PHARMACIE",)),
    (r"^DR |MEDECIN|CLINIQUE", ("MEDECIN", "SANTE")),
    (r"BARBER|COIFF|NOCIBE|SEPHORA|MARIONNAUD|YVES ROCHER", ("HYGIENE", "BEAUTE")),
    (r"PRIMARK|BERSHKA|ETAM|\bZARA\b|\bH&M\b|\bNIKE\b|KIABI|SHEIN|VINTED|CELIO|JULES|LOVISA|DECATHLON",
     ("SHOPPING", "VETEMENT", "MODE")),
    (r"NETFLIX|DISNEY|PRIME VIDEO|CANAL", ("STREAMING", "ABONNEMENT")),
    (r"SPOTIFY|DEEZER", ("MUSIQUE", "STREAMING", "ABONNEMENT")),
    (r"PATHE|\bUGC\b|CINEMA|\bCGR\b|MUSEE|PLANETARIUM", ("SORTIES CULTURELLES", "CINEMA", "ACTIVITES")),
    (r"^COTISATION", ("FRAIS BANCAIRES", "ASSURANCE BANCAIRE", "FRAIS DE CARTE")),
    (r"^RETRAIT DAB", ("RETRAIT",)),
]  # fmt: skip


def guess(label: str, amount: float, categories: list[Row]) -> int | None:
    """Sous-catégorie probable d'une dépense, ou None si le commerçant est inconnu."""
    if amount >= 0:
        return None
    text = plain(label)
    children = [(plain(s["name"]), s["id"]) for c in categories if c["type"] == "expense" for s in c["children"]]
    for pattern, words in SHOPS:
        if re.search(pattern, text):
            return next((i for word in words for name, i in children if word in name), None)
    return None
