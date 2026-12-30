"""Erreurs montrées à l'utilisateur, et journal des autres."""

from datetime import datetime


class UserError(Exception):
    """Erreur dont le message, en français, peut être montré tel quel à l'utilisateur."""


def log_error(details: str) -> None:
    from paths import in_home

    try:
        with in_home("erreurs.log").open("a", encoding="utf-8") as file:
            file.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\n{details}\n")
    except OSError:
        pass
