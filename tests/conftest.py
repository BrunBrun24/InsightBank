import base64
import io
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

# Avant tout import : les tests ne doivent jamais toucher aux vraies données
os.environ["INSIGHTBANK_HOME"] = tempfile.mkdtemp(prefix="insightbank_tests_")
os.environ["INSIGHTBANK_NO_OPEN"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import api as api_module  # noqa: E402
import config  # noqa: E402
import paths  # noqa: E402

TODAY = date(2026, 12, 30)


def files(**contents: bytes) -> list[dict]:
    """files(releve_csv=b"…") : fichiers tels que la page les envoie."""
    return [{"name": n.replace("_", "."), "data": base64.b64encode(d).decode()} for n, d in contents.items()]


def excel(rows, columns) -> bytes:
    buffer = io.BytesIO()
    pd.DataFrame(rows, columns=columns).to_excel(buffer, index=False)
    return buffer.getvalue()


class Client:
    """Appelle l'application comme le fait la page web, en JSON."""

    def __init__(self) -> None:
        self.api = api_module.Api()

    def __call__(self, method, *arguments):
        answer = json.loads(self.api.call(method, json.dumps(arguments)))
        if "error" in answer:
            raise AssertionError(answer["error"])
        return answer["ok"]

    def error(self, method, *arguments) -> str:
        return json.loads(self.api.call(method, json.dumps(arguments))).get("error", "")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "HOME_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    return tmp_path


@pytest.fixture
def app(home):
    return Client()


@pytest.fixture
def demo(home, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_CATEGORIES", {"income": {}, "expense": {}})
    from demo import fill

    client = Client()
    fill(client.api, TODAY)
    return client
