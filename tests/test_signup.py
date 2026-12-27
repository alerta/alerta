import json
import logging
import unittest
from unittest.mock import patch

import jwt

from alerta.app import create_app, db


class SignupTestCase(unittest.TestCase):

    def setUp(self):
        self.config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'SECRET_KEY': 'test-signup',
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@example.com', 'boss@example.com'],
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.admin_headers = self.signup('Admin', 'admin@example.com')[1]
        for match, customer in [('example.com', 'Example Corp'), ('ops-team', 'Partner Inc')]:
            response = self.client.post('/customer', json={'match': match, 'customer': customer}, headers=self.admin_headers)
            self.assertEqual(response.status_code, 201, response.data)

    def tearDown(self):
        db.destroy()

    def signup(self, name, email, client=None, **extra):
        response = (client or self.client).post('/auth/signup', json={'name': name, 'email': email, 'password': 'p4ssw0rd', **extra})
        data = json.loads(response.data.decode('utf-8'))
        if response.status_code != 200:
            return response.status_code, data
        claims = jwt.decode(data['token'], options={'verify_signature': False})
        return claims, {'Authorization': 'Bearer ' + data['token']}

    def test_login_field_does_not_choose_the_customer(self):
        for login in ('example.com', 'ops-team'):
            status, data = self.signup('Mallory', f'mallory-{login}@attacker.test', login=login)
            self.assertEqual(status, 403, data)
            self.assertIn('No customer lookup configured', data['message'])

    def test_login_field_does_not_give_admin(self):
        status, data = self.signup('Mallory', 'mallory@example.com', login='boss@example.com')
        self.assertIsInstance(status, dict, data)
        claims = status
        self.assertEqual(claims['preferred_username'], 'mallory@example.com')
        self.assertNotIn('admin', claims['scope'].split())
        self.assertEqual(claims['customers'], ['Example Corp'])

    def test_login_field_does_not_pass_allowed_domains(self):
        app = create_app({**self.config, 'ALLOWED_EMAIL_DOMAINS': ['example.com']})
        status, data = self.signup('Mallory', 'mallory@attacker.test', client=app.test_client(), login='example.com\\mallory')
        self.assertEqual(status, 403, data)
        self.assertEqual(data['message'], 'unauthorized domain')

    def test_domain_is_after_the_last_at_sign(self):
        app = create_app({**self.config, 'ALLOWED_EMAIL_DOMAINS': ['example.com']})
        status, data = self.signup('Mallory', '"q@example.com@b"@attacker.test', client=app.test_client())
        self.assertEqual(status, 400, data)
        self.assertIn('Value for "email" not valid', data['message'])

    def test_backslash_in_email_is_not_a_domain(self):
        app = create_app({**self.config, 'ALLOWED_EMAIL_DOMAINS': ['example.com']})
        status, data = self.signup('Mallory', 'example.com\\mallory@attacker.test', client=app.test_client())
        self.assertEqual(status, 403, data)
        self.assertEqual(data['message'], 'unauthorized domain')

        status, data = self.signup('Mallory', 'example.com\\mallory@attacker.test')
        self.assertEqual(status, 403, data)
        self.assertIn('No customer lookup configured', data['message'])

    def test_domain_from_domain_login(self):
        from alerta.models.user import User

        with self.app.app_context():
            user = User(name='Jane', login='EXAMPLE\\jane', password='', email='jane@corp.test', roles=[], text='')
            self.assertEqual(user.domain, 'EXAMPLE')
            user = User(name='Jane', login='jane@corp.test', password='', email='jane@corp.test', roles=[], text='')
            self.assertEqual(user.domain, 'corp.test')

    def test_only_documented_fields_are_used(self):
        claims, _ = self.signup('Josephine', 'josephine@example.com', text='ops', id='chosen-id',
                                status='inactive', attributes={'prefs': {'x': 1}}, roles=['admin'], email_verified=True)
        self.assertEqual(claims['preferred_username'], 'josephine@example.com')
        self.assertFalse(claims['email_verified'])
        self.assertNotIn('admin', claims['scope'].split())
        response = self.client.get('/users?email=josephine@example.com', headers=self.admin_headers)
        user = json.loads(response.data.decode('utf-8'))['users'][0]
        self.assertNotEqual(user['id'], 'chosen-id')
        self.assertEqual((user['status'], user['text'], user['attributes']), ('active', 'ops', {'prefs': {'x': 1}}))


class SignupWarningTestCase(unittest.TestCase):

    def tearDown(self):
        db.destroy()

    def warnings(self, **config):
        with patch.object(logging.getLogger('alerta.app'), 'warning') as warning:
            create_app({'TESTING': True, 'AUTH_REQUIRED': True, **config})
        return [call.args[0] for call in warning.call_args_list if 'Anyone can sign up' in call.args[0]]

    def test_warning_when_signup_open_to_all(self):
        self.assertEqual(len(self.warnings()), 1)

    def test_no_warning_when_signup_restricted(self):
        for config in [{'AUTH_REQUIRED': False}, {'SIGNUP_ENABLED': False}, {'ALLOWED_EMAIL_DOMAINS': ['example.com']},
                       {'EMAIL_VERIFICATION': True}, {'AUTH_PROVIDER': 'github'}]:
            self.assertEqual(self.warnings(**config), [], config)
