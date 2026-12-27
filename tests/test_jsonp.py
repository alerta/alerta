import unittest

from alerta.app import create_app, db, plugins


class JsonpTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def test_callback_is_ignored(self):
        for path in ['/alerts', '/alerts/count', '/config', '/heartbeats']:
            response = self.client.get(path + '?callback=alert(document.domain)//')
            self.assertEqual(response.status_code, 200, path)
            self.assertEqual(response.mimetype, 'application/json', path)
            self.assertNotIn(b'alert(document.domain)', response.data, path)
            self.assertIsNotNone(response.json, path)
