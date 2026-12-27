import unittest
from datetime import datetime, timedelta

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class ApiKeyMatchingTestCase(unittest.TestCase):

    def setUp(self):
        self.config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io'],
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            self.admin_key = ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write]).create()
            self.alice_key = ApiKey(user='alice@foo.com', scopes=[Scope.read, Scope.write]).create()
            self.bob_key = ApiKey(user='bob@foo.com', scopes=[Scope.read, Scope.write]).create()

        self.admin = {'Authorization': f'Key {self.admin_key.key}'}
        self.alice = {'Authorization': f'Key {self.alice_key.key}'}
        self.bob = {'Authorization': f'Key {self.bob_key.key}'}

    def tearDown(self):
        db.destroy()

    def bob_record(self):
        response = self.client.get(f'/key/{self.bob_key.id}', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        return response.json['key']

    def test_key_id_is_not_a_credential(self):
        for header in ({'Authorization': f'Key {self.admin_key.id}'}, {'X-API-Key': self.admin_key.id}):
            self.assertEqual(self.client.get('/alerts', headers=header).status_code, 401)
        self.assertEqual(self.client.get(f'/alerts?api-key={self.admin_key.id}').status_code, 401)
        self.assertEqual(self.client.get('/alerts', headers=self.admin).status_code, 200)

    def test_user_cannot_choose_key_value(self):
        response = self.client.post('/key', headers=self.alice, json={'scopes': ['read'], 'key': self.bob_key.id})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.post('/key', headers=self.alice, json={'scopes': ['read'], 'key': ''})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotEqual(response.json['key'], '')

    def test_key_admin_can_choose_key_value(self):
        response = self.client.post('/key', headers=self.admin, json={'scopes': ['read'], 'key': 'chosen-by-admin-key'})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.json['key'], 'chosen-by-admin-key')
        self.assertEqual(self.client.get('/alerts', headers={'Authorization': 'Key chosen-by-admin-key'}).status_code, 200)

    def test_update_changes_only_the_looked_up_key(self):
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            colliding = ApiKey(user='alice@foo.com', scopes=[Scope.read], key=self.bob_key.id).create()

        past = (datetime.utcnow() - timedelta(days=1)).isoformat() + 'Z'
        response = self.client.put(f'/key/{colliding.id}', headers=self.alice, json={'expireTime': past, 'text': 'touched by alice'})
        self.assertEqual(response.status_code, 200, response.data)

        bob = self.bob_record()
        self.assertEqual(bob['status'], 'active')
        self.assertNotEqual(bob['text'], 'touched by alice')
        self.assertEqual(self.client.get('/alerts', headers=self.bob).status_code, 200)

    def test_delete_removes_only_the_looked_up_key(self):
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            colliding = ApiKey(user='alice@foo.com', scopes=[Scope.read], key=self.bob_key.id).create()

        response = self.client.delete(f'/key/{colliding.id}', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        self.bob_record()
        self.assertEqual(self.client.get('/alerts', headers=self.bob).status_code, 200)

    def test_last_used_counts_only_the_used_key(self):
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            colliding = ApiKey(user='alice@foo.com', scopes=[Scope.read], key=self.bob_key.id).create()

        self.assertEqual(self.client.get('/alerts', headers={'Authorization': f'Key {colliding.key}'}).status_code, 200)
        self.assertEqual(self.bob_record()['count'], 0)

    def test_user_cannot_update_other_users_key(self):
        response = self.client.put(f'/key/{self.bob_key.id}', headers=self.alice, json={'text': 'touched by alice'})
        self.assertEqual(response.status_code, 404, response.data)
        response = self.client.put(f'/key/{self.bob_key.key}', headers=self.alice, json={'text': 'touched by alice'})
        self.assertEqual(response.status_code, 404, response.data)
        self.assertNotEqual(self.bob_record()['text'], 'touched by alice')

    def test_lookup_by_id_or_key_still_works(self):
        for ref in (self.alice_key.id, self.alice_key.key):
            response = self.client.get(f'/key/{ref}', headers=self.alice)
            self.assertEqual(response.status_code, 200, response.data)
            response = self.client.put(f'/key/{ref}', headers=self.alice, json={'text': f'via {ref}'})
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.json['key']['text'], f'via {ref}')
        response = self.client.delete(f'/key/{self.alice_key.key}', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get('/alerts', headers=self.alice).status_code, 401)

    def test_anonymous_readonly_cannot_read_key_by_id(self):
        self.app = create_app({**self.config, 'ALLOW_READONLY': True})
        self.client = self.app.test_client()
        response = self.client.get(f'/key/{self.admin_key.id}')
        self.assertEqual(response.status_code, 404, response.data)
        self.assertNotIn(self.admin_key.key, response.get_data(as_text=True))

    def test_legacy_mongodb_key_without_key_field(self):
        if not self.app.config['DATABASE_URL'].startswith('mongodb'):
            self.skipTest('MongoDB only')
        with self.app.app_context():
            db.get_db().keys.insert_one({
                '_id': 'legacy-secret', 'user': 'alice@foo.com', 'scopes': ['read'], 'text': 'legacy',
                'expireTime': datetime.utcnow() + timedelta(days=1), 'count': 0, 'lastUsedTime': None
            })
        self.assertEqual(self.client.get('/alerts', headers={'Authorization': 'Key legacy-secret'}).status_code, 200)
        response = self.client.get('/key/legacy-secret', headers=self.admin)
        self.assertEqual(response.json['key']['count'], 1)
