"""
Crée des données entièrement fictives, pour essayer l'application ou la tester.

    python outils/demo.py mon_dossier
"""

import math
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

TREE = {
    "expense": {
        "Logement": ["Loyer", "Énergie", "Internet"],
        "Alimentation": ["Courses", "Restaurants", "Boulangerie"],
        "Transport": ["Train", "Carburant", "Bus"],
        "Loisirs": ["Culture", "Sorties", "Vacances"],
        "Vie quotidienne": ["Shopping", "Santé", "Cadeaux"],
        "Abonnements": ["Sport", "Téléphone", "Streaming"],
        "Impôts": ["Taxe foncière"],
    },
    "income": {"Revenus": ["Salaire", "Primes", "Intérêts"], "Remboursements": ["Amis", "Santé et mutuelle"]},
}
STOCKS = [
    # ticker, nom, devise, cours de départ, tendance annuelle, agitation
    ("MONDE.PA", "ETF Monde", "EUR", 100, 0.08, 0.009),
    ("EUROPE.PA", "ETF Europe", "EUR", 60, 0.05, 0.010),
    ("ENERGIE", "Actions énergie", "USD", 45, 0.04, 0.016),
    ("SANTE.PA", "Actions santé", "EUR", 30, 0.06, 0.013),
    ("^GSPC", "S&P 500", "USD", 3800, 0.07, 0.009),
    ("EURUSD=X", "Euro / USD", "USD", 1.1, 0.0, 0.003),
]


def fill(api, today: date) -> None:
    """Remplit une application vide."""
    rng = random.Random(7)
    bank, stock = api._bank, api._stock

    children = {}
    for flow, tree in TREE.items():
        for name, subs in tree.items():
            category = bank.add_category(name, flow)
            for sub in subs:
                children[sub] = bank.add_sub_category(category, sub)

    checking = bank.add_account("Compte courant", "EUR", 1200)
    savings = bank.add_account("Livret A", "EUR", 6000)
    rows = []

    def add(account: int, day: date, label: str, sub: str | None, amount: float, comment: str = "") -> None:
        if day <= today:
            category = next((c["id"] for c in tree if any(k["name"] == sub for k in c["children"])), None)
            rows.append(
                {
                    "bank_account_id": account,
                    "operation_date": day.isoformat(),
                    "label": label,
                    "amount": round(amount, 2),
                    "category_id": category,
                    "sub_category_id": children.get(sub),
                    "comment": comment,
                }
            )

    tree = bank.categories()
    first_year = today.year - 6
    for year in range(first_year, today.year + 1):
        growth = 1 + 0.03 * (year - first_year)
        for month in range(1, 13):

            def on(day: int, y: int = year, m: int = month) -> date:
                return date(y, m, day)

            add(checking, on(23), "Salaire", "Salaire", 2050 * growth)
            add(checking, on(5), "Loyer", "Loyer", -580 * growth)
            add(checking, on(21), "Électricité", "Énergie", -rng.uniform(45, 95))
            add(checking, on(9), "Box Internet", "Internet", -29.99)
            add(checking, on(20), "Forfait mobile", "Téléphone", -12.99)
            add(checking, on(7), "Salle de sport", "Sport", -35)
            for day in (3, 10, 17, 26):
                add(checking, on(day), "Supermarché des Halles", "Courses", -rng.uniform(38, 78) * growth)
            add(checking, on(12), "Restaurant Le Quai", "Restaurants", -rng.uniform(22, 58))
            add(checking, on(19), "Café du Port", "Restaurants", -rng.uniform(6, 19))
            add(checking, on(14), "Train Paris-Lyon", "Train", -rng.uniform(45, 80))
            add(checking, on(16), "Cinéma Lumière", "Sorties", -rng.uniform(12, 40))
            add(checking, on(27), "Virement vers Livret A", None, -150)
            add(savings, on(27), "Virement depuis Compte courant", None, 150)
            if month % 3 == 0:
                add(checking, on(25), "Remboursement Camille", "Amis", rng.uniform(20, 60), "Cadeau commun")
            if month == 6:
                add(checking, on(24), "Prime annuelle", "Primes", 450 * growth)
            if month == 7:
                add(checking, on(11), "Location Bretagne", "Vacances", -480, "Une semaine à la mer")
            if month == 10:
                add(checking, on(15), "Taxe foncière", "Taxe foncière", -420, "")
        add(savings, date(year, 12, 31), "Intérêts annuels", "Intérêts", 180 * growth)
    bank.add_operations(rows)

    portfolio = stock.add_portfolio("Portefeuille actions", "EUR")
    start = date(first_year, 1, 1)
    days = [start + timedelta(days=i) for i in range((today - start).days + 1)]
    quotes: dict[str, dict[str, float]] = {}
    for ticker, name, currency, price, trend, noise in STOCKS:
        stock.save_stock({"ticker": ticker, "name": name, "currency": currency})
        quotes[ticker] = {}
        for day in days:
            if day.weekday() < 5:
                price *= math.exp(trend / 252 + noise * rng.gauss(0, 1))
                quotes[ticker][day.isoformat()] = round(price, 4)
        stock.save_history(ticker, list(quotes[ticker].items()))

    def price_on(ticker: str, day: date) -> float:
        while day.isoformat() not in quotes[ticker]:
            day -= timedelta(days=1)
        value = quotes[ticker][day.isoformat()]
        return round(value / price_on("EURUSD=X", day), 4) if ticker == "ENERGIE" else value

    orders = []
    for number in range(8):
        day = date(first_year, 2, 10) + timedelta(days=260 * number)
        ticker = ("MONDE.PA", "EUROPE.PA", "ENERGIE", "SANTE.PA")[number % 4]
        if day <= today:
            orders.append({"type": "deposit", "date": day, "amount": 701})
            orders.append(
                {"type": "buy", "date": day, "ticker": ticker, "amount": 700, "price": price_on(ticker, day), "fee": 1}
            )
    sale = date(today.year - 1, 3, 11)
    orders.append(
        {
            "type": "sell",
            "date": sale,
            "ticker": "MONDE.PA",
            "amount": 400,
            "price": price_on("MONDE.PA", sale),
            "fee": 1,
        }
    )
    for year in range(first_year + 1, today.year + 1):
        for day in (date(year, 6, 20), date(year, 9, 19)):
            if day <= today:
                orders.append({"type": "dividend", "date": day, "ticker": "MONDE.PA", "amount": 14 + year - first_year})
    orders.sort(key=lambda row: row["date"])
    stock.add_transactions([{**row, "portfolio_id": portfolio, "date": row["date"].isoformat()} for row in orders])
    api._changed()


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "demo").resolve()
    if (folder / "data").exists():
        sys.exit(f"{folder} contient déjà des données : choisissez un autre dossier.")
    os.environ["INSIGHTBANK_HOME"] = str(folder)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

    import config

    config.DEFAULT_CATEGORIES = {"income": {}, "expense": {}}
    from api import Api

    fill(Api(), date.today())
    print(f"Données fictives créées dans {folder}")


if __name__ == "__main__":
    main()
