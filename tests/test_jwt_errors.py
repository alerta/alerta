import datetime
import unittest

import jwt

from alerta.app import create_app, db, plugins


class JwtErrorsTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': True, 'SECRET_KEY': 'jwt-test-secret-key-0123456789abcdef'})
        self.client = self.app.test_client()

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def token(self, key='jwt-test-secret-key-0123456789abcdef', algorithm='HS256', headers=None, **claims):
        now = datetime.datetime.utcnow()
        payload = {'iss': 'http://localhost/', 'sub': 'u1', 'aud': 'http://localhost/', 'exp': now + datetime.timedelta(hours=1),
                   'nbf': now, 'iat': now, 'preferred_username': 'u1@example.com', 'scope': 'read write'}
        payload.update(claims)
        payload = {k: v for k, v in payload.items() if v is not None}
        return jwt.encode(payload, key=key, algorithm=algorithm, headers=headers)

    def get(self, token):
        return self.client.get('/alerts', headers={'Authorization': f'Bearer {token}'})

    def test_valid_token(self):
        from alerta.models.user import User
        with self.app.test_request_context('/'):
            user = User(name='U1', login='u1@example.com', email='u1@example.com', password='U1-pass-word', roles=['user'], text='').create()
        self.assertEqual(self.get(self.token(sub=user.id)).status_code, 200)

    def test_malformed_or_forged_token_is_401(self):
        now = datetime.datetime.utcnow()
        tokens = {
            'alg none': jwt.encode({'sub': 'u1', 'aud': 'http://localhost/', 'scope': 'admin'}, key=None, algorithm='none'),
            'HS512': self.token(algorithm='HS512'),
            'wrong secret': self.token(key='another-secret-key-0123456789abcdef'),
            'nbf in future': self.token(nbf=now + datetime.timedelta(hours=1)),
            'iat in future': self.token(iat=now + datetime.timedelta(hours=1)),
            'no aud claim': self.token(aud=None),
            'expired': self.token(exp=now - datetime.timedelta(hours=1)),
            'garbage': 'not.a.jwt',
        }
        for name, token in tokens.items():
            response = self.get(token)
            self.assertEqual(response.status_code, 401, (name, response.json))

    def test_token_without_exp_is_refused(self):
        response = self.get(self.token(exp=None))
        self.assertEqual(response.status_code, 401, response.json)
        self.assertEqual(response.json['message'], 'Token is invalid')
