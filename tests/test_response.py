import json
import unittest

from alerta.app import create_app, db
from alerta.utils.response import absolute_url


class ApiResponseTestCase(unittest.TestCase):

    def setUp(self):
        test_config = {
            'TESTING': True,
            'BASE_URL': 'https://api.alerta.dev:9898/_'
        }
        self.app = create_app(test_config)
        self.client = self.app.test_client()

        self.prod_alert = {
            'id': 'custom-alert-id',
            'resource': 'node404',
            'event': 'node_down',
            'environment': 'Production',
            'severity': 'major',
            'correlate': ['node_down', 'node_marginal', 'node_up'],
            'service': ['Core', 'Web', 'Network'],
            'group': 'Network',
            'tags': ['level=20', 'switch:off']
        }

    def tearDown(self):
        db.destroy()

    def test_response_custom_id(self):

        # create alert
        response = self.client.post('/alert', json=self.prod_alert)
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['alert']['id'], 'custom-alert-id')
        self.assertEqual(data['id'], 'custom-alert-id')
        self.assertEqual(data['status'], 'ok')

    def test_response_href(self):

        # create alert
        response = self.client.post('/alert', json=self.prod_alert)
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['alert']['href'], 'https://api.alerta.dev:9898/_/alert/custom-alert-id')
        self.assertEqual(data['status'], 'ok')


class AbsoluteUrlTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'BASE_URL': ''})

    def tearDown(self):
        db.destroy()

    def test_index_without_base_url(self):

        response = self.app.test_client().get('/')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        hrefs = {link['rel']: link['href'] for link in data['links']}
        self.assertEqual(hrefs['api.index'], 'http://localhost/')
        self.assertEqual(hrefs['api.search_alerts'], 'http://localhost/alerts')

    def test_base_url_with_and_without_trailing_slash(self):

        for base_url in ['https://alerta.example.com/api', 'https://alerta.example.com/api/']:
            self.app.config['BASE_URL'] = base_url
            with self.app.test_request_context():
                self.assertEqual(absolute_url('/'), 'https://alerta.example.com/api/')
                self.assertEqual(absolute_url('/alerts'), 'https://alerta.example.com/api/alerts')

    def test_outside_request_without_base_url(self):

        with self.app.app_context():
            self.assertEqual(absolute_url('/alerts'), '/alerts')
