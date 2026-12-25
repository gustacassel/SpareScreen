"""Who may use each address of the server, for every route in the table."""

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from sparescreen import images, server
from sparescreen.config import ConfigStore
from sparescreen.pairing import COOKIE, Pairing
from sparescreen.panel import Panel
from sparescreen.photos import Photos

KEY = "k" * 24


class Media:
    name = "media"

    def read(self):
        return {"available": True}

    def control(self, action):
        return action == "next"


class ServerCase(unittest.TestCase):
    TRUST_LOCALHOST = True  # False: as seen from another device on the network

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        (tmp / "album").mkdir()
        (tmp / "album" / "a.gif").write_bytes(b"GIF89a")
        config = ConfigStore(tmp / "config.json")
        config.set_photos_dir(str(tmp / "album"))
        photos = Photos(config.photos_dir)
        cls.photo = "/photo/" + photos.listing()["photos"][0]
        cls.art = "/" + images.put("test-routes", b"png", "image/png")
        pairing = Pairing(tmp / "devices.json", trust_localhost=cls.TRUST_LOCALHOST)
        cls.cookie = {"Cookie": f"{COOKIE}={pairing.pair(pairing.code)[0]}"}
        cls.server = server.serve("127.0.0.1", 0, [config, Media(), photos], 0.2, config, pairing,
                                  info={"version": "test"}, panel=Panel(pairing, key=KEY))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def ask(self, method, path, body=None, headers=None):
        """(status, headers, body); streams are left after their headers."""
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        try:
            conn.request(method, path, None if body is None else json.dumps(body), headers or {})
            resp = conn.getresponse()
            stream = resp.headers["Content-Type"] == "text/event-stream"
            return resp.status, resp.headers, b"" if stream else resp.read()
        finally:
            conn.close()


class FromTheNetworkTest(ServerCase):
    TRUST_LOCALHOST = False

    def test_the_whole_table(self):
        """Every route refuses who it says it refuses; a new one is covered by being there."""
        evil = {"Host": f"evil.example:{self.server.server_address[1]}", "X-Panel-Key": KEY}
        for method, routes in (("GET", server.GET_ROUTES), ("POST", server.POST_ROUTES)):
            for path, route in routes.items():
                refused = server.REFUSED.get(route.access)
                if refused is None:
                    continue
                with self.subTest(path=path, access=route.access):
                    status, _, body = self.ask(method, path, {} if method == "POST" else None, evil)
                    self.assertEqual(status, refused)
                    self.assertEqual(body == b"{}", route.refuse_json)

    def test_public_routes(self):
        # Adding one here should be a decision: they answer to anybody on the network.
        public = [path for routes in (server.GET_ROUTES, server.POST_ROUTES)
                  for path, route in routes.items() if route.access == server.PUBLIC]
        self.assertEqual(public, ["/whoami", "/auth", "/pair"])

    def test_paired(self):
        for path in ("/names", "/history", "/events", "/photos", self.photo, self.art):
            self.assertEqual(self.ask("GET", path)[0], 401, path)
            self.assertEqual(self.ask("GET", path, headers=self.cookie)[0], 200, path)
        for path, body in (("/config", {}), ("/media", {"action": "next"}), ("/handoff", {}), ("/names/works", {})):
            self.assertEqual(self.ask("POST", path, body)[0], 401, path)
            self.assertEqual(self.ask("POST", path, body, self.cookie)[0], 200, path)

    def test_images(self):
        for path, ctype, data in ((self.photo, "image/gif", b"GIF89a"), (self.art, "image/png", b"png")):
            _, headers, body = self.ask("GET", path, headers=self.cookie)
            self.assertEqual((headers["Content-Type"], body), (ctype, data))
            self.assertEqual(headers["Cache-Control"], "private, max-age=86400")
        for path in ("/photo/none", "/art/none", "/photo/", "/art/"):
            self.assertEqual(self.ask("GET", path)[0], 401, path)  # doesn't even say whether it exists
            self.assertEqual(self.ask("GET", path, headers=self.cookie)[0], 404, path)


class FromThisPcTest(ServerCase):
    def test_the_key_goes_in_the_address_only_for_the_stream(self):
        key = {"X-Panel-Key": KEY}
        self.assertEqual(self.ask("GET", "/panel/state", headers=key)[0], 200)
        self.assertEqual(self.ask("GET", "/panel/state?key=" + KEY)[0], 403)
        self.assertEqual(self.ask("GET", "/panel/events?key=" + KEY)[0], 200)
        self.assertEqual(self.ask("GET", "/panel/events?key=wrong")[0], 403)
        self.assertEqual(self.ask("POST", "/panel/action?key=" + KEY, {"action": "x"})[0], 403)
        self.assertEqual(json.loads(self.ask("POST", "/panel/action", {"action": "x"}, key)[2]), {"ok": False})

    def test_bodies_that_are_not_objects(self):
        for path, status in (("/names/works", 404), ("/media", 401), ("/panel/action", 403), ("/config", 200)):
            self.assertEqual(self.ask("POST", path, [], {"X-Panel-Key": KEY})[0], status, path)

    def test_unknown_addresses(self):
        for path in ("/photos/", "/art", "/photo", "/whoami/", "/pair", "/config", "//evil"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)
        self.assertEqual(self.ask("POST", "/history", {})[0], 404)
        self.assertEqual(self.ask("POST", "/history", {}, {"Origin": "https://evil.example"})[0], 403)

    def test_info(self):
        self.assertEqual(json.loads(self.ask("GET", "/info")[2]), {"version": "test"})


class TableTest(unittest.TestCase):
    def test_every_route_is_answerable(self):
        handler = server.make_handler(server.Hub(), None, None, None, server.Clients(), None)
        for route in list(server.GET_ROUTES.values()) + list(server.POST_ROUTES.values()):
            self.assertTrue(callable(getattr(handler, route.handler, None)), route)
            self.assertIn(route.needs, ("", "config", "pairing", "panel", "media", "photos"))

    def test_features_not_in_use_do_not_exist(self):
        srv = server.serve("127.0.0.1", 0, [], 0.2)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        for method, path, status in (("GET", "/photos", 404), ("GET", "/photo/x", 404), ("POST", "/pair", 404),
                                     ("POST", "/media", 404), ("POST", "/config", 404), ("POST", "/panel/action", 404),
                                     ("GET", "/panel/state", 403), ("GET", "/history", 200)):
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
            conn.request(method, path, "{}" if method == "POST" else None)
            self.assertEqual(conn.getresponse().status, status, path)
            conn.close()


del ServerCase  # only a base: unittest would run it on its own


if __name__ == "__main__":
    unittest.main()
