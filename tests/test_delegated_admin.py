import os
import unittest
from unittest.mock import patch

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class DelegatedAdminTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io', 'root@alerta.io'],
            'PLUGINS': [],
        })
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()

            def key(user, scopes):
                return {'Authorization': 'Key ' + ApiKey(user=user, scopes=scopes, text=user).create().key}

            self.admin = key('admin@alerta.io', [Scope.admin, Scope.read, Scope.write])
            self.user_admin = key('helpdesk@example.com', [Scope.read, Scope.write, Scope.admin_users])
            self.perm_admin = key('perms@example.com', [Scope.read, Scope.write, Scope.admin_perms])
            self.group_admin = key('groups@example.com', [Scope.read, Scope.write, Scope.admin_groups])
            self.management = key('housekeeping@example.com', [Scope.read, Scope.admin_management])

        self.admin_id = self.create_user('admin@alerta.io')
        self.plain_id = self.create_user('plain@example.com', roles=['user'])

    def tearDown(self):
        db.destroy()

    def create_user(self, email, **kwargs):
        response = self.client.post('/user', headers=self.admin, json={'name': email, 'email': email, 'password': 'Passw0rd-1', **kwargs})
        self.assertEqual(response.status_code, 201, response.data)
        return response.json['id']

    def login_scopes(self, username):
        response = self.client.post('/auth/login', json={'username': username, 'password': 'Passw0rd-1'})
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.get('/userinfo', headers={'Authorization': 'Bearer ' + response.json['token']})
        return response.json.get('scope', '').split()

    def test_user_admin_cannot_grant_admin_role(self):
        for change in ({'roles': ['admin']}, {'role': 'admin'}, {'role': 'admin', 'roles': ['user']}):
            response = self.client.put(f'/user/{self.plain_id}', headers=self.user_admin, json=change)
            self.assertEqual(response.status_code, 403, change)
        self.assertNotIn('admin', self.login_scopes('plain@example.com'))

    def test_user_admin_cannot_take_an_admin_address(self):
        for change in ({'email': 'root@alerta.io'}, {'login': 'root@alerta.io'}, {'email': 'ROOT@alerta.io'},
                       {'login': 'root@alerta.io', 'email': 'root@alerta.io'}):
            response = self.client.put(f'/user/{self.plain_id}', headers=self.user_admin, json=change)
            self.assertEqual(response.status_code, 403, change)
        self.assertNotIn('admin', self.login_scopes('plain@example.com'))

    def test_user_admin_cannot_create_a_user_with_an_admin_login(self):
        response = self.client.post('/user', headers=self.user_admin, json={
            'name': 'R', 'login': 'root@alerta.io', 'email': 'r@example.com', 'password': 'Passw0rd-1'})
        self.assertEqual(response.status_code, 403, response.data)

    def test_singular_role_on_create_gives_no_role(self):
        response = self.client.post('/user', headers=self.user_admin, json={
            'name': 'R', 'email': 'r@example.com', 'password': 'Passw0rd-1', 'role': 'admin'})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.json['user']['roles'], [])
        self.assertNotIn('admin', self.login_scopes('r@example.com'))

    def test_user_admin_cannot_change_or_delete_an_admin(self):
        response = self.client.put(f'/user/{self.admin_id}', headers=self.user_admin, json={'password': 'Taken-0ver'})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.put(f'/user/{self.admin_id}', headers=self.user_admin, json={'email': 'mine@example.com'})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.put(f'/user/{self.admin_id}/attributes', headers=self.user_admin, json={'attributes': {'x': 1}})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.delete(f'/user/{self.admin_id}', headers=self.user_admin)
        self.assertEqual(response.status_code, 403, response.data)

        response = self.client.post('/auth/login', json={'username': 'admin@alerta.io', 'password': 'Passw0rd-1'})
        self.assertEqual(response.status_code, 200, response.data)

    def test_user_admin_cannot_change_a_user_whose_group_gives_more(self):
        response = self.client.post('/group', headers=self.admin, json={'name': 'admin', 'text': 'admins'})
        self.assertEqual(response.status_code, 201, response.data)
        response = self.client.put(f"/group/{response.json['id']}/user/{self.plain_id}", headers=self.admin, json={})
        self.assertEqual(response.status_code, 200, response.data)

        response = self.client.put(f'/user/{self.plain_id}', headers=self.user_admin, json={'password': 'Taken-0ver'})
        self.assertEqual(response.status_code, 403, response.data)

    def test_user_admin_manages_users_within_scope(self):
        response = self.client.put(f'/user/{self.plain_id}', headers=self.user_admin, json={
            'name': 'Plain', 'password': 'New-passw0rd', 'roles': ['user'], 'email': 'plain@example.com', 'status': 'active'})
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.put(f'/user/{self.plain_id}/attributes', headers=self.user_admin, json={'attributes': {'x': 1}})
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.delete(f'/user/{self.plain_id}', headers=self.user_admin)
        self.assertEqual(response.status_code, 200, response.data)

    def test_perm_admin_cannot_grant_more_by_update(self):
        response = self.client.post('/perm', headers=self.perm_admin, json={'match': 'ops', 'scopes': ['read']})
        self.assertEqual(response.status_code, 201, response.data)
        perm_id = response.json['id']

        response = self.client.put(f'/perm/{perm_id}', headers=self.perm_admin, json={'scopes': ['admin']})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.put(f'/perm/{perm_id}', headers=self.perm_admin, json={'scopes': {'admin': 1}})
        self.assertEqual(response.status_code, 400, response.data)
        response = self.client.put(f'/perm/{perm_id}', headers=self.perm_admin, json={'match': 'user'})
        self.assertEqual(response.status_code, 409, response.data)
        response = self.client.put(f'/perm/{perm_id}', headers=self.perm_admin, json={'match': 'ops2', 'scopes': ['read', 'write']})
        self.assertEqual(response.status_code, 200, response.data)

        response = self.client.post('/perm', headers=self.admin, json={'match': 'superops', 'scopes': ['admin']})
        self.assertEqual(response.status_code, 201, response.data)
        response = self.client.put(f"/perm/{response.json['id']}", headers=self.perm_admin, json={'match': 'plain'})
        self.assertEqual(response.status_code, 403, response.data)

        self.assertNotIn('admin', self.login_scopes('plain@example.com'))

    def test_group_admin_cannot_confer_more_through_group_names(self):
        response = self.client.post('/group', headers=self.group_admin, json={'name': 'admin', 'text': 'x'})
        self.assertEqual(response.status_code, 403, response.data)

        response = self.client.post('/group', headers=self.group_admin, json={'name': 'ops', 'text': 'x'})
        self.assertEqual(response.status_code, 201, response.data)
        ops_id = response.json['id']
        response = self.client.put(f'/group/{ops_id}', headers=self.group_admin, json={'name': 'admin'})
        self.assertEqual(response.status_code, 403, response.data)

        response = self.client.post('/group', headers=self.admin, json={'name': 'admin', 'text': 'admins'})
        self.assertEqual(response.status_code, 201, response.data)
        admin_group = response.json['id']
        response = self.client.put(f'/group/{admin_group}/user/{self.plain_id}', headers=self.group_admin, json={})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.delete(f'/group/{admin_group}', headers=self.group_admin)
        self.assertEqual(response.status_code, 403, response.data)

        response = self.client.put(f'/group/{ops_id}/user/{self.plain_id}', headers=self.group_admin, json={})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn('admin', self.login_scopes('plain@example.com'))

    def test_group_admin_cannot_use_a_group_name_matching_a_bigger_role(self):
        response = self.client.post('/perm', headers=self.admin, json={'match': 'useradmins', 'scopes': ['admin:users']})
        self.assertEqual(response.status_code, 201, response.data)
        response = self.client.post('/group', headers=self.group_admin, json={'name': 'useradmins', 'text': 'x'})
        self.assertEqual(response.status_code, 403, response.data)

    def test_properties_need_admin_and_hide_secrets(self):
        self.app.config.update({
            'SECRET_KEY': 'secret-key-value',
            'OAUTH2_CLIENT_SECRET': 'client-secret-value',
            'LDAP_BIND_PASSWORD': 'ldap-password-value',
            'HMAC_AUTH_CREDENTIALS': [{'key': 'hmac-id', 'secret': 'hmac-secret-value', 'algorithm': 'sha256'}],
            'CELERY_BROKER_URL': 'redis://:broker-password-value@localhost:6379/0',
            'FWD_DESTINATIONS': [('http://peer.example:8080', {'username': 'fwd', 'password': 'fwd-password-value'}, ['*'])],
            'API_KEY_EXPIRE_DAYS': 365,
            'DEFAULT_ADMIN_ROLE': 'admin',
        })

        response = self.client.get('/management/properties', headers=self.management)
        self.assertEqual(response.status_code, 403, response.data)

        with patch.dict(os.environ, {'SMTP_PASSWORD': 'env-password-value', 'DATABASE_URL': 'postgres://alerta:db-password-value@db/alerta'}):
            response = self.client.get('/management/properties?api-key=query-key-value', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.data)
        text = response.get_data(as_text=True)

        for secret in ('secret-key-value', 'client-secret-value', 'ldap-password-value', 'hmac-secret-value', 'broker-password-value',
                       'fwd-password-value', 'env-password-value', 'db-password-value', 'query-key-value',
                       self.admin['Authorization'].split()[1]):
            self.assertNotIn(secret, text)
        self.assertIn('API_KEY_EXPIRE_DAYS: 365', text)
        self.assertIn('DEFAULT_ADMIN_ROLE: admin', text)
        self.assertIn('http://peer.example:8080', text)
        self.assertIn('postgres://alerta:********@db/alerta', text)
