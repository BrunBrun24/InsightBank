"""Réglages de l'application, enregistrés dans `config.json`."""

import copy
import json
from typing import Any

from paths import HOME_DIR

CONFIG_PATH = HOME_DIR / "config.json"

BENCHMARKS = {"^GSPC": "S&P 500", "^IXIC": "NASDAQ", "URTH": "MSCI World", "^FCHI": "CAC 40"}
# Symbole et nom de chaque devise : les plus courantes, puis les autres par ordre alphabétique du nom
CURRENCIES = {
    "EUR": ("€", "Euro"),
    "USD": ("$", "Dollar américain"),
    "GBP": ("£", "Livre sterling"),
    "CHF": ("CHF", "Franc suisse"),
    "THB": ("฿", "Baht thaïlandais"),
    "DKK": ("kr", "Couronne danoise"),
    "ISK": ("kr", "Couronne islandaise"),
    "NOK": ("kr", "Couronne norvégienne"),
    "SEK": ("kr", "Couronne suédoise"),
    "CZK": ("Kč", "Couronne tchèque"),
    "DZD": ("DA", "Dinar algérien"),
    "TND": ("DT", "Dinar tunisien"),
    "AED": ("AED", "Dirham des Émirats"),
    "MAD": ("DH", "Dirham marocain"),
    "AUD": ("A$", "Dollar australien"),
    "CAD": ("C$", "Dollar canadien"),
    "HKD": ("HK$", "Dollar de Hong Kong"),
    "NZD": ("NZ$", "Dollar néo-zélandais"),
    "SGD": ("S$", "Dollar de Singapour"),
    "TWD": ("NT$", "Dollar de Taïwan"),
    "VND": ("₫", "Dong vietnamien"),
    "HUF": ("Ft", "Forint hongrois"),
    "XAF": ("FCFA", "Franc CFA (Afrique centrale)"),
    "XOF": ("FCFA", "Franc CFA (Afrique de l'Ouest)"),
    "XPF": ("F", "Franc Pacifique"),
    "UAH": ("₴", "Hryvnia ukrainienne"),
    "RON": ("lei", "Leu roumain"),
    "EGP": ("E£", "Livre égyptienne"),
    "TRY": ("₺", "Livre turque"),
    "NGN": ("₦", "Naira nigérian"),
    "ARS": ("AR$", "Peso argentin"),
    "CLP": ("CL$", "Peso chilien"),
    "COP": ("CO$", "Peso colombien"),
    "MXN": ("MX$", "Peso mexicain"),
    "PHP": ("₱", "Peso philippin"),
    "ZAR": ("R", "Rand sud-africain"),
    "BRL": ("R$", "Réal brésilien"),
    "MYR": ("RM", "Ringgit malaisien"),
    "SAR": ("SAR", "Riyal saoudien"),
    "RUB": ("₽", "Rouble russe"),
    "INR": ("₹", "Roupie indienne"),
    "IDR": ("Rp", "Roupie indonésienne"),
    "MUR": ("Rs", "Roupie mauricienne"),
    "ILS": ("₪", "Shekel israélien"),
    "PEN": ("S/", "Sol péruvien"),
    "KRW": ("₩", "Won sud-coréen"),
    "JPY": ("¥", "Yen japonais"),
    "CNY": ("CN¥", "Yuan chinois"),
    "PLN": ("zł", "Zloty polonais"),
}

DEFAULT_CATEGORIES = {
    "income": {
        "Revenus Professionnels": ["Salaires", "Revenus d'activité", "Primes et Bonus"],
        "Allocations et Retraites": ["Aides - Allocations", "Pensions"],
        "Patrimoine et Placements": ["Revenus de placement", "Intérêts", "Loyers"],
        "Remboursements et Transferts": [
            "Remboursement",
            "Remboursement amis",
            "Cashback",
            "Virements internes",
        ],
        "Autres Revenus": ["Chèques reçus", "Déblocage emprunt", "Virements reçus"],
    },
    "expense": {
        "Logement & Factures": [
            "Loyer / Prêt immo",
            "Énergie (Eau/Elec/Gaz)",
            "Assurances / Mutuelle",
            "Services (Internet/Mobile)",
        ],
        "Alimentation": ["Courses / Supermarché", "Restaurants & Fast-food", "Boulangerie & Snacks"],
        "Transport": ["Carburant & Péage", "Transports en commun / Train", "Entretien & Parking"],
        "Vie Quotidienne": ["Shopping & Mode", "Santé & Pharmacie", "Hygiène & Beauté", "Cadeaux & Dons"],
        "Loisirs & Sorties": [
            "Sorties (Bars/Cinéma)",
            "Abonnements (Netflix/Sport)",
            "Vacances & Week-ends",
            "Culture & Tech",
        ],
        "Famille & Proches": ["Enfants (Scolarité/Garde)", "Aides & Argent prêté", "Dépenses de couple"],
        "Épargne & Taxes": ["Investissements", "Impôts & Taxes", "Imprévus & Amendes"],
    },
}

DEFAULT_CONFIG: dict[str, Any] = {
    "downloads": [],
    "autobackup": None,
    "smart_categorization_enabled": True,
    "benchmark": "^GSPC",
    "currency": "EUR",
    "database": {"db_bank_path": "data/bank_accounts.db", "db_stock_path": "data/stock.db"},
    "custom_rules": [],
}


def load_config() -> dict[str, Any]:
    """Lit les réglages, en complétant ceux qui manquent."""
    config = copy.deepcopy(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        database = {**config["database"], **saved.get("database", {})}
        config.update(saved)
        config["database"] = database

    # Les anciennes versions enregistraient "true" ou "false" en texte
    smart = config["smart_categorization_enabled"]
    config["smart_categorization_enabled"] = smart if isinstance(smart, bool) else str(smart).lower() == "true"
    return config


def save_config(config: dict[str, Any]) -> None:
    """Écrit d'abord un fichier temporaire, pour ne jamais laisser des réglages à moitié écrits."""
    temporary = CONFIG_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(CONFIG_PATH)


def update_config(**changes: Any) -> dict[str, Any]:
    config = load_config()
    config.update(changes)
    save_config(config)
    return config


def initial_categories(config: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
    """Catégories à créer dans une base vide : celles d'un ancien `config.json`, sinon celles par défaut."""
    database = config["database"]
    result = {}
    for flow_type, key in (("income", "incomes"), ("expense", "expenses")):
        saved = database.get(key, {}).get("categories_subcategories")
        result[flow_type] = saved or DEFAULT_CATEGORIES[flow_type]
    return result


def currency_symbol(code: str) -> str:
    return CURRENCIES[code][0] if code in CURRENCIES else code
