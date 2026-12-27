import unittest

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class AlertLookupTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
        })
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            keys = {
                'admin': ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin'),
                'alice': ApiKey(user='alice@alpha.example', scopes=[Scope.read, Scope.write], text='alice', customer='AlphaCo'),
                'bob': ApiKey(user='bob@beta.example', scopes=[Scope.read, Scope.write], text='bob', customer='BetaCo'),
            }
            self.headers = {name: {'Authorization': f'Key {key.create().key}'} for name, key in keys.items()}

    def tearDown(self):
        db.destroy()

    def create_alert(self, who, resource, **kwargs):
        response = self.client.post('/alert', headers=self.headers[who], json={
            'resource': resource, 'event': 'Test', 'environment': 'Production', 'service': ['Web'], 'severity': 'major', **kwargs
        })
        self.assertEqual(response.status_code, 201, response.data)
        return response.json['id']

    def create_heartbeat(self, who, origin, **kwargs):
        response = self.client.post('/heartbeat', headers=self.headers[who], json={'origin': origin, **kwargs})
        self.assertEqual(response.status_code, 201, response.data)
        return response.json['id']

    def get(self, who, path):
        response = self.client.get(path, headers=self.headers[who])
        return response.status_code, (response.json.get('alert') or response.json.get('heartbeat') or {}).get('id')

    def test_exact_alert_id_wins_over_prefix(self):
        self.create_alert('alice', 'r1', id='abcdefgh-2')
        self.create_alert('alice', 'r2', id='abcdefgh')
        self.assertEqual(self.get('alice', '/alert/abcdefgh'), (200, 'abcdefgh'))

    def test_alert_id_wins_over_last_receive_id(self):
        other = self.create_alert('alice', 'r1')
        self.create_alert('alice', 'r1', id='shared-1')
        self.create_alert('alice', 'r2', id='shared-1')
        self.assertEqual(self.get('alice', '/alert/shared-1')[1], 'shared-1')
        self.assertEqual(self.get('alice', f'/alert/{other}')[1], other)

    def test_last_receive_id_still_found(self):
        first = self.create_alert('alice', 'r1')
        self.create_alert('alice', 'r1', id='duplicate-1')
        self.assertEqual(self.get('alice', '/alert/duplicate-1'), (200, first))

    def test_alert_prefix_only_for_8_characters(self):
        id = self.create_alert('alice', 'r1')
        self.assertEqual(self.get('alice', f'/alert/{id[:8]}'), (200, id))
        for prefix in (id[:1], id[:4], id[:7], id[:9], id[:20]):
            self.assertEqual(self.get('alice', f'/alert/{prefix}')[0], 404, prefix)
        self.assertEqual(self.get('alice', f'/alert/{id[:8]}/notes')[0], 200)

    def test_alert_prefix_keeps_customer_filter(self):
        bob = self.create_alert('bob', 'r1')
        self.assertEqual(self.get('alice', f'/alert/{bob[:8]}')[0], 404)
        self.assertEqual(self.get('alice', f'/alert/{bob}')[0], 404)
        self.assertEqual(self.get('admin', f'/alert/{bob[:8]}'), (200, bob))

    def test_alert_prefix_is_escaped(self):
        self.create_alert('alice', 'r1', id='a.cdefgh-1')
        self.assertEqual(self.get('alice', '/alert/a.cdefgh'), (200, 'a.cdefgh-1'))
        self.assertEqual(self.get('alice', '/alert/a.......')[0], 404)
        self.assertEqual(self.get('alice', '/alert/.*......')[0], 404)

    def test_exact_heartbeat_id_wins_over_prefix(self):
        self.create_heartbeat('alice', 'o1', id='hbabcdef-2')
        self.create_heartbeat('alice', 'o2', id='hbabcdef')
        self.assertEqual(self.get('alice', '/heartbeat/hbabcdef'), (200, 'hbabcdef'))

    def test_heartbeat_prefix_only_for_8_characters(self):
        id = self.create_heartbeat('alice', 'o1')
        self.assertEqual(self.get('alice', f'/heartbeat/{id[:8]}'), (200, id))
        for prefix in (id[:1], id[:4], id[:7], id[:9]):
            self.assertEqual(self.get('alice', f'/heartbeat/{prefix}')[0], 404, prefix)
        bob = self.create_heartbeat('bob', 'o1')
        self.assertEqual(self.get('alice', f'/heartbeat/{bob[:8]}')[0], 404)
