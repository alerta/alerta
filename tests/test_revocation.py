import base64
import unittest

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


def basic(username, password):
    return {'Authorization': 'Basic ' + base64.b64encode(f'{username}:{password}'.encode()).decode()}


class RevocationTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROXY': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
        })
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            self.admin = {'Authorization': 'Key ' + ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin').create().key}
            self.service = {'Authorization': 'Key ' + ApiKey(user='housekeeping', scopes=[Scope.read], text='no user record').create().key}

        response = self.client.post('/user', headers=self.admin, json={
            'name': 'Bob', 'login': 'bob', 'email': 'bob@example.com', 'password': 'Bob-passw0rd', 'roles': ['user']})
        self.assertEqual(response.status_code, 201, response.data)
        self.bob_id = response.json['id']

        response = self.client.post('/auth/login', json={'username': 'bob', 'password': 'Bob-passw0rd'})
        self.assertEqual(response.status_code, 200, response.data)
        self.bob_token = {'Authorization': 'Bearer ' + response.json['token']}

        self.bob_keys = []
        for user in ('bob', 'bob@example.com'):
            response = self.client.post('/key', headers=self.admin, json={'user': user, 'scopes': ['read', 'write'], 'text': user})
            self.assertEqual(response.status_code, 201, response.data)
            self.bob_keys.append({'Authorization': 'Key ' + response.json['key']})
        self.bob_basic = basic('bob@example.com', 'Bob-passw0rd')
        self.bob_proxy = {'X-Proxy-User': 'bob', 'X-Proxy-Roles': 'user'}

    def tearDown(self):
        db.destroy()

    def bob_credentials(self):
        return [self.bob_token, self.bob_basic, self.bob_proxy] + self.bob_keys

    def test_credentials_work_while_active(self):
        for headers in self.bob_credentials() + [self.service]:
            response = self.client.get('/alerts', headers=headers)
            self.assertEqual(response.status_code, 200, (headers, response.data))

    def test_disabled_user_is_refused(self):
        response = self.client.put(f'/user/{self.bob_id}', headers=self.admin, json={'status': 'inactive'})
        self.assertEqual(response.status_code, 200, response.data)

        for headers in self.bob_credentials():
            response = self.client.get('/alerts', headers=headers)
            self.assertEqual(response.status_code, 403, (headers, response.data))
        response = self.client.post('/key', headers=self.bob_keys[0], json={'scopes': ['read']})
        self.assertEqual(response.status_code, 403, response.data)

        response = self.client.put(f'/user/{self.bob_id}', headers=self.admin, json={'status': 'active'})
        self.assertEqual(response.status_code, 200, response.data)
        for headers in self.bob_credentials():
            response = self.client.get('/alerts', headers=headers)
            self.assertEqual(response.status_code, 200, (headers, response.data))

    def test_deleted_user_is_refused_and_keys_are_deleted(self):
        response = self.client.delete(f'/user/{self.bob_id}', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)

        for headers in [self.bob_token] + self.bob_keys:
            response = self.client.get('/alerts', headers=headers)
            self.assertEqual(response.status_code, 401, (headers, response.data))
        response = self.client.post('/key', headers=self.bob_keys[0], json={'scopes': ['read']})
        self.assertEqual(response.status_code, 401, response.data)

        response = self.client.get('/keys', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        users = [key['user'] for key in response.json['keys']]
        self.assertNotIn('bob', users)
        self.assertNotIn('bob@example.com', users)
        self.assertIn('admin@alerta.io', users)
        self.assertIn('housekeeping', users)

    def test_key_without_user_record_still_works(self):
        response = self.client.get('/alerts', headers=self.service)
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.delete(f'/user/{self.bob_id}', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.get('/alerts', headers=self.service)
        self.assertEqual(response.status_code, 200, response.data)
