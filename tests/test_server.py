import threading
import urllib.request

from atk.server import make_server


def test_serves_web_app():
    httpd = make_server(0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        for path, ctype in (("/", "text/html"), ("/app.js", "text/javascript"), ("/atk.json", "application/json")):
            with urllib.request.urlopen(base + path) as r:
                assert r.status == 200 and r.headers["Content-Type"].startswith(ctype), path
    finally:
        httpd.shutdown()
