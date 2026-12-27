import json
import unittest

from mohawk import Sender

from alerta.app import create_app, db
from alerta.auth.hmac import NonceCache
from alerta.models.enums import Scope
from alerta.models.key import ApiKey

ACCESS_KEY = 'cc3b7f30-360e-47bc-8abb-c0a27625e134'
SECRET_KEY = 'MjM0ODU4NGI1YWQxZWMyYzcxNjAxZDA4MzczNGQ1M2IK'


class HmacAuthTestCase(unittest.TestCase):

    def setUp(self):
        self.config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
            'HMAC_AUTH_CREDENTIALS': [{'key': ACCESS_KEY, 'secret': SECRET_KEY, 'algorithm': 'sha256'}],
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            key = ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin').create()
        self.admin = {'Authorization': f'Key {key.key}'}

        self.alert = {'resource': 'r1', 'event': 'Test', 'environment': 'Production', 'service': ['Web'], 'severity': 'major'}

    def tearDown(self):
        db.destroy()

    def hawk(self, method, path, body=None):
        content = json.dumps(body) if body is not None else ''
        sender = Sender(
            credentials={'id': ACCESS_KEY, 'key': SECRET_KEY, 'algorithm': 'sha256'},
            url=f'http://localhost{path}',
            method=method,
            content=content,
            content_type='application/json',
        )
        return {'Authorization': sender.request_header, 'Content-Type': 'application/json'}, content

    def request(self, method, path, body=None):
        headers, content = self.hawk(method, path, body)
        return self.client.open(path, method=method, headers=headers, data=content)

    def test_forwarding_requests_allowed(self):
        response = self.request('POST', '/alert', {**self.alert, 'customer': 'BetaCo'})
        self.assertEqual(response.status_code, 201, response.data)
        alert_id = response.json['id']
        self.assertEqual(response.json['alert']['customer'], 'BetaCo')

        response = self.request('PUT', f'/alert/{alert_id}/action', {'action': 'ack', 'text': 'forwarded', 'timeout': None})
        self.assertEqual(response.status_code, 200, response.data)
        response = self.request('GET', '/alerts')
        self.assertEqual(response.status_code, 200, response.data)
        response = self.request('DELETE', f'/alert/{alert_id}')
        self.assertEqual(response.status_code, 200, response.data)

    def test_other_resources_refused(self):
        response = self.client.post('/user', headers=self.admin, json={'name': 'U', 'email': 'u@alerta.io', 'password': 'Passw0rd-xyz'})
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.json['id']

        for method, path, body in [
            ('DELETE', f'/user/{user_id}', None),
            ('PUT', f'/user/{user_id}', {'action': 'ack', 'text': '', 'timeout': None}),
            ('GET', '/users', None),
            ('GET', '/keys', None),
            ('POST', '/key', {'scopes': ['admin'], 'user': 'admin@alerta.io'}),
            ('POST', '/blackout', {'environment': 'Production'}),
            ('DELETE', '/customer/x', None),
            ('GET', '/management/properties', None),
        ]:
            response = self.request(method, path, body)
            self.assertEqual(response.status_code, 403, f'{method} {path}: {response.data}')

        self.assertEqual(self.client.get(f'/user/{user_id}', headers=self.admin).status_code, 200)

    def test_scopes_are_configurable(self):
        self.app = create_app({**self.config, 'HMAC_AUTH_SCOPES': ['read:alerts']})
        self.client = self.app.test_client()
        self.assertEqual(self.request('GET', '/alerts').status_code, 200)
        self.assertEqual(self.request('POST', '/alert', self.alert).status_code, 403)

    def test_replayed_request_refused(self):
        headers, content = self.hawk('POST', '/alert', self.alert)
        response = self.client.post('/alert', headers=headers, data=content)
        self.assertEqual(response.status_code, 201, response.data)
        response = self.client.post('/alert', headers=headers, data=content)
        self.assertEqual(response.status_code, 401, response.data)
        self.assertIn('already been processed', response.json['message'])

        self.assertEqual(self.request('POST', '/alert', self.alert).status_code, 201)

    def test_unsigned_request_does_not_use_nonce(self):
        headers, content = self.hawk('POST', '/alert', self.alert)
        tampered = json.dumps({**self.alert, 'resource': 'r2'})
        response = self.client.post('/alert', headers=headers, data=tampered)
        self.assertEqual(response.status_code, 401, response.data)
        response = self.client.post('/alert', headers=headers, data=content)
        self.assertEqual(response.status_code, 201, response.data)


class NonceCacheTestCase(unittest.TestCase):

    def test_seen_once(self):
        cache = NonceCache(ttl=600, max_size=10)
        self.assertFalse(cache.seen('a', 'n1', '1'))
        self.assertTrue(cache.seen('a', 'n1', '1'))
        self.assertFalse(cache.seen('b', 'n1', '1'))
        self.assertFalse(cache.seen('a', 'n1', '2'))

    def test_bounded(self):
        cache = NonceCache(ttl=600, max_size=3)
        for n in range(10):
            cache.seen('a', f'n{n}', '1')
        self.assertEqual(len(cache._expiry), 3)
        self.assertTrue(cache.seen('a', 'n9', '1'))

    def test_expired_entries_dropped(self):
        cache = NonceCache(ttl=-1, max_size=10)
        cache.seen('a', 'n1', '1')
        self.assertFalse(cache.seen('a', 'n1', '1'))
