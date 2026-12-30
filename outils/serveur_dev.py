"""
Ouvre l'interface dans un navigateur, pour la développer et la tester sans fenêtre dédiée.

    python outils/serveur_dev.py [dossier_de_données] [port]

Réservé au développement : l'application livrée ne rend jamais vos données accessibles par le réseau.
"""

import json
import os
import secrets
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Handler(SimpleHTTPRequestHandler):
    api = None
    token = ""

    def do_POST(self) -> None:
        # Le jeton empêche un autre site ouvert dans le navigateur d'appeler l'application
        if self.path != "/api" or not secrets.compare_digest(self.headers.get("X-Token", ""), self.token):
            self.send_error(403)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        answer = self.api.call(body["method"], json.dumps(body["arguments"])).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *arguments) -> None:
        pass


def serve(port: int = 8765) -> ThreadingHTTPServer:
    from api import Api
    from paths import WEB_DIR

    Handler.api = Api()
    Handler.token = os.environ.get("INSIGHTBANK_DEV_TOKEN") or secrets.token_urlsafe(24)
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(WEB_DIR)))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        os.environ["INSIGHTBANK_HOME"] = str(Path(sys.argv[1]).resolve())
    sys.path.insert(0, str(ROOT / "src"))
    server = serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    print(f"http://127.0.0.1:{server.server_address[1]}/#jeton={Handler.token}", flush=True)
    server.serve_forever()
