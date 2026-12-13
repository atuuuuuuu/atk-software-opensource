import http.client
import json
import threading

import pytest

from atk.mouse import Mouse, NotFound
from atk.server import make_server
from fake import FakeDongle


@pytest.fixture
def server(tmp_path):
    state = {"dongle": FakeDongle(), "present": True}

    def opener():
        if not state["present"]:
            raise NotFound("No ATK 8K dongle found.")
        return Mouse(state["dongle"], backup_dir=tmp_path)

    httpd = make_server(0, opener)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1], state
    httpd.shutdown()


def call(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port)
    h = {"Host": f"127.0.0.1:{port}"}
    if body is not None:
        h |= {"Content-Type": "application/json", "X-ATK": "1"}
    h |= headers or {}
    c.request(method, path, None if body is None else json.dumps(body), h)
    r = c.getresponse()
    data = r.read()
    return r.status, json.loads(data) if r.getheader("Content-Type") == "application/json" else data


def test_status(server):
    port, _ = server
    status, s = call(port, "GET", "/api/status")
    assert status == 200
    assert s["info"]["model"] == "ATK F1 Ultimate" and s["awake"] and s["battery"] == 100
    assert s["settings"]["stages"][0] == [400, 400]


def test_put_settings(server):
    port, state = server
    status, s = call(port, "PUT", "/api/settings", {"polling_rate": 4000, "stages": [[800, 800], 1600]})
    assert status == 200 and s["polling_rate"] == 4000 and s["stages"] == [[800, 800], [1600, 1600]]


def test_bad_input_is_400_and_writes_nothing(server):
    port, state = server
    for body in ({"polling_rate": 3}, {"stages": "x"}, {"bogus": 1}, [1]):
        status, r = call(port, "PUT", "/api/settings", body)
        assert status == 400 and r["error"], body
    assert state["dongle"].writes() == []


def test_snap(server):
    port, _ = server
    assert call(port, "GET", "/api/snap?dpi=10020") == (200, {"dpi": 10050})


def test_backup_restore_roundtrip(server):
    port, state = server
    _, b = call(port, "GET", "/api/backup")
    call(port, "PUT", "/api/settings", {"polling_rate": 125})
    status, s = call(port, "POST", "/api/restore", b)
    assert status == 200 and s["polling_rate"] == 1000


def test_cross_site_protection(server):
    port, state = server
    assert call(port, "GET", "/api/status", headers={"Host": "evil.example:80"})[0] == 403
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request("PUT", "/api/settings", json.dumps({"polling_rate": 125}),
              {"Host": f"127.0.0.1:{port}", "Content-Type": "text/plain"})
    assert c.getresponse().status == 403
    assert state["dongle"].writes() == []


def test_asleep_is_409(server):
    port, state = server
    state["dongle"].awake = False
    status, s = call(port, "GET", "/api/status")
    assert status == 200 and s["awake"] is False and s["settings"] is None
    assert call(port, "PUT", "/api/settings", {"polling_rate": 2000})[0] == 409


def test_no_dongle_is_503(server):
    port, state = server
    state["present"] = False
    assert call(port, "GET", "/api/status")[0] == 503


def test_static_files(server):
    port, _ = server
    for path in ("/", "/app.js", "/style.css"):
        assert call(port, "GET", path)[0] == 200
    assert call(port, "GET", "/../atk/mouse.py")[0] == 404
