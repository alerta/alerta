import unittest
from datetime import datetime, timedelta

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey
from alerta.utils.format import DateTime


class ApiKeyOwnerTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io'],
        })
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            self.admin_key = ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write]).create()
            self.user_key = ApiKey(user='user@foo.com', scopes=[Scope.read, Scope.write]).create()

        self.admin = {'Authorization': f'Key {self.admin_key.key}'}
        self.user = {'Authorization': f'Key {self.user_key.key}'}

    def tearDown(self):
        db.destroy()

    def test_user_cannot_reassign_own_key(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={'user': 'admin@alerta.io'}, headers=self.user)
        self.assertEqual(response.status_code, 403)

        keys = self.client.get('/keys', headers=self.user).json['keys']
        self.assertEqual({k['user'] for k in keys}, {'user@foo.com'})
        self.assertNotIn(self.admin_key.key, [k['key'] for k in keys])

    def test_user_can_edit_own_key(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={
            'user': 'user@foo.com',
            'scopes': ['read'],
            'text': 'renamed',
            'expireTime': '2030-01-01T23:59:59.999Z',
            'customer': None,
        }, headers=self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['key']['user'], 'user@foo.com')
        self.assertEqual(response.json['key']['text'], 'renamed')
        self.assertEqual(response.json['key']['scopes'], ['read'])

    def test_null_user_means_no_change(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={'user': None, 'text': 'x'}, headers=self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['key']['user'], 'user@foo.com')

    def test_other_fields_are_ignored(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={'key': 'chosen-secret', 'count': 99, 'text': 'x'}, headers=self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['key']['key'], self.user_key.key)
        self.assertEqual(self.client.get('/keys', headers={'Authorization': 'Key chosen-secret'}).status_code, 401)

    def test_admin_can_reassign_key(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={'user': 'other@foo.com'}, headers=self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['key']['user'], 'other@foo.com')

    def expire_time(self, key_id):
        keys = self.client.get('/keys', headers=self.admin).json['keys']
        return next(k['expireTime'] for k in keys if k['id'] == key_id)

    def test_update_keeps_expiry(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={'expireTime': '2027-01-01T00:00:00.000Z'}, headers=self.admin)
        self.assertEqual(response.status_code, 200)

        for update in ({'text': 'x'}, {'text': 'y', 'expireTime': None, 'scopes': None}):
            response = self.client.put(f'/key/{self.user_key.id}', json=update, headers=self.user)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.expire_time(self.user_key.id), '2027-01-01T00:00:00.000Z')
        self.assertEqual(response.json['key']['text'], 'y')

    def test_user_expiry_is_capped(self):
        limit = datetime.utcnow() + timedelta(days=365, minutes=1)

        response = self.client.post('/key', json={'scopes': ['read'], 'expireTime': '2099-01-01T00:00:00.000Z'}, headers=self.user)
        self.assertEqual(response.status_code, 201)
        self.assertLess(DateTime.parse(response.json['data']['expireTime']), limit)

        response = self.client.put(f'/key/{self.user_key.id}', json={'expireTime': '2099-01-01T00:00:00.000Z'}, headers=self.user)
        self.assertEqual(response.status_code, 200)
        self.assertLess(DateTime.parse(response.json['key']['expireTime']), limit)

        response = self.client.put(f'/key/{self.user_key.id}', json={'expireTime': '2099-01-01T00:00:00.000Z'}, headers=self.admin)
        self.assertEqual(response.json['key']['expireTime'], '2099-01-01T00:00:00.000Z')

    def test_invalid_expiry(self):
        response = self.client.put(f'/key/{self.user_key.id}', json={'expireTime': 'tomorrow'}, headers=self.user)
        self.assertEqual(response.status_code, 400)

    def test_update_keeps_customer(self):
        response = self.client.post('/key', json={'user': 'user@foo.com', 'scopes': ['read'], 'customer': 'Foo Corp'}, headers=self.admin)
        self.assertEqual(response.status_code, 201)
        key_id = response.json['data']['id']

        response = self.client.put(f'/key/{key_id}', json={'text': 'x'}, headers=self.admin)
        self.assertEqual(response.json['key']['customer'], 'Foo Corp')

        response = self.client.put(f'/key/{key_id}', json={'customer': None}, headers=self.admin)
        self.assertIsNone(response.json['key']['customer'])
