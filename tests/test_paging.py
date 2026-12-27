import unittest

from alerta.app import create_app, db, plugins


class PagingTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'MAX_PAGE_SIZE': 20})
        self.client = self.app.test_client()
        for i in range(3):
            alert = {'resource': f'web{i}', 'event': 'node_down', 'environment': 'Production', 'service': ['Web']}
            self.assertEqual(self.client.post('/alert', json=alert).status_code, 201)

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def test_zero_or_negative_page_size_rejected(self):
        for params in ['page-size=0', 'page-size=-1', 'limit=0', 'limit=-5']:
            for path in ['/alerts', '/alerts/history', '/alerts/top10/count', '/blackouts', '/heartbeats', '/keys', '/users',
                         '/customers', '/perms', '/groups']:
                response = self.client.get(f'{path}?{params}')
                self.assertEqual(response.status_code, 400, (path, params, response.json))
                self.assertEqual(response.json['message'], 'page-size must be a positive integer')

    def test_page_size_capped(self):
        response = self.client.get('/alerts?page-size=100000000')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['pageSize'], 20)

        response = self.client.get('/alerts?limit=100000000')
        self.assertEqual(response.json['pageSize'], 20)

        response = self.client.get('/alerts?page-size=2')
        self.assertEqual(response.json['pageSize'], 2)
        self.assertEqual(len(response.json['alerts']), 2)
        self.assertTrue(response.json['more'])

    def test_default_page_size(self):
        response = self.client.get('/alerts')
        self.assertEqual(response.json['pageSize'], self.app.config['DEFAULT_PAGE_SIZE'])

    def test_web_ui_page_size_allowed_by_default(self):
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        response = app.test_client().get('/users?page-size=1000')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['pageSize'], 1000)
