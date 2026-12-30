"""
Repère les opérations déjà enregistrées.

Le même achat n'est pas écrit pareil partout : un fichier OFX coupe les textes à 69 caractères, et date les
virements du jour de leur passage plutôt que de leur date de valeur, jusqu'à deux semaines plus tard.
"""

from collections import defaultdict
from datetime import date, timedelta

from accounts.bank.labels import compact
from accounts.database import Row

EDGE = 3  # jours tolérés autour de la période du fichier
MAX_SHIFT = 15  # jours d'écart admis entre deux fichiers, sauf pour les cartes qui portent la vraie date


def _texts(row: Row) -> set[str]:
    return {text for text in (compact(row.get("raw_label") or ""), compact(row["label"])) if len(text) >= 2}


def _same(first: set[str], second: set[str]) -> bool:
    return any(a in b or b in a for a in first for b in second)


def mark(rows: list[Row], existing: list[Row]) -> None:
    """
    Donne un `status` à chaque ligne : new, known (déjà là) ou deleted (supprimée à la main auparavant).

    Une opération enregistrée n'en masque qu'une : deux cafés identiques le même jour restent deux cafés.
    """
    if not rows:
        return
    by_amount = defaultdict(list)
    for row in existing:
        by_amount[round(row["amount"], 2)].append({**row, "texts": _texts(row), "day": date.fromisoformat(row["date"])})
    texts = [_texts(row) for row in rows]
    days = [date.fromisoformat(row["date"]) for row in rows]
    for row in rows:
        row.update(status="new", known_date=None)

    def take(i: int, candidate: Row) -> None:
        by_amount[round(rows[i]["amount"], 2)].remove(candidate)
        rows[i]["status"] = "deleted" if candidate.get("deleted") else "known"
        rows[i]["known_date"] = candidate["date"]

    for i, row in enumerate(rows):
        same_day = [
            c for c in by_amount[round(row["amount"], 2)] if c["day"] == days[i] and _same(texts[i], c["texts"])
        ]
        if same_day:
            take(i, same_day[0])

    # Ce qui reste : mêmes montant et texte, à une date voisine, sur la période couverte par le fichier
    first, last = min(days) - timedelta(days=EDGE), max(days) + timedelta(days=EDGE)
    pairs = [
        (abs((candidate["day"] - days[i]).days), i, candidate)
        for i, row in enumerate(rows)
        if row["status"] == "new" and not row.get("exact_date")
        for candidate in by_amount[round(row["amount"], 2)]
        if first <= candidate["day"] <= last
        and abs((candidate["day"] - days[i]).days) <= MAX_SHIFT
        and _same(texts[i], candidate["texts"])
    ]
    for _, i, candidate in sorted(pairs, key=lambda pair: pair[:2]):
        if rows[i]["status"] == "new" and candidate in by_amount[round(rows[i]["amount"], 2)]:
            take(i, candidate)
