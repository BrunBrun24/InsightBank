import inspect
import sys
import types
from pathlib import Path


def test_window_opens_the_page_with_a_full_path(home, monkeypatch):
    """Avec un chemin relatif, pywebview cherchait la page dans src/src/web."""
    opened = []
    fake = types.SimpleNamespace(
        create_window=lambda title, url, **options: opened.append((url, options)),
        start=lambda open_accounts, **options: open_accounts(),
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    import main

    main.main()
    url, options = opened[0]
    assert Path(url).is_absolute() and Path(url).is_file()
    assert options["maximized"]


def test_bridge_parameters_are_safe_in_javascript():
    from main import Bridge

    assert not {"arguments", "eval", "window", "self"} & set(list(inspect.signature(Bridge.call).parameters)[1:])


def test_bridge_waits_for_the_accounts_and_reports_a_failure(home, monkeypatch):
    import api
    from main import Bridge

    bridge = Bridge()
    bridge._open()
    assert '"ok"' in bridge.call("state", "[]")

    monkeypatch.setattr(api, "Api", lambda _choose: 1 / 0)
    broken = Bridge()
    broken._open()
    assert "erreurs.log" in broken.call("state", "[]")


def test_save_dialog(monkeypatch):
    from main import Bridge

    calls = []
    window = types.SimpleNamespace(
        create_file_dialog=lambda kind, **options: calls.append((kind, options)) or ("C:/a.xlsx",)
    )
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(FileDialog=types.SimpleNamespace(SAVE=30)))
    bridge = Bridge()
    bridge._window = window
    assert bridge._choose_file("C:/", "a.xlsx", "Classeur Excel") == "C:/a.xlsx"
    assert calls[0][0] == 30 and calls[0][1]["file_types"] == ("Classeur Excel (*.xlsx)",)
    window.create_file_dialog = lambda *_, **__: None
    assert bridge._choose_file("C:/", "a.xlsx", "Classeur Excel") is None
