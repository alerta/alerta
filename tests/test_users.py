import base64
import json
import unittest
from unittest.mock import patch

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class UsersTestCase(unittest.TestCase):

    def setUp(self):

        test_config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'ALLOWED_EMAIL_DOMAINS': ['alerta.io', 'doe.com']
        }
        self.app = create_app(test_config)
        self.client = self.app.test_client()

        self.alert = {
            'event': 'Foo',
            'resource': 'Bar',
            'environment': 'Production',
            'service': ['Quux']
        }

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            self.api_key = ApiKey(
                user='admin@alerta.io',
                scopes=[Scope.admin, Scope.read, Scope.write],
                text='demo-key'
            )
            self.api_key.create()

        self.headers = {
            'Authorization': f'Key {self.api_key.key}',
            'Content-type': 'application/json'
        }

    def tearDown(self):
        db.destroy()

    def test_user(self):

        payload = {
            'name': 'John Doe',
            'email': 'john@doe.com',
            'password': 'p8ssw0rd',
            'roles': ['operator'],
            'text': 'devops user'
        }

        # create user
        response = self.client.post('/user', data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 201, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['name'], 'John Doe')
        self.assertEqual(data['user']['email'], 'john@doe.com')
        self.assertEqual(data['user']['roles'], ['operator'])
        self.assertEqual(data['user']['email_verified'], False)

        user_id = data['id']

        payload = {
            'role': 'devops'
        }

        # modify user (assign different role)
        response = self.client.put('/user/' + user_id, data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))

        # get user
        response = self.client.get('/user/' + user_id, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['name'], 'John Doe')
        self.assertEqual(data['user']['email'], 'john@doe.com')
        self.assertEqual(data['user']['roles'], ['devops'])
        self.assertEqual(data['user']['email_verified'], False)

        payload = {
            'roles': ['devops', 'operator', 'user']
        }

        # modify user (assign multiple roles)
        response = self.client.put('/user/' + user_id, data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))

        # get user
        response = self.client.get('/user/' + user_id, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['name'], 'John Doe')
        self.assertEqual(data['user']['email'], 'john@doe.com')
        self.assertEqual(data['user']['roles'], ['devops', 'operator', 'user'])
        self.assertEqual(data['user']['email_verified'], False)

    def test_user_attributes(self):

        payload = {
            'name': 'John Doe',
            'email': 'john@doe.com',
            'password': 'p8ssw0rd',
            'roles': ['operator'],
            'text': 'devops user'
        }

        # create user
        response = self.client.post('/user', data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['name'], 'John Doe')
        self.assertEqual(data['user']['login'], 'john@doe.com')
        self.assertEqual(data['user']['roles'], ['operator'])
        self.assertEqual(data['user']['email'], 'john@doe.com')
        self.assertEqual(data['user']['email_verified'], False)

        payload = {
            'email': 'john@doe.com',
            'password': 'p8ssw0rd'
        }

        # login using new user
        response = self.client.post('/auth/login', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertIn('token', data)

        token = data['token']

        headers = {
            'Authorization': 'Bearer ' + token,
            'Content-type': 'application/json'
        }

        payload = {
            'attributes': {
                'prefs': {
                    'isDark': True
                }
            }
        }
        # set user attribute
        response = self.client.put('/user/me/attributes', data=json.dumps(payload), headers=headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))

        # get user attribute
        response = self.client.get('/user/me/attributes', data=json.dumps(payload), headers=headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['attributes']['prefs'], {'isDark': True})

        payload = {
            'attributes': {
                'prefs': {
                    'isMute': False,
                    'refreshInterval': 5000
                }
            }
        }
        # set user attribute
        response = self.client.put('/user/me/attributes', data=json.dumps(payload), headers=headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))

        # get user attribute
        response = self.client.get('/user/me/attributes', data=json.dumps(payload), headers=headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['attributes']['prefs'], {'isDark': True, 'isMute': False, 'refreshInterval': 5000})

        payload = {
            'attributes': {
                'prefs': {
                    'isMute': None
                }
            }
        }
        # unset user attribute
        response = self.client.put('/user/me/attributes', data=json.dumps(payload), headers=headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))

        # get user attribute
        response = self.client.get('/user/me/attributes', data=json.dumps(payload), headers=headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['attributes']['prefs'], {'isDark': True, 'isMute': None, 'refreshInterval': 5000})

    def test_user_self_update_access_control(self):

        # create a regular user
        payload = {
            'name': 'Jane Doe',
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd',
            'roles': ['user'],
            'text': 'regular user'
        }
        response = self.client.post('/user', data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 201)
        data = json.loads(response.data.decode('utf-8'))
        user_id = data['id']

        # verify user is active
        response = self.client.get('/user/' + user_id, headers=self.headers)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['status'], 'active')

        # login as the regular user
        response = self.client.post('/auth/login', data=json.dumps({
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd'
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        token = json.loads(response.data.decode('utf-8'))['token']

        user_headers = {
            'Authorization': 'Bearer ' + token,
            'Content-type': 'application/json'
        }

        # allowed: update own name
        response = self.client.put('/user/me', data=json.dumps({
            'name': 'Jane Smith'
        }), headers=user_headers)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['name'], 'Jane Smith')

        # blocked: cannot change own roles
        response = self.client.put('/user/me', data=json.dumps({
            'roles': ['admin']
        }), headers=user_headers)
        self.assertEqual(response.status_code, 400)

        # blocked: cannot change own email_verified
        response = self.client.put('/user/me', data=json.dumps({
            'email_verified': True
        }), headers=user_headers)
        self.assertEqual(response.status_code, 400)

        # blocked: cannot change own status (e.g. reactivate after being disabled)
        response = self.client.put('/user/me', data=json.dumps({
            'status': 'active'
        }), headers=user_headers)
        self.assertEqual(response.status_code, 400)

        # blocked: cannot change own login
        response = self.client.put('/user/me', data=json.dumps({
            'login': 'admin@alerta.io'
        }), headers=user_headers)
        self.assertEqual(response.status_code, 400)

        # verify no restricted fields were changed
        response = self.client.get('/user/' + user_id, headers=self.headers)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['name'], 'Jane Smith')  # allowed change stuck
        self.assertEqual(data['user']['roles'], ['user'])  # not escalated
        self.assertEqual(data['user']['status'], 'active')  # unchanged
        self.assertEqual(data['user']['email_verified'], False)  # unchanged

    def test_user_cannot_claim_admin_email(self):

        payload = {
            'name': 'Jane Doe',
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd',
            'roles': ['user']
        }
        response = self.client.post('/user', data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 201)
        user_id = json.loads(response.data.decode('utf-8'))['id']

        def login():
            response = self.client.post('/auth/login', data=json.dumps({
                'email': 'jane@doe.com',
                'password': 'p8ssw0rd'
            }), content_type='application/json')
            self.assertEqual(response.status_code, 200)
            token = json.loads(response.data.decode('utf-8'))['token']
            return {'Authorization': 'Bearer ' + token, 'Content-type': 'application/json'}

        user_headers = login()

        # admin@alerta.io is in ADMIN_USERS but has no account
        for email in ['admin@alerta.io', 'Admin@Alerta.io']:
            response = self.client.put('/user/me', data=json.dumps({'email': email, 'currentPassword': 'p8ssw0rd'}), headers=user_headers)
            self.assertEqual(response.status_code, 403)

        response = self.client.get('/user/' + user_id, headers=self.headers)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['user']['email'], 'jane@doe.com')
        self.assertEqual(data['user']['roles'], ['user'])

        response = self.client.get('/users', headers=login())
        self.assertEqual(response.status_code, 403)

        # without EMAIL_VERIFICATION no address can be changed by the user
        response = self.client.put('/user/me', data=json.dumps({'email': 'jane.doe@doe.com', 'currentPassword': 'p8ssw0rd'}), headers=user_headers)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.data.decode('utf-8'))['message'], 'not allowed to change email without email verification')

        # an admin can
        response = self.client.put('/user/' + user_id, data=json.dumps({'email': 'jane.doe@doe.com'}), headers=self.headers)
        self.assertEqual(response.status_code, 200)
        response = self.client.get('/user/' + user_id, headers=self.headers)
        self.assertEqual(json.loads(response.data.decode('utf-8'))['user']['email'], 'jane.doe@doe.com')

    def test_empty_password_rejected(self):

        payload = {
            'name': 'Jane Doe',
            'email': 'jane@doe.com',
            'roles': ['user']
        }
        for password in (None, ''):
            body = dict(payload, password=password) if password is not None else payload
            response = self.client.post('/user', data=json.dumps(body), headers=self.headers)
            self.assertEqual(response.status_code, 400, response.data)
            response = self.client.post('/auth/signup', data=json.dumps(body), content_type='application/json')
            self.assertEqual(response.status_code, 400, response.data)

        response = self.client.post('/user', data=json.dumps(dict(payload, password='p8ssw0rd')), headers=self.headers)
        self.assertEqual(response.status_code, 201)
        user_id = json.loads(response.data.decode('utf-8'))['id']

        response = self.client.post('/auth/login', data=json.dumps({
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd'
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        user_headers = {
            'Authorization': 'Bearer ' + json.loads(response.data.decode('utf-8'))['token'],
            'Content-type': 'application/json'
        }

        for password in (None, ''):
            response = self.client.put('/user/' + user_id, data=json.dumps({'password': password}), headers=self.headers)
            self.assertEqual(response.status_code, 400, response.data)
            response = self.client.put('/user/me', data=json.dumps({'password': password, 'currentPassword': 'p8ssw0rd'}), headers=user_headers)
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn('empty', json.loads(response.data.decode('utf-8'))['message'])

        with self.app.test_request_context('/'):
            from alerta.auth.utils import generate_email_token
            from alerta.models.user import User
            token = generate_email_token(email='jane@doe.com', salt='reset')
            User.find_by_id(user_id)._set_email_hash(token)
        response = self.client.post('/auth/reset/' + token, data=json.dumps({'password': ''}), content_type='application/json')
        self.assertEqual(response.status_code, 400, response.data)

        response = self.client.post('/auth/login', data=json.dumps({
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd'
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_self_update_requires_current_password(self):

        payload = {
            'name': 'Jane Doe',
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd',
            'roles': ['user']
        }
        response = self.client.post('/user', data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 201)

        def login(email, password):
            return self.client.post('/auth/login', data=json.dumps({
                'email': email,
                'password': password
            }), content_type='application/json')

        response = login('jane@doe.com', 'p8ssw0rd')
        self.assertEqual(response.status_code, 200)
        user_headers = {
            'Authorization': 'Bearer ' + json.loads(response.data.decode('utf-8'))['token'],
            'Content-type': 'application/json'
        }

        def update_me(body):
            return self.client.put('/user/me', data=json.dumps(body), headers=user_headers)

        # password: missing or wrong current password
        response = update_me({'password': 'n3wpassw0rd'})
        self.assertEqual(response.status_code, 400, response.data)
        response = update_me({'password': 'n3wpassw0rd', 'currentPassword': ''})
        self.assertEqual(response.status_code, 400, response.data)
        response = update_me({'password': 'n3wpassw0rd', 'currentPassword': 'wrong'})
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(login('jane@doe.com', 'p8ssw0rd').status_code, 200)

        # email: missing or wrong current password
        response = update_me({'email': 'jane.doe@doe.com'})
        self.assertEqual(response.status_code, 400, response.data)
        response = update_me({'email': 'jane.doe@doe.com', 'currentPassword': 'wrong'})
        self.assertEqual(response.status_code, 403, response.data)

        # no change to credentials: no current password needed
        response = update_me({'name': 'Jane Smith', 'email': 'jane@doe.com', 'text': 'ops'})
        self.assertEqual(response.status_code, 200, response.data)
        response = update_me({'currentPassword': 'p8ssw0rd'})
        self.assertEqual(response.status_code, 400, response.data)

        # with the current password
        response = update_me({'password': 'n3wpassw0rd', 'currentPassword': 'p8ssw0rd'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(login('jane@doe.com', 'p8ssw0rd').status_code, 401)
        self.assertEqual(login('jane@doe.com', 'n3wpassw0rd').status_code, 200)

        response = update_me({'email': 'jane.doe@doe.com', 'currentPassword': 'n3wpassw0rd'})
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(json.loads(response.data.decode('utf-8'))['message'], 'not allowed to change email without email verification')
        self.assertEqual(login('jane@doe.com', 'n3wpassw0rd').status_code, 200)

    def test_audit_log_redacts_passwords(self):

        from flask import request

        from alerta.utils.audit import AuditTrail

        body = {'name': 'Jane', 'password': 'n3wpassw0rd', 'currentPassword': 'p8ssw0rd'}
        with self.app.test_request_context('/user/me', method='PUT', json=body):
            log = json.loads(AuditTrail._fmt(
                self.app, 'write', 'user-me-updated', '', 'jane@doe.com', [], [], 'id', 'user', request=request
            ))
        data = json.loads(log['request']['data'])
        self.assertEqual(data, {'name': 'Jane', 'password': '[REDACTED]', 'currentPassword': '[REDACTED]'})

    def test_login_with_empty_password_fails(self):

        from alerta.auth.utils import generate_password_hash
        from alerta.models.user import User
        with self.app.test_request_context('/'):
            # created before empty passwords were rejected
            User(name='Jane Doe', login='jane@doe.com', password=generate_password_hash(''), email='jane@doe.com',
                 roles=['user'], text='', email_verified=True).create()
            # created by an SSO login, with no password
            User(name='John Doe', login='john@doe.com', password='', email='john@doe.com',
                 roles=['user'], text='', email_verified=True).create()

        for login, password in (('jane@doe.com', ''), ('john@doe.com', ''), ('john@doe.com', 'p8ssw0rd')):
            response = self.client.post('/auth/login', data=json.dumps({
                'email': login,
                'password': password
            }), content_type='application/json')
            self.assertEqual(response.status_code, 401, (login, password, response.data))

            basic = base64.b64encode(f'{login}:{password}'.encode()).decode()
            response = self.client.get('/alerts', headers={'Authorization': 'Basic ' + basic})
            self.assertEqual(response.status_code, 401, (login, password, response.data))

    def test_create_user_failure(self):

        payload = {
            'name': 'John Doe',
            'email': 'john@doe.com',
            'password': 'p8ssw0rd',
            'roles': ['operator'],
            'text': 'devops user'
        }

        with patch('alerta.models.user.User.create', side_effect=Exception('database unavailable')):
            response = self.client.post('/user', data=json.dumps(payload), headers=self.headers)
        self.assertEqual(response.status_code, 500, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['status'], 'error')
        self.assertNotIn('user', data)

    def test_signup_user_failure(self):

        payload = {
            'name': 'Jane Doe',
            'email': 'jane@doe.com',
            'password': 'p8ssw0rd',
            'text': 'sign-up user'
        }

        with patch('alerta.models.user.User.create', side_effect=Exception('database unavailable')):
            response = self.client.post('/auth/signup', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 500, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['status'], 'error')
        self.assertNotIn('token', data)
