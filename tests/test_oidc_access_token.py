import json
import time
import unittest

import jwt
import requests_mock
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm  # type: ignore

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey
from alerta.models.token import Jwt

ISSUER = 'https://sso.example.com/realms/ops'
OIDC = f'{ISSUER}/protocol/openid-connect'


def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class OidcAccessTokenTestCase(unittest.TestCase):

    signing_key = rsa_key()

    def setUp(self):
        self.config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROVIDER': 'keycloak',
            'KEYCLOAK_URL': 'https://sso.example.com',
            'KEYCLOAK_REALM': 'ops',
            'OAUTH2_CLIENT_ID': 'alerta-ui',
            'OAUTH2_CLIENT_SECRET': 'client-secret',
            'OIDC_ACCEPT_ACCESS_TOKENS': True,
        }
        self.discovery = {
            'issuer': ISSUER,
            'authorization_endpoint': f'{OIDC}/auth',
            'token_endpoint': f'{OIDC}/token',
            'userinfo_endpoint': f'{OIDC}/userinfo',
            'jwks_uri': f'{OIDC}/certs',
            'introspection_endpoint': f'{OIDC}/token/introspect',
        }
        jwk = RSAAlgorithm.to_jwk(self.signing_key.public_key(), as_dict=True)
        self.jwks = {'keys': [{**jwk, 'kid': 'k1', 'alg': 'RS256', 'use': 'sig'}]}
        self.userinfo = {
            'sub': 'f2b5a1c0',
            'name': 'Alice Ops',
            'preferred_username': 'alice',
            'email': 'alice@example.com',
            'email_verified': True,
            'roles': ['ops'],
        }

    def tearDown(self):
        db.destroy()

    def access_token(self, key='signing_key', alg='RS256', **claims):
        key = self.signing_key if key == 'signing_key' else key
        now = int(time.time())
        payload = {'iss': ISSUER, 'sub': 'f2b5a1c0', 'azp': 'alerta-ui', 'aud': 'account',
                   'iat': now, 'exp': now + 300, 'scope': 'openid profile email', **claims}
        return jwt.encode(payload, key, algorithm=alg, headers={'kid': 'k1'})

    def exchange(self, m, access_token, **config):
        m.get(f'{ISSUER}/.well-known/openid-configuration', json=self.discovery)
        m.get(f'{OIDC}/certs', json=self.jwks)
        self.userinfo_mock = m.get(f'{OIDC}/userinfo', json=self.userinfo)
        self.app = create_app({**self.config, **config})
        client = self.app.test_client()
        return client.post('/auth/keycloak', data=json.dumps({'access_token': access_token}), content_type='application/json')

    def assertRefused(self, response, message):
        self.assertEqual(response.status_code, 401, response.json)
        self.assertIn(message, response.json['message'])
        self.assertFalse(self.userinfo_mock.called)

    @requests_mock.mock()
    def test_disabled_by_default(self, m):
        response = self.exchange(m, self.access_token(), OIDC_ACCEPT_ACCESS_TOKENS=False)
        self.assertEqual(response.status_code, 400, response.json)
        self.assertIn('OIDC_ACCEPT_ACCESS_TOKENS', response.json['message'])
        self.assertFalse(self.userinfo_mock.called)

    @requests_mock.mock()
    def test_token_issued_to_alerta(self, m):
        access_token = self.access_token()
        response = self.exchange(m, access_token)
        self.assertEqual(response.status_code, 200, response.json)
        with self.app.test_request_context():
            claims = Jwt.parse(response.json['token'], verify=False)
        self.assertEqual(claims.preferred_username, 'alice')
        self.assertEqual(claims.provider, 'keycloak')
        self.assertEqual(claims.roles, ['ops'])
        self.assertEqual(self.userinfo_mock.last_request.headers['Authorization'], f'Bearer {access_token}')

    @requests_mock.mock()
    def test_token_for_configured_audience(self, m):
        access_token = self.access_token(azp='alerta-cli', aud=['alerta-api', 'account'])
        self.assertRefused(self.exchange(m, access_token), 'not issued for Alerta')
        response = self.exchange(m, access_token, OIDC_ACCESS_TOKEN_AUDIENCE=['alerta-api'])
        self.assertEqual(response.status_code, 200, response.json)

    @requests_mock.mock()
    def test_token_for_another_client(self, m):
        self.assertRefused(self.exchange(m, self.access_token(azp='grafana')), 'not issued for Alerta')

    @requests_mock.mock()
    def test_expired_token(self, m):
        self.assertRefused(self.exchange(m, self.access_token(exp=int(time.time()) - 60)), 'expired')

    @requests_mock.mock()
    def test_token_from_another_issuer(self, m):
        self.assertRefused(self.exchange(m, self.access_token(iss='https://evil.example.com')), 'issuer')

    @requests_mock.mock()
    def test_token_signed_with_another_key(self, m):
        self.assertRefused(self.exchange(m, self.access_token(key=rsa_key())), 'Signature verification failed')

    @requests_mock.mock()
    def test_unsigned_or_symmetric_token(self, m):
        self.assertRefused(self.exchange(m, self.access_token(key=None, alg='none')), 'Invalid access token')
        self.assertRefused(self.exchange(m, self.access_token(key='client-secret', alg='HS256')), 'Invalid access token')

    @requests_mock.mock()
    def test_opaque_token_introspection(self, m):
        introspect = m.post(f'{OIDC}/token/introspect', json={'active': True, 'client_id': 'alerta-ui', 'sub': 'f2b5a1c0'})
        response = self.exchange(m, 'opaque-token')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertIn('token=opaque-token', introspect.last_request.text)
        self.assertTrue(introspect.last_request.headers['Authorization'].startswith('Basic '))

        m.post(f'{OIDC}/token/introspect', json={'active': True, 'client_id': 'grafana'})
        self.assertRefused(self.exchange(m, 'opaque-token'), 'not issued for Alerta')

        m.post(f'{OIDC}/token/introspect', json={'active': False})
        self.assertRefused(self.exchange(m, 'opaque-token'), 'not active')

    @requests_mock.mock()
    def test_opaque_token_without_introspection(self, m):
        del self.discovery['introspection_endpoint']
        self.assertRefused(self.exchange(m, 'opaque-token'), 'no introspection endpoint')

    @requests_mock.mock()
    def test_token_rejected_by_userinfo(self, m):
        self.userinfo = {'error': 'invalid_token', 'error_description': 'Token verification failed'}
        response = self.exchange(m, self.access_token())
        self.assertEqual(response.status_code, 401, response.json)
        self.assertIn('Token verification failed', response.json['message'])

    @requests_mock.mock()
    def test_alerta_token_follows_the_linked_user(self, m):
        m.get(f'{ISSUER}/.well-known/openid-configuration', json=self.discovery)
        self.app = create_app(self.config)
        from alerta.models.user import User
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            User(id='local-id', name='Alice', login='alice', password='', email='alice@example.com',
                 roles=['user'], text='', email_verified=True).create()
            admin = {'Authorization': 'Key ' + ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='a').create().key}

        response = self.exchange(m, self.access_token())
        self.assertEqual(response.status_code, 200, response.json)
        with self.app.test_request_context():
            claims = Jwt.parse(response.json['token'], verify=False)
        self.assertEqual((claims.subject, claims.oid), ('f2b5a1c0', 'local-id'))

        client = self.app.test_client()
        bearer = {'Authorization': 'Bearer ' + response.json['token']}
        self.assertEqual(client.get('/alerts', headers=bearer).status_code, 200)
        self.assertEqual(client.put('/user/local-id', headers=admin, json={'status': 'inactive'}).status_code, 200)
        self.assertEqual(client.get('/alerts', headers=bearer).status_code, 403)
        self.assertEqual(client.delete('/user/local-id', headers=admin).status_code, 200)
        self.assertEqual(client.get('/alerts', headers=bearer).status_code, 401)
