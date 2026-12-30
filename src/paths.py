"""Emplacements des fichiers : ressources livrées avec l'application et données de l'utilisateur."""

import os
import sys
from pathlib import Path

# Ressources en lecture seule (page web, polices, bibliothèques)
RESOURCES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
WEB_DIR = RESOURCES_DIR / "web"


def _is_writable(folder: Path) -> bool:
    try:
        probe = folder / ".insightbank_test"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _find_home() -> Path:
    """
    Dossier qui contient `config.json` et `data/`.

    Les données restent à côté de l'application, comme dans les versions précédentes. Si ce dossier
    est protégé (Program Files par exemple), elles vont dans le profil de l'utilisateur.
    """
    if forced := os.environ.get("INSIGHTBANK_HOME"):
        home = Path(forced)
        home.mkdir(parents=True, exist_ok=True)
        return home

    if getattr(sys, "frozen", False):
        home = Path(sys.executable).resolve().parent
    else:
        home = Path(__file__).resolve().parent.parent

    if _is_writable(home):
        return home

    fallback = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "InsightBank"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


HOME_DIR = _find_home()


def in_home(path: str | Path) -> Path:
    """Rend absolu un chemin relatif au dossier de l'application."""
    path = Path(path)
    return path if path.is_absolute() else HOME_DIR / path
