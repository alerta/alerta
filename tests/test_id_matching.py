import unittest
from contextlib import ExitStack, contextmanager
from unittest.mock import patch
from urllib.parse import quote

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey

# IDs that match every record as a LIKE prefix (Postgres) or as a regex (MongoDB).
# 'zzz|.' sorts after UUIDs, so MongoDB's update_one and delete_one reach another record first;
# '.*......' has the length of a short ID, which MongoDB's notes lookup matched as a regex.
WILDCARD_IDS = ['zzz|.', '%', '.*......', '.*']


def path(id):
    return quote(id, safe='')


@contextmanager
def unvalidated_ids():
    # new IDs are validated, but records created before that may still carry any ID
    with ExitStack() as stack:
        for model in ('alert', 'heartbeat', 'user'):
            stack.enter_context(patch(f'alerta.models.{model}.valid_id', side_effect=lambda id: id))
        yield


class IdMatchingTestCase(unittest.TestCase):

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

        response = self.client.post('/alert', headers=self.headers['bob'], json=self.alert('bob-db', text='bob original'))
        self.assertEqual(response.status_code, 201, response.data)
        self.bob_alert = response.json['id']
        response = self.client.post('/heartbeat', headers=self.headers['bob'], json={'origin': 'bob-hb'})
        self.assertEqual(response.status_code, 201, response.data)
        response = self.client.put(f'/alert/{self.bob_alert}/note', headers=self.headers['bob'], json={'text': 'bob note'})
        self.assertEqual(response.status_code, 201, response.data)

    def tearDown(self):
        db.destroy()

    @staticmethod
    def alert(resource, **kwargs):
        return {'resource': resource, 'event': 'Test', 'environment': 'Production', 'service': ['Web'], 'severity': 'major', **kwargs}

    def bob(self):
        response = self.client.get('/alert/' + self.bob_alert, headers=self.headers['admin'])
        self.assertEqual(response.status_code, 200, response.data)
        return response.json['alert']

    def alice_alert(self, id):
        with unvalidated_ids():
            response = self.client.post('/alert', headers=self.headers['alice'], json=self.alert(f'alice-{id}', id=id))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.json['id'], id)

    def test_status_and_tags_change_only_the_named_alert(self):
        for id in WILDCARD_IDS:
            self.alice_alert(id)
            response = self.client.put(f'/alert/{path(id)}/status', headers=self.headers['alice'], json={'status': 'closed', 'text': 'x'})
            self.assertEqual(response.status_code, 200, response.data)
            response = self.client.put(f'/alert/{path(id)}/tag', headers=self.headers['alice'], json={'tags': ['alice']})
            self.assertEqual(response.status_code, 200, response.data)
            response = self.client.put(f'/alert/{path(id)}/attributes', headers=self.headers['alice'], json={'attributes': {'by': 'alice'}})
            self.assertEqual(response.status_code, 200, response.data)

        bob = self.bob()
        self.assertEqual(bob['status'], 'open')
        self.assertEqual(bob['tags'], [])
        self.assertNotIn('by', bob['attributes'])
        self.assertEqual(bob['text'], 'bob original')

    def test_duplicate_updates_only_the_named_alert(self):
        for id in WILDCARD_IDS:
            self.alice_alert(id)
            response = self.client.post('/alert', headers=self.headers['alice'], json=self.alert(f'alice-{id}', text='duplicate', value='1'))
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.json['id'], id)

        self.assertEqual(self.bob()['text'], 'bob original')

    def test_delete_removes_only_the_named_alert(self):
        for id in WILDCARD_IDS:
            self.alice_alert(id)
            response = self.client.delete(f'/alert/{path(id)}', headers=self.headers['alice'])
            self.assertEqual(response.status_code, 200, response.data)
            response = self.client.get(f'/alert/{path(id)}', headers=self.headers['admin'])
            self.assertEqual(response.status_code, 404, response.data)

        self.bob()

    def test_delete_removes_only_the_named_heartbeat(self):
        for id in WILDCARD_IDS:
            with unvalidated_ids():
                response = self.client.post('/heartbeat', headers=self.headers['alice'], json={'id': id, 'origin': f'alice-{id}'})
            self.assertEqual(response.status_code, 201, response.data)
            response = self.client.delete(f'/heartbeat/{path(id)}', headers=self.headers['alice'])
            self.assertEqual(response.status_code, 200, response.data)

        heartbeats = self.client.get('/heartbeats', headers=self.headers['bob']).json['heartbeats']
        self.assertEqual([hb['origin'] for hb in heartbeats], ['bob-hb'])

    def test_notes_are_only_those_of_the_named_alert(self):
        for id in WILDCARD_IDS:
            self.alice_alert(id)
            response = self.client.get(f'/alert/{path(id)}/notes', headers=self.headers['alice'])
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.json['notes'], [])

    def test_user_update_changes_only_that_user(self):
        response = self.client.post('/auth/signup', json={'name': 'Admin', 'email': 'admin@alerta.io', 'password': 'Adm1n-pw-xyz'})
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.post('/customer', headers=self.headers['admin'], json={'match': 'alpha.example', 'customer': 'AlphaCo'})
        self.assertEqual(response.status_code, 201, response.data)

        for n, id in enumerate(WILDCARD_IDS):
            email = f'mallory{n}@alpha.example'
            with unvalidated_ids():
                response = self.client.post('/user', headers=self.headers['admin'], json={
                    'id': id, 'name': 'Mallory', 'email': email, 'password': 'M4llory-pw-1', 'roles': ['user']
                })
            self.assertEqual(response.status_code, 201, response.data)
            token = self.client.post('/auth/login', json={'username': email, 'password': 'M4llory-pw-1'}).json['token']
            headers = {'Authorization': f'Bearer {token}'}
            response = self.client.put('/user/me', headers=headers, json={'name': 'Changed', 'password': 'N3w-pw-12345', 'currentPassword': 'M4llory-pw-1'})
            self.assertEqual(response.status_code, 200, response.data)
            response = self.client.put('/user/me/attributes', headers=headers, json={'attributes': {'prefs': {'x': 1}}})
            self.assertEqual(response.status_code, 200, response.data)

        response = self.client.post('/auth/login', json={'username': 'admin@alerta.io', 'password': 'Adm1n-pw-xyz'})
        self.assertEqual(response.status_code, 200, response.data)
        admin = [u for u in self.client.get('/users', headers=self.headers['admin']).json['users'] if u['email'] == 'admin@alerta.io'][0]
        self.assertEqual(admin['name'], 'Admin')
        self.assertNotIn('prefs', admin['attributes'])
