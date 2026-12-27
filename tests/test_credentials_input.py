import unittest

from alerta.app import create_app, db, plugins
from alerta.models.enums import Scope
from alerta.models.key import ApiKey

NOT_STRINGS = [{'$ne': None}, {'$gt': ''}, ['admin@alerta.io'], 123, True]


class CredentialsInputTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'DASHBOARD_URL': 'https://alerta.example.com',
        })
        self.client = self.app.test_client()
        response = self.client.post('/auth/signup', json={'name': 'Admin', 'email': 'admin@alerta.io', 'password': 'S3cret-admin-pw'})
        self.assertEqual(response.status_code, 200, response.json)
        self.admin_id = self.client.get('/users', headers=self.admin()).json['users'][0]['id']

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def admin(self):
        with self.app.test_request_context('/'):
            key = ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin').create()
        return {'Authorization': f'Key {key.key}'}

    def test_login_refuses_non_string_credentials(self):
        for value in NOT_STRINGS:
            for body in [{'username': value, 'password': 'wrong'}, {'email': value, 'password': 'wrong'},
                         {'username': 'admin@alerta.io', 'password': value}]:
                response = self.client.post('/auth/login', json=body)
                self.assertEqual(response.status_code, 400, (body, response.json))
                self.assertEqual(response.json['message'], "'username' and 'password' must be strings")

    def test_forgot_refuses_non_string_email(self):
        for value in NOT_STRINGS:
            response = self.client.post('/auth/forgot', json={'email': value})
            self.assertEqual(response.status_code, 400, (value, response.json))

    def test_reset_refuses_non_string_password(self):
        for value in NOT_STRINGS:
            response = self.client.post('/auth/reset/some-token', json={'password': value})
            self.assertEqual(response.status_code, 400, (value, response.json))
            self.assertEqual(response.json['message'], "'password' must be a string")

    def test_signup_refuses_non_string_email_or_password(self):
        for value in NOT_STRINGS:
            for body in [{'name': 'M', 'email': value, 'password': 'p4ssw0rd'}, {'name': 'M', 'email': 'm@example.com', 'password': value}]:
                response = self.client.post('/auth/signup', json=body)
                self.assertEqual(response.status_code, 400, (body, response.json))

    def test_user_lookup_ignores_non_strings(self):
        from alerta.models.user import User
        with self.app.test_request_context('/'):
            for value in NOT_STRINGS:
                self.assertIsNone(User.find_by_username(value))
                self.assertIsNone(User.find_by_email(value))

    def test_email_needs_exactly_one_at_sign(self):
        bad = ['a@attacker.com@alerta.io', '"q@alerta.io"@attacker.test', 'no-at-sign', '@alerta.io', 'mallory@', 'a@@alerta.io']
        headers = self.admin()
        for email in bad:
            response = self.client.post('/auth/signup', json={'name': 'M', 'email': email, 'password': 'p4ssw0rd'})
            self.assertEqual(response.status_code, 400, (email, response.json))
            self.assertIn('Value for "email" not valid', response.json['message'])

            response = self.client.post('/user', headers=headers, json={'name': 'M', 'email': email, 'password': 'p4ssw0rd'})
            self.assertEqual(response.status_code, 400, (email, response.json))

            response = self.client.put(f'/user/{self.admin_id}', headers=headers, json={'email': email})
            self.assertEqual(response.status_code, 400, (email, response.json))

        for value in NOT_STRINGS:
            response = self.client.put(f'/user/{self.admin_id}', headers=headers, json={'email': value})
            self.assertEqual(response.status_code, 400, (value, response.json))
            response = self.client.put(f'/user/{self.admin_id}', headers=headers, json={'password': value})
            self.assertEqual(response.status_code, 400, (value, response.json))

    def test_update_me_email_needs_exactly_one_at_sign(self):
        from alerta.models.user import User
        with self.app.test_request_context('/'):
            User.find_by_id(self.admin_id).set_email_verified()
        self.app.config['EMAIL_VERIFICATION'] = True
        token = self.client.post('/auth/login', json={'username': 'admin@alerta.io', 'password': 'S3cret-admin-pw'}).json['token']
        headers = {'Authorization': f'Bearer {token}'}
        for email in ['a@attacker.com@alerta.io', 'no-at-sign']:
            response = self.client.put('/user/me', headers=headers, json={'email': email, 'currentPassword': 'S3cret-admin-pw'})
            self.assertEqual(response.status_code, 400, (email, response.json))

    def test_valid_email_accepted(self):
        response = self.client.post('/auth/signup', json={'name': 'Jo', 'email': 'jo.bloggs+ops@example.co.uk', 'password': 'p4ssw0rd'})
        self.assertEqual(response.status_code, 200, response.json)
