import base64
import json
import unittest

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class ReadOnlyTestCase(unittest.TestCase):

    def setUp(self):

        test_config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROVIDER': 'basic',
            'ALLOW_READONLY': True,
            'READONLY_SCOPES': ['read'],
            'ADMIN_USERS': ['admin@alerta.io'],
            'ALLOWED_EMAIL_DOMAINS': ['alerta.io'],
        }
        self.app = create_app(test_config)
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            self.admin_key = ApiKey(
                user='admin@alerta.io',
                scopes=[Scope.admin, Scope.read, Scope.write],
                text='admin-key'
            ).create()

        self.admin_headers = {
            'Authorization': f'Key {self.admin_key.key}',
            'Content-type': 'application/json'
        }
        self.anon_headers = {
            'Content-type': 'application/json'
        }

        response = self.client.post('/user', data=json.dumps({
            'name': 'Admin',
            'email': 'admin@alerta.io',
            'password': 'original-password',
            'roles': ['admin'],
        }), headers=self.admin_headers)
        self.assertEqual(response.status_code, 201, response.data)
        self.admin_user_id = response.json['id']

        response = self.client.post('/perm', data=json.dumps({
            'match': 'viewer',
            'scopes': ['read'],
        }), headers=self.admin_headers)
        self.assertEqual(response.status_code, 201, response.data)
        self.perm_id = response.json['id']

        response = self.client.post('/key', data=json.dumps({
            'user': 'admin@alerta.io',
            'scopes': ['read'],
            'text': 'victim-key',
        }), headers=self.admin_headers)
        self.assertEqual(response.status_code, 201, response.data)
        self.victim_key = response.json['key']

    def tearDown(self):
        db.destroy()

    def basic_auth(self, username, password):
        creds = base64.b64encode(f'{username}:{password}'.encode()).decode()
        return {'Authorization': f'Basic {creds}'}

    def test_anonymous_read_allowed(self):
        response = self.client.get('/alerts', headers=self.anon_headers)
        self.assertEqual(response.status_code, 200, response.data)

    def test_anonymous_write_denied(self):
        response = self.client.post('/alert', data=json.dumps({
            'resource': 'host1',
            'event': 'node_down',
            'environment': 'Production',
            'service': ['Web'],
        }), headers=self.anon_headers)
        self.assertEqual(response.status_code, 401, response.data)

    def test_anonymous_list_users_denied(self):
        response = self.client.get('/users', headers=self.anon_headers)
        self.assertEqual(response.status_code, 401, response.data)

    def test_anonymous_password_reset_denied(self):
        response = self.client.put(f'/user/{self.admin_user_id}', data=json.dumps({
            'password': 'attacker-password',
        }), headers=self.anon_headers)
        self.assertEqual(response.status_code, 401, response.data)

        response = self.client.get('/alerts', headers=self.basic_auth('admin@alerta.io', 'attacker-password'))
        self.assertEqual(response.status_code, 401, response.data)
        response = self.client.get('/alerts', headers=self.basic_auth('admin@alerta.io', 'original-password'))
        self.assertEqual(response.status_code, 200, response.data)

    def test_anonymous_delete_key_denied(self):
        response = self.client.delete(f'/key/{self.victim_key}', headers=self.anon_headers)
        self.assertEqual(response.status_code, 401, response.data)

        response = self.client.get(f'/key/{self.victim_key}', headers=self.admin_headers)
        self.assertEqual(response.status_code, 200, response.data)

    def test_anonymous_update_perm_denied(self):
        response = self.client.put(f'/perm/{self.perm_id}', data=json.dumps({
            'scopes': ['admin'],
        }), headers=self.anon_headers)
        self.assertEqual(response.status_code, 401, response.data)

        response = self.client.get(f'/perm/{self.perm_id}', headers=self.admin_headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json['permission']['scopes'], ['read'])

    def test_authenticated_admin_still_allowed(self):
        response = self.client.delete(f'/key/{self.victim_key}', headers=self.admin_headers)
        self.assertEqual(response.status_code, 200, response.data)
