"""Tests de non-exposition des fichiers internes par le serveur HTTP."""
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

import app_config as cfg
import server


class StaticFileExposureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(
            ('127.0.0.1', 0), partial(server.Handler, directory=str(cfg.ROOT))
        )
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.httpd.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=3)

    def status(self, path):
        try:
            with urlopen(self.base + path, timeout=3) as response:
                response.read()
                return response.status
        except HTTPError as error:
            error.read()
            return error.code

    def test_application_and_public_icon_are_available(self):
        self.assertEqual(self.status('/'), 200)
        self.assertEqual(self.status('/assets/icone-diffuseo-ads.png'), 200)

    def test_internal_files_are_not_public(self):
        for path in (
            '/server.py', '/app_config.py', '/store.py', '/connectors.py',
            '/.env', '/connections.json', '/requirements.txt',
            '/fiche-app-store/LISEZMOI.md', '/data/private.db',
        ):
            with self.subTest(path=path):
                self.assertEqual(self.status(path), 404)


if __name__ == '__main__':
    unittest.main()
