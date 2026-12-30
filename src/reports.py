"""Bilans à enregistrer : fichiers Excel et pages web autonomes."""

import base64
import json
import re
from pathlib import Path
from typing import Any

from paths import WEB_DIR


def safe_name(name: str) -> str:
    """Nom de fichier accepté par Windows."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(" .") or "bilan"


def write_html_report(path: Path, title: str, route: str, responses: dict[str, Any]) -> None:
    """
    Écrit une page qui s'ouvre seule dans un navigateur, sans l'application ni Internet.

    C'est l'interface habituelle, avec les réponses de l'application déjà enregistrées dedans.
    """
    page = (WEB_DIR / "index.html").read_text(encoding="utf-8")

    def inline_style(match: re.Match[str]) -> str:
        css = (WEB_DIR / match.group(1)).read_text(encoding="utf-8")
        css = re.sub(r"url\((fonts/[^)]+)\)", lambda m: f"url({_data_uri(WEB_DIR / m.group(1))})", css)
        return f"<style>{css}</style>"

    def inline_script(match: re.Match[str]) -> str:
        code = (WEB_DIR / match.group(1)).read_text(encoding="utf-8")
        code = code.replace("</script", "<\\/script")
        return f"<script>{code}</script>"

    report = json.dumps({"route": route, "responses": responses}, ensure_ascii=False).replace("</", "<\\/")
    page = re.sub(r'<link rel="stylesheet" href="([^"]+)">', inline_style, page)
    page = re.sub(r'<script src="([^"]+)"></script>', inline_script, page)
    page = page.replace("<title>InsightBank</title>", f"<title>{_escape(title)}</title>")
    page = page.replace("</head>", f"<script>window.INSIGHT_REPORT = {report};</script></head>", 1)
    path.write_text(page, encoding="utf-8")


def _data_uri(path: Path) -> str:
    return "data:font/woff2;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;")
