import unittest
from urllib.parse import quote
from uuid import uuid4

from alerta.app import create_app, custom_webhooks, db
from alerta.models.alert import Alert
from alerta.models.enums import Scope
from alerta.models.key import ApiKey
from alerta.models.note import Note
from alerta.utils.ids import valid_id
from alerta.webhooks import WebhookBase

INVALID_IDS = ['../_bulk/alerts', 'a/b', '%', 'zzz|.', '.', '..', '.*', 'x?y', 'x#y', 'a b', 'a\\b', 'abc\n', 'é', 'x' * 129, 123, ['a']]
VALID_IDS = ['my-host:disk_1.2', str(uuid4()), 'x' * 128, '0']


class EchoIdWebhook(WebhookBase):

    def incoming(self, path, query_string, payload):
        return Alert(id=payload['id'], resource='hook', event='Echo', environment='Production', service=['Web'])


class IdValidationTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
        })
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            key = ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin').create()
        self.headers = {'Authorization': f'Key {key.key}'}

        self.resources = {
            '/alert': lambda n: {'resource': f'r{n}', 'event': 'Test', 'environment': 'Production', 'service': ['Web'], 'severity': 'major'},
            '/heartbeat': lambda n: {'origin': f'o{n}'},
            '/blackout': lambda n: {'environment': 'Production', 'resource': f'r{n}'},
            '/key': lambda n: {'scopes': ['read'], 'text': f'k{n}'},
            '/user': lambda n: {'name': 'U', 'email': f'u{n}@alerta.io', 'password': 'Passw0rd-xyz', 'roles': ['user']},
            '/customer': lambda n: {'match': f'm{n}', 'customer': f'C{n}'},
            '/perm': lambda n: {'match': f'role{n}', 'scopes': ['read']},
            '/group': lambda n: {'name': f'g{n}', 'text': 'g'},
        }

    def tearDown(self):
        custom_webhooks.webhooks.clear()
        db.destroy()

    def test_invalid_ids_refused(self):
        listings = [('/alerts', 'alerts'), ('/heartbeats', 'heartbeats'), ('/blackouts', 'blackouts'), ('/keys', 'keys'),
                    ('/users', 'users'), ('/customers', 'customers'), ('/perms', 'permissions'), ('/groups', 'groups')]
        before = {listing: len(self.client.get(listing, headers=self.headers).json[key]) for listing, key in listings}

        n = 0
        for path, body in self.resources.items():
            for id in INVALID_IDS:
                n += 1
                response = self.client.post(path, headers=self.headers, json={**body(n), 'id': id})
                self.assertEqual(response.status_code, 400, f'{path} {id!r}: {response.data}')
                self.assertIn('id must be', response.json['message'])

        after = {listing: len(self.client.get(listing, headers=self.headers).json[key]) for listing, key in listings}
        self.assertEqual(after, before)

    def test_valid_ids_accepted(self):
        n = 0
        for path, body in self.resources.items():
            for id in VALID_IDS:
                n += 1
                response = self.client.post(path, headers=self.headers, json={**body(n), 'id': id})
                self.assertEqual(response.status_code, 201, f'{path} {id!r}: {response.data}')
                self.assertEqual((response.json.get('data') or response.json)['id'], id, path)
                if path in ('/alert', '/heartbeat', '/blackout', '/user', '/customer', '/perm', '/group'):
                    response = self.client.get(f'{path}/{quote(id, safe="")}', headers=self.headers)
                    self.assertEqual(response.status_code, 200, f'{path} {id!r}: {response.data}')

    def test_missing_or_empty_id_is_generated(self):
        for path, body in self.resources.items():
            for n, id in enumerate([None, '']):
                response = self.client.post(path, headers=self.headers, json={**body(n), 'id': id})
                self.assertEqual(response.status_code, 201, f'{path} {id!r}: {response.data}')

    def test_webhook_alert_id_validated(self):
        custom_webhooks.webhooks['echo'] = EchoIdWebhook()
        for id in ['../_bulk/alerts', '%', 'zzz|.', '.', '..']:
            response = self.client.post('/webhooks/echo', headers=self.headers, json={'id': id})
            self.assertEqual(response.status_code, 400, f'{id!r}: {response.data}')
        self.assertEqual(self.client.get('/alerts', headers=self.headers).json['alerts'], [])

        response = self.client.post('/webhooks/echo', headers=self.headers, json={'id': 'my-host:disk_1.2'})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.json['id'], 'my-host:disk_1.2')

    def test_note_parse(self):
        with self.assertRaises(ValueError):
            Note.parse({'id': '../x', 'related': {}})
        self.assertEqual(Note.parse({'id': 'n:1', 'related': {}}).id, 'n:1')

    def test_valid_id(self):
        for id in INVALID_IDS:
            with self.assertRaises(ValueError, msg=repr(id)):
                valid_id(id)
        for id in VALID_IDS:
            self.assertEqual(valid_id(id), id)
        self.assertIsNone(valid_id(None))
        self.assertIsNone(valid_id(''))
