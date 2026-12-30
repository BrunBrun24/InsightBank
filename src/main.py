"""Ouvre InsightBank dans sa propre fenêtre."""

import json
import os
import sys
import threading
import traceback

from errors import UserError, log_error
from paths import WEB_DIR


def check() -> None:
    """Vérifie, sans ouvrir de fenêtre, qu'un exécutable contient tout ce qu'il faut (`InsightBank --verifier`)."""
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        os.environ["INSIGHTBANK_HOME"] = folder
        import importlib

        import paths

        importlib.reload(paths)
        import yfinance  # noqa: F401  (chargé seulement au besoin : on s'assure qu'il est bien livré)

        from api import Api

        answer = json.loads(Api().call("state"))
        assert "ok" in answer and (WEB_DIR / "index.html").exists()
    print("InsightBank est complet.")


class Bridge:
    """Seul objet visible par la page : une unique méthode, qui passe par les contrôles de l'API."""

    def __init__(self) -> None:
        self._ready = threading.Event()
        self._api = None
        self._window = None
        self._problem = "Vos comptes n'ont pas pu être ouverts. Le détail est dans erreurs.log."

    def _open(self) -> None:
        """Ouvre les comptes en arrière-plan : la fenêtre apparaît tout de suite, avec sa barre de chargement."""
        try:
            from api import Api

            self._api = Api(self._choose_file, self._choose_folder)
        except Exception as error:
            log_error(traceback.format_exc())
            if isinstance(error, UserError):
                self._problem = str(error)
        finally:
            self._ready.set()

    def _choose_file(self, folder: str, name: str, kind: str) -> str | None:
        """Fenêtre « Enregistrer sous » de Windows."""
        import webview

        extension = name.rpartition(".")[2]
        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE, directory=folder, save_filename=name, file_types=(f"{kind} (*.{extension})",)
        )
        return (chosen if isinstance(chosen, str) else chosen[0]) if chosen else None

    def _choose_folder(self, folder: str) -> str | None:
        import webview

        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=folder)
        return (chosen if isinstance(chosen, str) else chosen[0]) if chosen else None

    # pywebview recopie ces noms de paramètres en JavaScript, où « arguments » est déjà pris
    def call(self, method: str, payload: str) -> str:
        self._ready.wait()
        if self._api is None:
            return json.dumps({"error": self._problem})
        return self._api.call(method, payload)


def show_error(message: str) -> None:
    """Dernier recours quand la fenêtre n'a pas pu s'ouvrir."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "InsightBank", 0x10)
    elif sys.stderr:
        print(message, file=sys.stderr)


def main() -> None:
    try:
        import webview

        bridge = Bridge()
        bridge._window = webview.create_window(
            "InsightBank",
            str(WEB_DIR / "index.html"),  # chemin complet : pywebview devine mal les chemins relatifs
            js_api=bridge,
            width=1360,
            height=900,
            min_size=(980, 640),
            maximized=True,
            background_color="#F2F1FA",
            text_select=True,
        )
        # Sous Windows, on refuse le vieux moteur d'Internet Explorer : la page n'y fonctionnerait pas
        webview.start(bridge._open, gui="edgechromium" if sys.platform == "win32" else None)
    except Exception as error:
        log_error(traceback.format_exc())
        show_error(
            f"InsightBank n'a pas pu s'ouvrir.\n\n{error}\n\nLe détail est dans erreurs.log. Sur un Windows ancien, "
            "il faut parfois installer « WebView2 Runtime », gratuit sur le site de Microsoft."
        )
        sys.exit(1)


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        check()
    else:
        main()
