import unittest
from urllib.parse import quote

from alerta.app import create_app, db, plugins

INVALID = quote('([')


class InvalidRegexTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        alert = {'resource': 'web01', 'event': 'node_down', 'environment': 'Production', 'service': ['Web']}
        self.assertEqual(self.client.post('/alert', json=alert).status_code, 201)

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def test_invalid_regex_is_bad_request(self):
        queries = [
            f'resource=~{INVALID}&resource=web02',
            f'resource!=~{INVALID}&resource!=web02',
            f'id={INVALID}&id=abc',
            'q=' + quote('resource:/([/'),
            'q=' + quote('/([/'),
        ]
        if not self.app.config['DATABASE_URL'].startswith('postgres'):
            # PostgreSQL matches a single value with ILIKE or LIKE, not a regex
            queries += [f'resource=~{INVALID}', f'resource!=~{INVALID}', f'id={INVALID}']
        for query in queries:
            for path in ['/alerts', '/alerts/count', '/alerts/top10/count', '/environments', '/services']:
                response = self.client.get(f'{path}?{query}')
                self.assertEqual(response.status_code, 400, (path, query, response.json))
                self.assertEqual(response.json['message'], 'Invalid regular expression')
        response = self.client.get(f'/alerts/history?resource=~{INVALID}&resource=web02')
        self.assertEqual(response.status_code, 400, response.json)
        response = self.client.get(f'/blackouts?environment=~{INVALID}&environment=x')
        self.assertEqual(response.status_code, 400, response.json)

        response = self.client.delete(f'/_bulk/alerts?resource=~{INVALID}&resource=web02')
        self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.client.get('/alerts/count').json['total'], 1)

    def test_valid_regex_still_works(self):
        for query in ['resource=~web', 'resource=~^web0[0-9]$&resource=x', 'q=' + quote('resource:/web.*/')]:
            response = self.client.get(f'/alerts?{query}')
            self.assertEqual(response.status_code, 200, (query, response.json))
            self.assertEqual(response.json['total'], 1, query)
